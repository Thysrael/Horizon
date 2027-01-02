"""Main orchestrator coordinating the entire workflow."""

from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path
from typing import List, Optional

from rich.console import Console

from .cli.icons import get_icons
from .cli.summary import RunSummary
from .models import Config, ContentItem
from .storage.manager import StorageManager
from .services.publisher import DigestPublisher
from .scrapers.collector import FetchReport, SourceCollector, sub_source_label
from .ai.client import AIClient, create_ai_client
from .ai.analyzer import ContentAnalyzer
from .ai.enricher import ContentEnricher, EnrichmentBatchResult
from .ai.tokens import generation_info, reset_usage
from .processing import ProfileRegistry, deduplication, filtering
from .processing.content_filters import Exclusions
from .processing.filtering import BalancedDigestResult
from .processing.selection import DigestSelector, FilteringPipelineResult
from .processing.tools import ToolRegistry


class HorizonOrchestrator:
    """Orchestrates the complete workflow for content aggregation and analysis."""

    def __init__(
        self,
        config: Config,
        storage: StorageManager,
        console: Optional[Console] = None,
        profiles: Optional[ProfileRegistry] = None,
        *,
        base_dir: Path | None = None,
        profile: str | None = None,
        include_unrouted: bool = False,
    ):
        """Initialize orchestrator.

        Args:
            config: Application configuration
            storage: Storage manager
            console: Shared Rich Console instance
            profiles: Preloaded profiles, if supplied by the caller
            base_dir: Workspace for relative profile paths when loading profiles
            profile: Limit collection and scoring to one profile, without remote publication
            include_unrouted: Include automatically routed sources in a profile-only run
        """
        self.storage = storage
        self.console = console or Console(stderr=True)
        self.icons = get_icons(config.display.icon_style)
        if profiles is None:
            profiles = ProfileRegistry.from_config(config, base_dir=base_dir)
        else:
            profiles.validate_config(config)
        if profile is not None:
            profiles.get(profile)
            config = config.model_copy(update={
                "sources": config.sources.for_profile(profile, include_unrouted=include_unrouted),
            })
        self.config = config
        self.profile = profile
        self.profiles = profiles
        self.profile_filters = {
            name: Exclusions(settings.filters)
            for name, settings in config.processing.profile_settings.items()
            if settings.filters is not None
        }
        self.collector = SourceCollector(config, self.console, self.icons)
        self.selector = DigestSelector(config, self.console, self.icons, get_analyzer=lambda: self.analyzer)
        self.publisher = DigestPublisher(config, storage, self.profiles, self.console, self.icons, local_profile=profile)

    @cached_property
    def ai_client(self) -> AIClient:
        """Share one client and account selection across the run's AI stages."""
        return create_ai_client(self.config.ai)

    @cached_property
    def analyzer(self) -> ContentAnalyzer:
        return ContentAnalyzer(
            self.ai_client, self.profiles, console=self.console,
            concurrency=self.config.ai.analysis_concurrency,
            throttle_sec=self.config.ai.throttle_sec,
            only_profile=self.profile,
            profile_filters=self.profile_filters,
        )

    async def run(self, force_hours: Optional[int] = None) -> None:
        """Execute the complete workflow.

        Args:
            force_hours: Hours already returned by collection_hours(). This
                method does not check the window again.
        """
        reset_usage()
        summary = RunSummary(self.console, self.icons)
        if self.profile:
            summary.add("Profile", f"{self.profile} (local only)")
        self.console.print(
            f"[bold cyan]{self.icons['start']} Horizon - Starting aggregation...[/bold cyan]\n"
        )

        self.publisher.check_subscriptions()

        try:
            started_at = datetime.now(timezone.utc)
            since = self._determine_time_window(started_at, force_hours)
            self.console.print(
                f"{self.icons['date']} Fetching content since: "
                f"{since.strftime('%Y-%m-%d %H:%M:%S')}\n"
            )

            report, merged_items = await self.collect_for_digest(since)
            summary.collection(report, len(merged_items))
            if report.status == "failure":
                raise RuntimeError(report.failure_message())

            if not merged_items:
                summary.finish()
                return

            analyzed_items = await self.analyze_items(merged_items)
            if len(merged_items) > len(analyzed_items):
                summary.add("Routing", f"{len(merged_items) - len(analyzed_items):,} skipped before scoring")
            scored = sum(filtering.score_of(item) >= 0 for item in analyzed_items)
            summary.batch("Analysis", scored, len(analyzed_items))

            selected = await self.select_digest_items(analyzed_items)
            summary.add("Selection", f"{len(selected.items):,} selected")
            self._print_selection(selected.items)
            enrichment = await self.enrich_items(selected.items)
            summary.batch("Enrichment", enrichment.succeeded_count, len(selected.items), partial=enrichment.partial_count)
            if enrichment.status == "failure":
                raise RuntimeError(
                    f"Enrichment failed for all {len(selected.items)} selected items: "
                    + ", ".join(enrichment.failed_ids)
                )

            published = await self.publisher.publish(
                selected.items,
                total_fetched=report.total_fetched,
                date=started_at.date().isoformat(),
                generation_info=generation_info(summary.started),
            )
            summary.publication(published)
        except Exception as exc:
            summary.finish(error=exc)
            await self.publisher.notify_failure(exc)
            raise

        summary.finish()

    def _print_selection(self, items: List[ContentItem]) -> None:
        counts = Counter(f"{item.source_type.value}/{sub_source_label(item)}" for item in items)
        for source, count in sorted(counts.items()):
            self.console.print(f"      {self.icons['detail']} {source}: {count}", markup=False)
        self.console.print("")

    def _determine_time_window(
        self, started_at: datetime, force_hours: Optional[int] = None
    ) -> datetime:
        hours = force_hours if force_hours is not None else self.config.collection.time_window_hours
        return started_at - timedelta(hours=hours)

    async def fetch_all_sources(self, since: datetime) -> List[ContentItem]:
        """List-only API for integrations. Use collector.fetch() for diagnostics."""
        return (await self.collector.fetch(since)).items

    async def collect_for_digest(self, since: datetime) -> tuple[FetchReport, list[ContentItem]]:
        """Remove muted contributions before merging stories that share a URL."""
        report = await self.collector.fetch(since)
        total = report.total_fetched
        self.console.print(f"{self.icons['fetched']} Fetched {total} items from all sources\n")
        kept, reasons = Exclusions(self.config.collection.filters).apply(report.items, self.profile_filters)
        if reasons:
            breakdown = ", ".join(f"{reason}: {count}" for reason, count in reasons.items())
            self.console.print(
                f"{self.icons['cleanup']} Filtered {reasons.total()} items before AI analysis ({breakdown})\n"
            )
        merged = self.merge_cross_source_duplicates(kept)
        duplicate_count = len(kept) - len(merged)
        if duplicate_count:
            self.console.print(
                f"{self.icons['merge']} Merged {duplicate_count} cross-source duplicates "
                f"→ {len(merged)} unique items\n"
            )
        return report, merged

    def merge_cross_source_duplicates(self, items: List[ContentItem]) -> List[ContentItem]:
        """Merge same-URL items using the same content policy as topic dedup."""
        return deduplication.merge_cross_source_duplicates(items)

    async def merge_topic_duplicates(
        self,
        items: List[ContentItem],
        *,
        log: bool = True,
    ) -> List[ContentItem]:
        """Merge one profile's topic duplicates into their highest-scored items."""
        return await self.selector.merge_topic_duplicates(items, log=log)

    async def filter_items(
        self,
        items: List[ContentItem],
        *,
        threshold: Optional[float] = None,
        topic_dedup: bool = True,
        apply_balance: bool = True,
        log: bool = True,
    ) -> FilteringPipelineResult:
        """Filter existing scores without fetching discussions or re-analyzing."""
        return await self.selector.select(
            items, threshold=threshold, topic_dedup=topic_dedup,
            expand_discussions=False, apply_balance=apply_balance, log=log,
        )

    async def select_digest_items(
        self,
        items: List[ContentItem],
        *,
        threshold: Optional[float] = None,
        topic_dedup: bool = True,
        log: bool = True,
    ) -> FilteringPipelineResult:
        """Run the full selection stage shared by the CLI and MCP."""
        return await self.selector.select(
            items, threshold=threshold, topic_dedup=topic_dedup, log=log,
        )

    def passes_profile_filter(
        self,
        item: ContentItem,
        threshold: Optional[float] = None,
    ) -> bool:
        return self.selector.passes_profile_filter(item, threshold)

    def apply_balanced_digest(
        self,
        items: List[ContentItem],
        *,
        log: bool = True,
    ) -> BalancedDigestResult:
        """Apply category or profile quotas and the final item cap."""
        return self.selector.balance(items, log=log)

    async def enrich_items(self, items: List[ContentItem]) -> EnrichmentBatchResult:
        """Enrich items with background knowledge (2nd AI pass).

        For each item that passed the score threshold, call AI to generate
        background knowledge based on the item's actual content.

        Args:
            items: Important items to enrich (modified in-place)
        """
        if not items:
            return EnrichmentBatchResult()

        self.console.print(
            f"{self.icons['enrich']} Enriching with background knowledge..."
        )
        ai_client = self.ai_client
        enricher = ContentEnricher(
            ai_client,
            self.profiles,
            self.config.ai.languages,
            console=self.console,
            tools=ToolRegistry(self.storage.summaries_dir),
            concurrency=self.config.ai.enrichment_concurrency,
        )
        result = await enricher.enrich_batch(items)
        self.console.print(
            f"   Enriched {result.succeeded_count + result.partial_count}/{len(items)} items in at least one language"
        )
        incomplete = result.partial + result.failures
        if incomplete:
            self.console.print(
                f"   Enrichment failed in one or more languages for {len(incomplete)} items: "
                f"{', '.join(item_id for item_id, _ in incomplete)}",
                style="yellow", markup=False,
            )
        self.console.print("")
        return result

    async def analyze_items(self, items: List[ContentItem]) -> List[ContentItem]:
        """Analyze content items with AI.

        Args:
            items: Items to analyze

        Returns:
            List[ContentItem]: Analyzed items
        """
        self.console.print(f"{self.icons['ai']} Analyzing content with AI...")

        analyzed = await self.analyzer.analyze_batch(items)
        # Zero is a valid score; only missing scores indicate failed analysis.
        if analyzed and not any(filtering.score_of(item) >= 0 for item in analyzed):
            raise RuntimeError(
                f"AI analysis failed for all {len(analyzed)} items: no valid scores returned."
            )
        return analyzed
