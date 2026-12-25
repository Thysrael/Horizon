"""Main orchestrator coordinating the entire workflow."""

from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path
from typing import List, Optional

from rich.console import Console

from .cli.icons import get_icons
from .models import Config, ContentItem
from .storage.manager import StorageManager
from .services.publisher import DigestPublisher
from .scrapers.collector import SourceCollector, sub_source_label
from .ai.client import AIClient, create_ai_client
from .ai.analyzer import ContentAnalyzer
from .ai.enricher import ContentEnricher, EnrichmentBatchResult
from .ai.tokens import get_usage_snapshot
from .processing import ProfileRegistry, deduplication, filtering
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
    ):
        """Initialize orchestrator.

        Args:
            config: Application configuration
            storage: Storage manager
            console: Shared Rich Console instance
        """
        self.config = config
        self.storage = storage
        self.console = console or Console(stderr=True)
        self.icons = get_icons(config.display.icon_style)
        self.profiles = profiles or ProfileRegistry.load(
            Path(config.processing.profiles_dir), config.processing.default_profile
        )
        self.profiles.validate_source_references(
            config.sources.model_dump(mode="json")
        )
        for profile_id in config.processing.profile_settings:
            self.profiles.get(profile_id)
        if config.digest.profile_order:
            configured_profiles = set(config.digest.profile_order)
            unknown_profiles = configured_profiles - self.profiles.ids
            if unknown_profiles:
                raise ValueError(
                    "digest.profile_order contains unknown profiles "
                    f"({', '.join(sorted(unknown_profiles))})"
                )
            config.digest.profile_order.extend(
                profile.id
                for profile in self.profiles.profiles
                if profile.id not in configured_profiles
            )
        self.profiles.validate_digest_references(config.digest)
        self.collector = SourceCollector(config, self.console, self.icons)
        self.selector = DigestSelector(config, self.console, self.icons, get_analyzer=lambda: self.analyzer)
        self.publisher = DigestPublisher(config, storage, self.profiles, self.console, self.icons)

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
        )

    async def run(self, force_hours: Optional[int] = None) -> None:
        """Execute the complete workflow.

        Args:
            force_hours: Hours already returned by collection_hours(). This
                method does not check the window again.
        """
        self.console.print(
            f"[bold cyan]{self.icons['start']} Horizon - Starting aggregation...[/bold cyan]\n"
        )

        self.publisher.check_subscriptions()

        try:
            since = self._determine_time_window(force_hours)
            self.console.print(
                f"{self.icons['date']} Fetching content since: "
                f"{since.strftime('%Y-%m-%d %H:%M:%S')}\n"
            )

            report = await self.collector.fetch(since)
            all_items = report.items
            self.console.print(
                f"{self.icons['fetched']} Fetched {len(all_items)} items from all sources\n"
            )

            if report.all_failed:
                raise RuntimeError(report.failure_message())

            if not all_items:
                self.console.print("[yellow]No new content found. Exiting.[/yellow]")
                return

            merged_items = self.merge_cross_source_duplicates(all_items)
            if len(merged_items) < len(all_items):
                self.console.print(
                    f"{self.icons['merge']} Merged "
                    f"{len(all_items) - len(merged_items)} cross-source duplicates "
                    f"→ {len(merged_items)} unique items\n"
                )

            analyzed_items = await self.analyze_items(merged_items)
            self.console.print(
                f"{self.icons['ai']} Analyzed {len(analyzed_items)} items with AI\n"
            )

            selected = await self.select_digest_items(analyzed_items)
            self._print_selection(selected.items)
            enrichment = await self.enrich_items(selected.items)
            if enrichment.status == "failure":
                raise RuntimeError(
                    f"Enrichment failed for all {len(selected.items)} selected items: "
                    + ", ".join(enrichment.failed_ids)
                )

            await self.publisher.publish(
                selected.items,
                total_fetched=len(all_items),
                date=datetime.now(timezone.utc).date().isoformat(),
            )
        except Exception as exc:
            self.console.print(f"[bold red]{self.icons['error']} Error: {exc}[/bold red]")
            await self.publisher.notify_failure(exc)
            raise

        self.console.print(f"[bold green]{self.icons['success']} Horizon completed successfully![/bold green]")
        self._print_token_usage()

    def _print_selection(self, items: List[ContentItem]) -> None:
        counts = Counter(f"{item.source_type.value}/{sub_source_label(item)}" for item in items)
        for source, count in sorted(counts.items()):
            self.console.print(f"      {self.icons['detail']} {source}: {count}")
        self.console.print("")

    def _print_token_usage(self) -> None:
        usage = get_usage_snapshot()
        if not usage.total_tokens:
            return
        self.console.print(
            f"\n{self.icons['tokens']} Token usage this run: {usage.total_tokens} tokens "
            f"(input: {usage.total_input_tokens}, output: {usage.total_output_tokens})"
        )
        for provider, counts in sorted(usage.per_provider.items()):
            self.console.print(
                f"   {self.icons['detail']} {provider}: {counts.total} tokens "
                f"(in: {counts.input_tokens}, out: {counts.output_tokens})"
            )

    def _determine_time_window(self, force_hours: Optional[int] = None) -> datetime:
        hours = force_hours if force_hours is not None else self.config.collection.time_window_hours
        return datetime.now(timezone.utc) - timedelta(hours=hours)

    async def fetch_all_sources(self, since: datetime) -> List[ContentItem]:
        """List-only API for integrations. Use collector.fetch() for diagnostics."""
        return (await self.collector.fetch(since)).items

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
            f"   Enriched {result.succeeded_count}/{len(items)} items"
        )
        if result.failed_count:
            self.console.print(
                f"   [yellow]Skipped {result.failed_count} items after enrichment "
                f"failed: {', '.join(result.failed_ids)}[/yellow]"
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
        if items and not any(filtering.score_of(item) >= 0 for item in analyzed):
            raise RuntimeError(
                f"AI analysis failed for all {len(items)} items: no valid scores returned."
            )
        return analyzed
