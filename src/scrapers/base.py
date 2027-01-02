"""Base scraper interface."""

import logging
from abc import ABC, abstractmethod
from asyncio import Lock, sleep
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Generic, List, Literal, TypeVar

import httpx

from ..common.retry import retry_delay_within_budget
from ..models import ContentItem

logger = logging.getLogger(__name__)

# Metadata flag for items whose ``url`` is a stand-in (for example the feed URL
# of an RSS entry that has no link) rather than a link to that item.
URL_IS_FALLBACK_KEY = "url_is_fallback"

T = TypeVar("T")


class FetchCache(Generic[T]):
    """Share successful lookups within one fetch; exceptions and misses are retryable."""

    def __init__(self):
        self._values: dict[tuple, T] = {}
        self._locks: dict[tuple, Lock] = defaultdict(Lock)

    async def get(self, key: tuple, load: Callable[[], Awaitable[T]]) -> T:
        async with self._locks[key]:
            if key in self._values:
                return self._values[key]
            value = await load()
            if value is not None:
                self._values[key] = value
            return value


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

    async def _get_with_retry(self, url: str, **options: Any) -> httpx.Response:
        """Retry a rate-limited GET at most once; callers interpret the final response."""
        response = await self.client.get(url, follow_redirects=True, **options)
        if response.status_code != 429:
            return response

        delay = retry_delay_within_budget(response.headers.get("Retry-After"))
        source = type(self).__name__
        if delay is None:
            logger.warning("%s backoff exceeds the wait budget; skipping retry", source)
            return response

        logger.warning("%s rate limited, retrying after %gs", source, delay)
        await sleep(delay)
        return await self.client.get(url, follow_redirects=True, **options)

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
