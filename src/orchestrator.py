"""Main orchestrator coordinating the entire workflow."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path
from typing import Dict, List, Optional

import httpx
from rich.console import Console

from .cli.icons import get_icons
from .models import Config, ContentItem, SourceType
from .storage.manager import StorageManager
from .services.publisher import DigestPublisher
from .scrapers.collector import SourceCollector, sub_source_label
from .scrapers.twitter import TwitterScraper
from .ai.client import AIClient, create_ai_client
from .ai.errors import AIProviderUnavailableError
from .ai.analyzer import ContentAnalyzer
from .ai.enricher import ContentEnricher, EnrichmentBatchResult
from .ai.tokens import get_usage_snapshot
from .processing import ProfileRegistry, deduplication, filtering
from .processing.filtering import BalancedDigestResult
from .processing.tools import ToolRegistry


@dataclass
class FilteringPipelineResult:
    """Items and statistics from score, topic, and digest filtering."""

    items: List[ContentItem]
    threshold_count: int
    topic_dedup_count: int
    topic_dedup_removed: int
    balanced_digest: BalancedDigestResult
    eligible_count: Optional[int] = None


class HorizonOrchestrator:
    """Orchestrates the complete workflow for content aggregation and analysis."""

    icons = get_icons()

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
        """Merge items covering the same topic using AI semantic deduplication.

        This is a stable stage helper for integrations such as MCP.

        Sends all item titles, tags, and summaries to AI in a single call.
        The highest-scored item of each duplicate group is kept as the primary.
        Source text and community comments from duplicate items are merged into
        the primary's source text and comments respectively.

        Falls back to returning items unchanged if the AI call fails.
        """
        if len(items) <= 1:
            return items

        from .ai.prompting.deduplication import TOPIC_DEDUP_SYSTEM, TOPIC_DEDUP_USER
        from .ai.utils import parse_json_response

        items_text = deduplication.format_topic_items(items)

        try:
            ai_client = self.ai_client
            response = await ai_client.complete(
                system=TOPIC_DEDUP_SYSTEM,
                user=TOPIC_DEDUP_USER.format(items=items_text),
            )
            result = parse_json_response(response)
            if result is None:
                if log:
                    self.console.print("[yellow]  dedup: could not parse AI response, skipping[/yellow]")
                return items

            duplicate_groups = result.get("duplicates", [])
        except AIProviderUnavailableError:
            raise
        except Exception as e:
            if log:
                self.console.print(f"[yellow]  dedup: AI call failed ({e}), skipping[/yellow]")
            return items

        if not duplicate_groups:
            return items
        return deduplication.merge_topic_groups(
            items,
            duplicate_groups,
            log=self.console.print if log else None,
        )

    def _eligible_items(
        self, items: List[ContentItem], threshold: Optional[float]
    ) -> List[ContentItem]:
        """Apply the same filters and ranking before and after re-analysis."""
        return sorted(
            (item for item in items if self.passes_profile_filter(item, threshold)),
            key=filtering.score_of,
            reverse=True,
        )

    async def filter_items(
        self,
        items: List[ContentItem],
        *,
        threshold: Optional[float] = None,
        topic_dedup: bool = True,
        apply_balance: bool = True,
        log: bool = True,
    ) -> FilteringPipelineResult:
        """Apply score thresholding, optional topic dedup, and digest balancing."""
        threshold_items = self._eligible_items(items, threshold)

        if log:
            self.console.print(
                f"{self.icons['filter']} Selected {len(threshold_items)} items "
                "with profile filters\n"
            )

        deduped_items = threshold_items
        if topic_dedup and deduped_items:
            profile_groups: Dict[str, List[ContentItem]] = defaultdict(list)
            for item in deduped_items:
                profile_id = (
                    item.processing.classification.profile
                    if item.processing
                    else self.profiles.default_profile
                )
                profile_groups[profile_id].append(item)
            deduped_items = []
            for profile_id, profile_items in profile_groups.items():
                settings = self.config.processing.profile_settings.get(profile_id)
                if settings is None or settings.topic_dedup:
                    deduped_items.extend(
                        await self.merge_topic_duplicates(profile_items, log=log)
                    )
                else:
                    deduped_items.extend(profile_items)
            deduped_items.sort(key=filtering.score_of, reverse=True)
        topic_dedup_removed = len(threshold_items) - len(deduped_items)

        if log and topic_dedup_removed:
            self.console.print(
                f"{self.icons['cleanup']} Removed {topic_dedup_removed} topic duplicates "
                f"→ {len(deduped_items)} unique items\n"
            )

        balanced_digest = (
            self.apply_balanced_digest(deduped_items, log=log)
            if apply_balance
            else BalancedDigestResult(items=deduped_items)
        )
        return FilteringPipelineResult(
            items=balanced_digest.items,
            threshold_count=len(threshold_items),
            topic_dedup_count=len(deduped_items),
            topic_dedup_removed=topic_dedup_removed,
            balanced_digest=balanced_digest,
        )

    async def select_digest_items(
        self,
        items: List[ContentItem],
        *,
        threshold: Optional[float] = None,
        topic_dedup: bool = True,
        log: bool = True,
    ) -> FilteringPipelineResult:
        """Select final digest items using the same stages for every entry point."""
        initial = await self.filter_items(
            items,
            threshold=threshold,
            topic_dedup=topic_dedup,
            apply_balance=False,
            log=log,
        )
        candidates = initial.items
        await self._expand_twitter_discussion(candidates)

        # Targeted re-analysis can lower a score, so reapply profile filters.
        eligible = self._eligible_items(candidates, threshold)
        balanced = self.apply_balanced_digest(eligible, log=log)
        return FilteringPipelineResult(
            items=balanced.items,
            threshold_count=initial.threshold_count,
            topic_dedup_count=initial.topic_dedup_count,
            topic_dedup_removed=initial.topic_dedup_removed,
            balanced_digest=balanced,
            eligible_count=len(eligible),
        )

    def passes_profile_filter(
        self,
        item: ContentItem,
        threshold: Optional[float] = None,
    ) -> bool:
        if not item.processing or not item.processing.analysis:
            return False
        profile_id = item.processing.classification.profile
        settings = self.config.processing.profile_settings.get(profile_id)
        effective_threshold = threshold
        if effective_threshold is None and settings is not None:
            effective_threshold = settings.threshold
        if effective_threshold is None:
            return True
        score = item.processing.analysis.score
        return score is not None and score >= effective_threshold

    def apply_balanced_digest(
        self,
        items: List[ContentItem],
        *,
        log: bool = True,
    ) -> BalancedDigestResult:
        """Apply configured category quotas and the final item cap.

        Categories are read from ``item.metadata["category"]``, or from the
        resolved ``item.processing.classification.profile`` when
        ``digest.group_by`` is ``"profile"``. If a category appears in more than
        one configured group, the first group in config order wins.
        """
        digest = self.config.digest
        result = filtering.apply_balanced_digest(
            items,
            digest,
            warn=self.console.print if log and digest.category_groups else None,
        )
        if log and result.enabled:
            default_group = digest.default_group
            final_counts = result.group_counts
            self.console.print(
                f"{self.icons['balance']} Balanced digest selected "
                f"{len(result.items)}/{len(items)} items"
            )
            for group_key, group in digest.category_groups.items():
                label = group.name or group_key
                self.console.print(
                    f"      {self.icons['detail']} {label}: "
                    f"{final_counts.get(group_key, 0)}/{group.limit}"
                )
            if default_group not in digest.category_groups and (
                final_counts.get(default_group, 0)
                or digest.default_group_limit is not None
            ):
                limit_label = (
                    str(digest.default_group_limit)
                    if digest.default_group_limit is not None
                    else "unlimited"
                )
                self.console.print(
                    f"      {self.icons['detail']} {default_group}: "
                    f"{final_counts.get(default_group, 0)}/{limit_label}"
                )
            self.console.print("")

        return result

    async def _expand_twitter_discussion(self, items: List[ContentItem]) -> None:
        """Second-stage: fetch reply text for important Twitter items and re-analyze.

        Only runs when sources.twitter.fetch_reply_text is True.
        Bounded by max_tweets_to_expand to control cost.
        """
        tw_cfg = self.config.sources.twitter
        if not tw_cfg or not tw_cfg.enabled or not tw_cfg.fetch_reply_text:
            return

        twitter_items = [
            item for item in items
            if item.source_type == SourceType.TWITTER
        ][:tw_cfg.max_tweets_to_expand]

        if not twitter_items:
            return

        self.console.print(
            f"{self.icons['discussion']} Fetching reply text for "
            f"{len(twitter_items)} Twitter items..."
        )

        if tw_cfg.mode == "playwright":
            self.console.print(
                "   [yellow]Reply expansion not yet supported in Playwright mode.[/yellow]"
            )
            return

        async with httpx.AsyncClient(timeout=30.0) as client:
            scraper = TwitterScraper(tw_cfg, client)
            expanded = []
            for item in twitter_items:
                try:
                    replies = await scraper.fetch_replies_for_item(item)
                    before_count = len(item.comments)
                    if TwitterScraper.append_discussion_content(item, replies):
                        added_count = len(item.comments) - before_count
                        expanded.append(item)
                        self.console.print(
                            f"   {self.icons['discussion']} {added_count} replies "
                            f"added to: {item.title[:60]}"
                        )
                except Exception as exc:
                    self.console.print(
                        f"   [yellow]{self.icons['warning']} Reply fetch failed for "
                        f"{item.id}: {exc}[/yellow]"
                    )

        if not expanded:
            return

        self.console.print(
            f"   Re-analyzing {len(expanded)} Twitter items with reply context...\n"
        )
        previous = [item.processing.analysis for item in expanded]
        await self.analyzer.analyze_batch(expanded)
        # A failed re-analysis leaves no score; keep the one the item already had.
        for item, analysis in zip(expanded, previous):
            if item.processing.analysis.score is None:
                item.processing.analysis = analysis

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
