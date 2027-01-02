"""RSS feed scraper implementation."""

import asyncio
import hashlib
import logging
import re
from datetime import datetime
from functools import partial
from typing import List, Optional
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from feedparser import FeedParserDict

from .base import URL_IS_FALLBACK_KEY, BaseScraper, FetchCache, FetchResult
from .feed import parse_feed, parse_feed_date, validate_feed
from ..common.environment import getenv
from .. import __version__
from ..common.html import feed_field, feed_text
from ..common.links import query_without_tracking
from ..common.retry import retry_after_seconds
from ..extractors import ExtractorRegistry
from ..models import ContentItem, SourceType, RSSSourceConfig

logger = logging.getLogger(__name__)

# Identify feed requests: some publishers reject httpx's default User-Agent.
RSS_USER_AGENT = f"Horizon/{__version__} (+https://github.com/Thysrael/Horizon)"
MAX_CONCURRENT_FEEDS = 3

# Rate-limited feeds (HTTP 429) are retried with
# linear backoff, honouring numeric or HTTP-date Retry-After values. A longer
# wait than the cap is not retried.
RATE_LIMIT_RETRIES = 3
RATE_LIMIT_BACKOFF_SEC = 15.0
RATE_LIMIT_MAX_WAIT_SEC = 60.0
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s'\"]+")


def _page_key(base: str, link: str) -> tuple[str, str, str] | None:
    """Compare pages ignoring scheme, www prefix, trailing slash and tracking."""
    try:
        parts = urlsplit(urljoin(base, link))
    except ValueError:  # e.g. an unclosed bracket in the host
        return None
    return parts.netloc.lower().removeprefix("www."), parts.path.rstrip("/"), query_without_tracking(parts)


def _expand_feed_url(source: RSSSourceConfig) -> str:
    """Expand ``${VAR}`` environment placeholders in a configured RSS feed URL."""
    return re.sub(
        r"\$\{(\w+)\}",
        lambda m: getenv(m.group(1), m.group(0)).strip(),
        str(source.url),
    )


def _sanitize_feed_url(url: str) -> str:
    """Strip userinfo, query parameters, and fragments from a feed URL."""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError:
        return "<invalid-url>"
    if ":" in host:
        netloc = f"[{host}]"
    else:
        netloc = host
    if port is not None:
        netloc = f"{netloc}:{port}"
    return urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))


def _feed_id(raw_url: str, safe_url: str) -> str:
    """Build a stable feed ID from the sanitized URL.

    The query string is replaced by a short hash so feeds that differ only by
    query parameters keep distinct IDs without exposing tokens in item IDs.
    """
    feed_id = safe_url.split("//", 1)[1].replace("/", "_")
    query = urlsplit(raw_url).query
    if query:
        feed_id += "_q" + hashlib.sha256(query.encode("utf-8")).hexdigest()[:8]
    return feed_id


def _redact_feed_error(exc: Exception, raw_urls: List[str], safe_url: str) -> str:
    """Redact raw/expanded feed URLs (credentials and query tokens) from failure messages."""
    message = str(exc)
    for raw in raw_urls:
        if raw:
            message = message.replace(raw, safe_url)
    message = _URL_IN_TEXT_RE.sub(lambda m: _sanitize_feed_url(m.group(0)), message)
    return f"{type(exc).__name__}: {message}"


async def _link_feed(
    response: httpx.Response, base_url: str, feed: FeedParserDict
) -> FeedParserDict:
    """Resolve relative document bases without changing entry identity or content."""
    location = response.headers.get("content-location", "")
    if location:
        # With an absolute Content-Location, feedparser already resolved xml:base.
        if urlsplit(location).scheme:
            return feed
    else:
        # Only strip padding for UTF-16/32 feeds.
        data = response.content
        if b"\x00" in data:
            data = data.replace(b"\x00", b"")
        if b"xml:base" not in data:
            return feed

    # Supply the document URL before feedparser normalizes away leading ../ segments.
    headers = dict(response.headers)
    headers["content-location"] = urljoin(base_url, location)
    resolved = await parse_feed(response.content, response_headers=headers)
    return resolved if len(resolved.entries) == len(feed.entries) else feed


class RSSScraper(BaseScraper):
    """Scraper for RSS/Atom feeds."""

    def __init__(
        self,
        sources: List[RSSSourceConfig],
        http_client: httpx.AsyncClient,
        extractors: Optional[ExtractorRegistry] = None,
    ):
        """Initialize RSS scraper.

        Args:
            sources: List of RSS feed configurations
            http_client: Shared async HTTP client
            extractors: Optional registry of content extractors for full article fetching
        """
        super().__init__({"sources": sources}, http_client)
        self._extractors = extractors

    async def fetch(self, since: datetime) -> FetchResult:
        """Fetch RSS feed items.

        Args:
            since: Only fetch items published after this time

        Returns:
            FetchResult: Items and per-feed failures
        """
        result = FetchResult()
        sources = [source for source in self.config["sources"] if source.enabled]
        slots = asyncio.Semaphore(MAX_CONCURRENT_FEEDS)
        host_locks = {source.url.host: asyncio.Lock() for source in sources}
        limited_hosts: set[str | None] = set()
        articles = FetchCache[str | None]()

        async def fetch_source(source: RSSSourceConfig) -> FetchResult:
            # Wait for the host before occupying a global slot, so queued feeds
            # from one host cannot prevent other hosts from making progress.
            async with host_locks[source.url.host], slots:
                try:
                    return await self._fetch_feed(source, since, limited_hosts, articles)
                except Exception as exc:
                    failure = FetchResult()
                    safe_url = _sanitize_feed_url(str(source.url))
                    failure.failures[source.name] = _redact_feed_error(
                        exc, [_expand_feed_url(source), str(source.url)], safe_url
                    )
                    return failure

        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(fetch_source(source)) for source in sources]

        # Preserve configured feed order regardless of completion order.
        for task in tasks:
            feed_result = task.result()
            result.items.extend(feed_result.items)
            result.failures.update(feed_result.failures)
            result.successful += feed_result.successful

        return result

    async def _fetch_feed(
        self, source: RSSSourceConfig, since: datetime, limited_hosts: set[str | None],
        articles: FetchCache[str | None],
    ) -> FetchResult:
        """Fetch items from a single RSS feed.

        Args:
            source: RSS feed configuration
            since: Only fetch items after this time
            limited_hosts: Hosts awaiting a successful response after a final 429
            articles: Full text shared by feeds in this fetch

        Returns:
            FetchResult: Feed content items and entry failures
        """
        result = FetchResult()

        # Expand environment variables in URL (e.g. ${LWN_TOKEN})
        feed_url = _expand_feed_url(source)
        safe_feed_url = _sanitize_feed_url(str(source.url))
        # When the previous feed of this host waited in vain, try once without waiting.
        host = source.url.host
        retries = 0 if host in limited_hosts else RATE_LIMIT_RETRIES
        for attempt in range(retries + 1):
            response = await self.client.get(
                feed_url,
                follow_redirects=True,
                headers={"User-Agent": RSS_USER_AGENT},
            )
            if response.status_code != 429 or attempt == retries:
                break
            delay = retry_after_seconds(
                response.headers.get("Retry-After"), default=RATE_LIMIT_BACKOFF_SEC * (attempt + 1)
            )
            if delay > RATE_LIMIT_MAX_WAIT_SEC:
                logger.warning(
                    "RSS feed %s requested more than %.0fs of backoff; skipping retry",
                    source.name, RATE_LIMIT_MAX_WAIT_SEC,
                )
                break
            logger.info(
                "RSS feed %s rate-limited (429); retrying in %.0fs (%d/%d)",
                source.name, delay, attempt + 1, retries,
            )
            await asyncio.sleep(delay)
        if response.status_code == 429 and host not in limited_hosts:
            limited_hosts.add(host)
            logger.warning("RSS host %s is still rate-limited; trying its other feeds once each", host)
        response.raise_for_status()
        limited_hosts.discard(host)
        feed = await parse_feed(response.content, response_headers=dict(response.headers))
        if not validate_feed(feed, allow_mislabeled=True):
            raise ValueError("Invalid RSS/Atom feed")

        feed_id = _feed_id(str(source.url), safe_feed_url)
        link_base = _sanitize_feed_url(str(response.url)) if response.history else safe_feed_url
        link_feed = await _link_feed(response, link_base, feed)
        # Compare the homepage and entries from the same resolution pass.
        homepage = _page_key(link_base, link_feed.feed.get("link") or "")
        pairs = zip(feed.entries, link_feed.entries, strict=True)
        for ordinal, (entry, link_entry) in enumerate(pairs, start=1):
            try:
                published_at = parse_feed_date(entry)
                if not published_at or published_at < since:
                    continue

                raw_link = entry.get("link")
                link_missing = raw_link is None or (
                    isinstance(raw_link, str) and not raw_link.strip()
                )
                entry_id = entry.get("id")
                if entry_id is None or not str(entry_id).strip():
                    # Treat a blank guid like an absent one: prefer the article link.
                    entry_id = (f"{entry.get('title', '')}\n{published_at.isoformat()}"
                                if link_missing else raw_link)
                entry_hash = hashlib.sha256(str(entry_id).encode("utf-8")).hexdigest()[:16]
                if link_missing:
                    item_url = safe_feed_url
                else:
                    link = link_entry.get("link") or raw_link
                    item_url = urljoin(link_base, link)
                # Some feeds link every entry to their homepage.
                url_is_fallback = link_missing or _page_key(link_base, item_url) == homepage

                content = None
                if not url_is_fallback and source.content_extractor and self._extractors:
                    extractor = self._extractors.get(source.content_extractor)
                    if extractor:
                        content = await articles.get(
                            (source.content_extractor, item_url), partial(extractor.extract, item_url, self.client)
                        )
                if not content:
                    content = await asyncio.to_thread(self._extract_content, entry)

                metadata = {
                    "feed_name": source.name,
                    "category": source.category,
                    "tags": [tag.term for tag in entry.get("tags", [])],
                }
                if url_is_fallback:
                    # The URL is the feed's, not the entry's: equal URLs must not
                    # make cross-source deduplication merge different entries.
                    metadata[URL_IS_FALLBACK_KEY] = True

                result.items.append(ContentItem(
                    id=self._generate_id("rss", feed_id, entry_hash),
                    source_type=SourceType.RSS,
                    title=feed_field(entry, "title") or "Untitled",
                    url=item_url,
                    content=content,
                    author=entry.get("author", source.name),
                    published_at=published_at,
                    profile=source.profile,
                    metadata=metadata,
                ))
            except Exception as exc:
                label = f"{source.name}/entry:{ordinal}"
                # Avoid multiline validation details that include entry values.
                reason = str(exc).partition("\n")[0][:200]
                error = f"{type(exc).__name__}: {reason}"
                result.failures[label] = error
                logger.warning("Skipping RSS entry %s: %s", label, error)

        # A feed with only rejected entries is not a successful empty response.
        result.successful = int(bool(result.items) or not result.failures)
        return result

    def _extract_content(self, entry: dict) -> str:
        """Extract text content from feed entry.

        Args:
            entry: Feed entry data

        Returns:
            str: Extracted text content
        """
        content = entry.get("content", [])
        if not isinstance(content, (list, tuple)):
            content = []
        candidates = []
        for part in content:
            if not isinstance(part, dict):
                continue
            media_type = part.get("type", "")
            if not isinstance(media_type, str):
                continue
            media_type = media_type.split(";", 1)[0].strip().lower()
            if media_type and not (
                media_type.startswith("text/")
                or media_type in ("html", "xhtml", "application/xhtml+xml")
            ):
                continue
            candidates.append(feed_text(part.get("value"), media_type))
        # max keeps the first candidate on ties, so prefer content alternatives.
        candidates.append(feed_field(entry, "summary"))
        # FeedParserDict aliases description to summary.
        if entry.get("description") != entry.get("summary"):
            candidates.append(feed_field(entry, "description"))
        return max(
            (value for value in candidates if value.strip()),
            key=len,
            default="",
        )
