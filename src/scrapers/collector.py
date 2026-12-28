"""Collect configured sources concurrently and report their individual outcomes."""

import asyncio
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

import httpx
from rich.console import Console

from ..extractors import ExtractorRegistry
from ..models import SOURCE_REGISTRY, Config, ContentItem, SourceType
from .base import BaseScraper
from .bluesky import BlueskyScraper
from .gdelt import GDELTScraper
from .github import GitHubScraper
from .google_news import GoogleNewsScraper
from .hackernews import HackerNewsScraper
from .mastodon import MastodonScraper
from .youtube import YouTubeScraper
from .openbb import OpenBBScraper
from .reddit import RedditScraper
from .rss import RSSScraper
from .telegram import TelegramScraper
from .twitter import TwitterScraper
from .twitter_playwright import TwitterPlaywrightScraper


@dataclass
class SourceFetchOutcome:
    """Result of fetching one configured source."""

    source_name: str
    status: Literal["success", "empty", "partial_failure", "failure"]
    items: list[ContentItem] = field(default_factory=list)
    error: str | None = None
    failures: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {
            "source": self.source_name,
            "status": self.status,
            "item_count": len(self.items),
        }
        if self.error is not None:
            result["error"] = self.error
        if self.failures:
            result["failures"] = self.failures
        return result


@dataclass
class FetchReport:
    """Items and diagnostics for one collection, in source registry order."""

    outcomes: list[SourceFetchOutcome] = field(default_factory=list)

    @property
    def items(self) -> list[ContentItem]:
        return [item for outcome in self.outcomes for item in outcome.items]

    @property
    def total_fetched(self) -> int:
        """Count source entries before cross-source deduplication."""
        return sum(len(outcome.items) for outcome in self.outcomes)

    @property
    def status(self) -> Literal["not_attempted", "success", "partial_failure", "failure"]:
        if not self.outcomes:
            return "not_attempted"
        if self.all_failed:
            return "failure"
        if self.failed_count:
            return "partial_failure"
        return "success"

    @property
    def sources_with_errors(self) -> list[str]:
        return [o.source_name for o in self.outcomes if o.status in {"failure", "partial_failure"}]

    @property
    def failed_count(self) -> int:
        return len(self.sources_with_errors)

    @property
    def all_failed(self) -> bool:
        return bool(self.outcomes) and all(outcome.status == "failure" for outcome in self.outcomes)

    def failure_message(self) -> str:
        failures = "; ".join(
            f"{outcome.source_name}: {outcome.error or 'unknown error'}"
            for outcome in self.outcomes
            if outcome.status == "failure"
        )
        return f"All {len(self.outcomes)} attempted sources failed ({failures})"

    def to_dict(self) -> dict[str, object]:
        failed = self.failed_count
        return {
            "status": self.status,
            "attempted": len(self.outcomes),
            "successful": len(self.outcomes) - failed,
            "empty": sum(outcome.status == "empty" for outcome in self.outcomes),
            "failed": failed,
            "partial_failure": sum(outcome.status == "partial_failure" for outcome in self.outcomes),
            "item_count": self.total_fetched,
            "sources": [outcome.to_dict() for outcome in self.outcomes],
        }


def sub_source_label(item: ContentItem) -> str:
    """Use the same source labels when reporting fetched and selected items."""
    meta = item.metadata
    if meta.get("subreddit"):
        return f"r/{meta['subreddit']}"
    if meta.get("feed_name"):
        return meta["feed_name"]
    if meta.get("channel"):
        return f"@{meta['channel']}"
    if item.source_type == SourceType.BLUESKY:
        if meta.get("query"):
            return f"search:{meta['query']}"
        if meta.get("handle"):
            return f"@{meta['handle']}"
    if item.source_type == SourceType.MASTODON:
        instance = meta.get("instance") or ""
        if meta.get("hashtag"):
            return f"#{meta['hashtag']}@{instance}"
        if acct := meta.get("acct"):
            return f"@{acct}" if "@" in acct else f"@{acct}@{instance}"
    if item.source_type == SourceType.YOUTUBE:
        if meta.get("query"):
            return f"search:{meta['query']}"
        if meta.get("channel_name"):
            return meta["channel_name"]
        if meta.get("channel_id"):
            return meta["channel_id"]
    if meta.get("period") and meta.get("repo"):
        return f"ossinsight:{meta.get('primary_language', 'all')}"
    for key in ("repo", "watchlist", "source_name"):
        if meta.get(key):
            return meta[key]
    if meta.get("gn_query"):
        return f"google_news:{meta['gn_query']}"
    return meta.get("domain") or item.author or "unknown"


class SourceCollector:
    def __init__(self, config: Config, console: Console, icons: dict[str, str]):
        self.config = config
        self.console = console
        self.icons = icons

    def _scrapers(self, client: httpx.AsyncClient) -> Iterator[tuple[str, BaseScraper]]:
        for name in self.config.sources.enabled_target_counts():
            source = getattr(self.config.sources, SOURCE_REGISTRY[name].config_field)
            match name:
                case SourceType.GITHUB:
                    yield "GitHub", GitHubScraper(source, client)
                case SourceType.HACKERNEWS:
                    yield "Hacker News", HackerNewsScraper(source, client)
                case SourceType.RSS:
                    yield "RSS Feeds", RSSScraper(source, client, ExtractorRegistry(self.config.extractors))
                case SourceType.REDDIT:
                    yield "Reddit", RedditScraper(source, client)
                case SourceType.TELEGRAM:
                    yield "Telegram", TelegramScraper(source, client)
                case SourceType.TWITTER:
                    if source.mode == "playwright":
                        yield "Twitter", TwitterPlaywrightScraper(source)
                    else:
                        yield "Twitter", TwitterScraper(source, client)
                case SourceType.BLUESKY:
                    yield "Bluesky", BlueskyScraper(source, client)
                case SourceType.MASTODON:
                    yield "Mastodon", MastodonScraper(source, client)
                case SourceType.YOUTUBE:
                    yield "YouTube", YouTubeScraper(source, client)
                case SourceType.OPENBB:
                    yield "OpenBB", OpenBBScraper(source, client)
                case SourceType.GDELT:
                    yield "GDELT", GDELTScraper(source, client)
                case SourceType.GOOGLE_NEWS:
                    yield "Google News", GoogleNewsScraper(source, client)
                case _:
                    raise NotImplementedError(f"No scraper for registered source: {name}")

    async def fetch(self, since: datetime) -> FetchReport:
        if self.config.sources.ossinsight.enabled:
            self.console.print(
                f"[yellow]{self.icons['warning']} OSS Insight API was shut down on "
                "2026-12-04; skipping this source. Remove `sources.ossinsight` "
                "from your config to silence this warning.[/yellow]"
            )

        async with httpx.AsyncClient(timeout=30.0) as client:
            scrapers = list(self._scrapers(client))
            outcomes = await asyncio.gather(
                *(self.fetch_source(name, scraper, since) for name, scraper in scrapers)
            )
        return FetchReport(outcomes)

    async def fetch_source(self, name: str, scraper: BaseScraper, since: datetime) -> SourceFetchOutcome:
        """Keep other sources running if this scraper fails."""
        self.console.print(f"{self.icons['fetch']} Fetching from {name}...", markup=False)
        try:
            result = await scraper.fetch(since)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            self.console.print(f"   Failed to fetch {name}: {error}", style="red", markup=False)
            return SourceFetchOutcome(name, "failure", error=error)

        self.console.print(f"   Found {len(result.items)} items from {name}", markup=False)
        for source, error in result.failures.items():
            self.console.print(f"   {name}/{source}: {error}", style="yellow", markup=False)

        counts = Counter(sub_source_label(item) for item in result.items)
        if len(counts) > 1:
            for sub, count in sorted(counts.items()):
                self.console.print(f"      {self.icons['detail']} {sub}: {count}", markup=False)

        return SourceFetchOutcome(
            source_name=name,
            status=result.status,
            items=result.items,
            error="; ".join(f"{source}: {error}" for source, error in result.failures.items()) or None,
            failures=result.failures,
        )
