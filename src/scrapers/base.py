"""Base scraper interface."""

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Awaitable, List, Literal

import httpx

from ..models import ContentItem

# Metadata flag for items whose ``url`` is a stand-in (for example the feed URL
# of an RSS entry that has no link) rather than a link to that item.
URL_IS_FALLBACK_KEY = "url_is_fallback"

RATE_LIMIT_MAX_WAIT_SEC = 60.0


def retry_after_seconds(value: str | None, now: datetime | None = None) -> int:
    """Parse Retry-After delta-seconds or HTTP-date, defaulting to five seconds."""
    if not value:
        return 5
    try:
        return max(0, int(value))
    except ValueError:
        pass

    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        current = now or datetime.now(UTC)
        if current.tzinfo is None:
            current = current.replace(tzinfo=UTC)
        return max(0, math.ceil((retry_at - current).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return 5


@dataclass
class FetchResult:
    """Items and diagnostics from one fetch, including empty successful requests."""

    items: List[ContentItem] = field(default_factory=list)
    failures: dict[str, str] = field(default_factory=dict)
    successful: int = 0

    @property
    def status(self) -> Literal["success", "empty", "partial_failure", "failure"]:
        if self.failures:
            return "partial_failure" if self.successful or self.items else "failure"
        return "success" if self.items else "empty"

    def fail(self, source: str, error: Exception) -> None:
        self.failures[source] = f"{type(error).__name__}: {error}"

    async def collect(self, source: str, request: Awaitable[List[ContentItem]]) -> None:
        """Collect an independent request without losing other sources' results."""
        try:
            items = await request
        except Exception as exc:
            self.fail(source, exc)
        else:
            self.items.extend(items)
            self.successful += 1


class BaseScraper(ABC):
    """Abstract base class for all scrapers."""

    def __init__(self, config: dict, http_client: httpx.AsyncClient):
        """Initialize scraper.

        Args:
            config: Scraper-specific configuration
            http_client: Shared async HTTP client
        """
        self.config = config
        self.client = http_client

    @abstractmethod
    async def fetch(self, since: datetime) -> FetchResult:
        """Fetch content items published since the given time.

        Args:
            since: Only fetch items published after this time

        Returns:
            FetchResult: Items, successful request count, and named failures
        """
        pass

    def _generate_id(self, source_type: str, subtype: str, native_id: str) -> str:
        """Generate unique content item ID.

        Args:
            source_type: Source type (github, hackernews, etc.)
            subtype: Content subtype (event, release, story, etc.)
            native_id: Native ID from the source platform

        Returns:
            str: Unique ID in format {source}:{subtype}:{native_id}
        """
        return f"{source_type}:{subtype}:{native_id}"
