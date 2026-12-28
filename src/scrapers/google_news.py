"""Google News RSS search scraper.

Pulls recent news articles from Google News' key-less RSS search endpoint
(https://news.google.com/rss/search) for a configured query and maps each
feed entry into a ContentItem so the rest of the Horizon pipeline
(deduplication, AI scoring, enrichment, summarization) treats them the same
way as RSS, Hacker News, or GDELT items.

Design notes:

* No API key is required; Google News exposes an open RSS search endpoint.
* The desired time window is expressed as a Google News query *operator*
  rather than a request parameter. ``since`` is converted to an integer
  number of hours; for windows up to 100 hours we use ``when:<hours>h``
  (Google News supports ``when:Nh`` / ``when:Nd``), and for longer windows
  we fall back to ``after:YYYY-MM-DD`` using the ``since`` date. This keeps
  the mapping deterministic and lets Google bound the result set.
* Localization is expressed through the ``hl`` (language), ``gl`` (country)
  and ``ceid`` params; ``ceid`` defaults to ``"{country}:{language}"`` when
  not configured.
* Google News headlines are usually formatted "Headline - Publisher" and the
  publisher is also exposed via ``entry.source.title``; it is captured into
  the ``source_name`` metadata key defensively.
* A single malformed entry is skipped, not allowed to abort the batch.
"""

from __future__ import annotations

import calendar
import hashlib
import io
import logging
import math
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, List, Optional

import feedparser
import httpx

from .base import BaseScraper, FetchResult
from ..common.html import feed_field, feed_text
from ..models import ContentItem, GoogleNewsConfig, SourceType

logger = logging.getLogger(__name__)


class GoogleNewsScraper(BaseScraper):
    """Scraper backed by the Google News RSS search endpoint."""

    SOURCE_TYPE = SourceType.GOOGLE_NEWS
    BASE_URL = "https://news.google.com/rss/search"

    def __init__(self, config: GoogleNewsConfig, http_client: httpx.AsyncClient):
        """Initialize the scraper.

        Args:
            config: Google News source configuration.
            http_client: Shared async HTTP client.
        """
        super().__init__({"google_news": config}, http_client)
        self.gn_config = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if self.gn_config.enabled:
            await result.collect("search", self._fetch_articles(since))
        return result

    async def _fetch_articles(self, since: datetime) -> List[ContentItem]:
        """Fetch articles from the Google News RSS search endpoint.

        Args:
            since: Only fetch items published after this time (used to derive
                the Google News ``when:``/``after:`` query operator).

        Returns:
            List[ContentItem]: Fetched content items.
        """
        base_query = self.gn_config.query.strip()
        if not base_query:
            return []

        query = f"{base_query} {self._time_operator(since)}"

        ceid = self.gn_config.ceid or f"{self.gn_config.country}:{self.gn_config.language}"
        params: dict[str, Any] = {
            "q": query,
            "hl": self.gn_config.language,
            "gl": self.gn_config.country,
            "ceid": ceid,
        }

        response = await self.client.get(
            self.BASE_URL, params=params, follow_redirects=True
        )
        response.raise_for_status()
        feed = feedparser.parse(io.BytesIO(response.content))
        if not feed.entries and (not feed.get("version") or feed.bozo):
            raise ValueError("Invalid Google News RSS feed")

        items: List[ContentItem] = []
        for entry in feed.entries:
            if len(items) >= self.gn_config.max_results:
                break
            item = self._entry_to_item(entry)
            if item is not None and item.published_at >= self._ensure_utc(since):
                items.append(item)
        return items

    def _time_operator(self, since: datetime) -> str:
        """Build the Google News time operator from ``since``.

        Computes the number of whole hours between ``since`` and now (min 1).
        For windows up to 100 hours we use ``when:<hours>h``; for longer
        windows Google News' relative operator is unreliable, so we fall back
        to ``after:YYYY-MM-DD`` using the ``since`` date.
        """
        since_utc = self._ensure_utc(since)
        now_utc = datetime.now(timezone.utc)
        seconds = (now_utc - since_utc).total_seconds()
        hours = max(1, math.ceil(seconds / 3600))
        if hours <= 100:
            return f"when:{hours}h"
        return f"after:{since_utc.strftime('%Y-%m-%d')}"

    def _entry_to_item(self, entry: Any) -> Optional[ContentItem]:
        """Map one Google News RSS entry into a ContentItem.

        Returns None when the entry has no title/link or an unparseable
        published date (published_at is required), so a single bad entry is
        skipped rather than aborting the batch.
        """
        try:
            title = feed_field(entry, "title").strip()
            if not title:
                return None

            link = (entry.get("link") or "").strip()
            if not link:
                return None

            published = self._parse_date(entry)
            if published is None:
                return None

            source_name = self._extract_source_name(entry)

            entry_id = entry.get("id") or link
            entry_hash = hashlib.sha256(str(entry_id).encode("utf-8")).hexdigest()[:16]

            meta = {
                "gn_query": self.gn_config.query,
                "source_name": source_name,
                "category": self.gn_config.category,
            }

            return ContentItem(
                id=self._generate_id("google_news", "article", entry_hash),
                source_type=self.SOURCE_TYPE,
                title=title,
                url=link,
                content=self._extract_content(entry),
                author=source_name,
                published_at=published,
                profile=self.gn_config.profile,
                metadata={k: v for k, v in meta.items() if v is not None},
            )
        except Exception as exc:
            logger.warning("Skipping invalid Google News entry: %s", exc)
            return None

    @staticmethod
    def _extract_source_name(entry: Any) -> Optional[str]:
        """Extract the publisher name from a Google News entry, guarding misses."""
        source = entry.get("source")
        if isinstance(source, dict):
            return feed_field(source, "title").strip() or None
        # feedparser may expose source as an attribute-bearing object.
        title = getattr(source, "title", None)
        if title:
            return str(title).strip()
        return None

    @staticmethod
    def _parse_date(entry: Any) -> Optional[datetime]:
        """Parse the publication date of an entry into aware UTC."""
        for field in ["published", "updated", "created"]:
            if field in entry:
                try:
                    parsed = entry.get(f"{field}_parsed")
                    if parsed:
                        return datetime.fromtimestamp(
                            calendar.timegm(parsed), tz=timezone.utc
                        )
                    moment = parsedate_to_datetime(entry[field])
                    return GoogleNewsScraper._ensure_utc(moment)
                except Exception:
                    continue
        return None

    @staticmethod
    def _extract_content(entry: Any) -> Optional[str]:
        """Extract text content from a Google News entry, if any."""
        for field in ("summary", "description"):
            if field in entry:
                return feed_field(entry, field) or None
        content = entry.get("content")
        if isinstance(content, list) and content and isinstance(content[0], dict):
            part = content[0]
            return feed_text(part.get("value"), part.get("type")) or None
        return None

    @staticmethod
    def _ensure_utc(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            return moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc)
