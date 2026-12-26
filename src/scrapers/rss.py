"""RSS feed scraper implementation."""

import asyncio
import calendar
import hashlib
import io
import logging
import math
import os
import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit, urlunsplit
import httpx
import feedparser

from .base import URL_IS_FALLBACK_KEY, BaseScraper, FetchResult
from .feed_text import feed_field, feed_text
from .. import __version__
from ..extractors import ExtractorRegistry
from ..models import ContentItem, SourceType, RSSSourceConfig

logger = logging.getLogger(__name__)

# Identify feed requests: some publishers reject httpx's default User-Agent.
RSS_USER_AGENT = f"Horizon/{__version__} (+https://github.com/Thysrael/Horizon)"
MAX_CONCURRENT_FEEDS = 3

# Rate-limited feeds (e.g. Reddit RSS answers bursts with 429) are retried with
# linear backoff, honouring numeric or HTTP-date Retry-After values up to the cap.
RATE_LIMIT_RETRIES = 3
RATE_LIMIT_BACKOFF_SEC = 15.0
RATE_LIMIT_MAX_WAIT_SEC = 60.0
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s'\"]+")
_YEAR_FIRST_DATE = re.compile(r"\s*(\d{4})[/.年](\d{1,2})[/.月](\d{1,2})(?!\d)日?")
_TEXT_DATES = (
    (_YEAR_FIRST_DATE, "%Y %m %d"),
    (re.compile(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)"), "%d %m %Y"),
    (re.compile(r"\s*(?:[A-Za-z]+, )?([A-Za-z]{3})[a-z]*\.? (\d{1,2}), (\d{4})(?!\d)"), "%b %d %Y"),
)
_CLOCK = re.compile(
    r"(?:\s*[(（][^()（）\d]*[)）])?(?:[\s,T-]|at\b)*([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d)(?:\.\d+)?)?"
    r"(?:\s*(?:Z|UTC|GMT))?(?:\s*([+-])(\d{1,2}):?(\d{2})?)?\s*"
)


def _parse_text_date(text: str) -> tuple[datetime, bool]:
    for pattern, date_format in _TEXT_DATES:
        if match := pattern.match(text):
            day = datetime.strptime(" ".join(match.groups()), date_format).replace(tzinfo=timezone.utc)
            clock = _CLOCK.fullmatch(text, match.end())
            if not clock:
                return day, False
            hour, minute, second, sign, offset_hour, offset_minute = clock.groups(default="0")
            offset = timedelta(hours=int(offset_hour), minutes=int(offset_minute))
            time = timedelta(hours=int(hour), minutes=int(minute), seconds=int(second))
            return day + time + (offset if sign == "-" else -offset), True
    raise ValueError("Unknown date format")


def _parse_date_field(entry: dict, field: str) -> tuple[datetime, bool]:
    date_str = entry[field]
    if not _YEAR_FIRST_DATE.match(date_str):
        try:
            # Try parsing structured time first
            if f"{field}_parsed" in entry and entry[f"{field}_parsed"]:
                return datetime.fromtimestamp(calendar.timegm(entry[f"{field}_parsed"]), tz=timezone.utc), True
            # Fallback to string parsing
            parsed_date = parsedate_to_datetime(date_str)
            if parsed_date.tzinfo is None:
                parsed_date = parsed_date.replace(tzinfo=timezone.utc)
            return parsed_date, True
        except Exception:
            pass
    return _parse_text_date(date_str)


def _expand_feed_url(source: RSSSourceConfig) -> str:
    """Expand ``${VAR}`` environment placeholders in a configured RSS feed URL."""
    return re.sub(
        r"\$\{(\w+)\}",
        lambda m: os.environ.get(m.group(1), m.group(0)).strip(),
        str(source.url),
    )


def _sanitize_feed_url(url: str) -> str:
    """Strip userinfo, query parameters, and fragments from a feed URL."""
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if ":" in host:
        netloc = f"[{host}]"
    else:
        netloc = host
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"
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


def _rate_limit_delay(response: httpx.Response, attempt: int) -> float:
    """Seconds to wait before retry number ``attempt`` (1-based)."""
    retry_after = response.headers.get("Retry-After", "")
    try:
        delay = float(retry_after)
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(retry_after)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            delay = math.ceil(
                (retry_at - datetime.now(timezone.utc)).total_seconds()
            )
        except (TypeError, ValueError, OverflowError):
            delay = RATE_LIMIT_BACKOFF_SEC * attempt
    return max(0.0, min(delay, RATE_LIMIT_MAX_WAIT_SEC))


def _link_entries(response: httpx.Response, base_url: str, entries: list) -> list:
    """Resolve relative document bases without changing entry identity or content."""
    location = response.headers.get("content-location", "")
    if location:
        # With an absolute Content-Location, feedparser already resolved xml:base.
        if urlsplit(location).scheme:
            return entries
    else:
        # Only strip padding for UTF-16/32 feeds.
        data = response.content
        if b"\x00" in data:
            data = data.replace(b"\x00", b"")
        if b"xml:base" not in data:
            return entries

    # Supply the document URL before feedparser normalizes away leading ../ segments.
    headers = dict(response.headers)
    headers["content-location"] = urljoin(base_url, location)
    resolved = feedparser.parse(io.BytesIO(response.content), response_headers=headers)
    return resolved.entries if len(resolved.entries) == len(entries) else entries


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

        async def fetch_source(source: RSSSourceConfig) -> FetchResult:
            # Wait for the host before occupying a global slot, so queued feeds
            # from one host cannot prevent other hosts from making progress.
            async with host_locks[source.url.host], slots:
                try:
                    return await self._fetch_feed(source, since)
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
        self, source: RSSSourceConfig, since: datetime
    ) -> FetchResult:
        """Fetch items from a single RSS feed.

        Args:
            source: RSS feed configuration
            since: Only fetch items after this time

        Returns:
            FetchResult: Feed content items and entry failures
        """
        result = FetchResult()

        # Expand environment variables in URL (e.g. ${LWN_TOKEN})
        feed_url = _expand_feed_url(source)
        safe_feed_url = _sanitize_feed_url(str(source.url))
        for attempt in range(RATE_LIMIT_RETRIES + 1):
            response = await self.client.get(
                feed_url,
                follow_redirects=True,
                headers={"User-Agent": RSS_USER_AGENT},
            )
            if response.status_code != 429 or attempt == RATE_LIMIT_RETRIES:
                break
            delay = _rate_limit_delay(response, attempt + 1)
            logger.info(
                "RSS feed %s rate-limited (429); retrying in %.0fs (%d/%d)",
                source.name, delay, attempt + 1, RATE_LIMIT_RETRIES,
            )
            await asyncio.sleep(delay)
        response.raise_for_status()
        feed = feedparser.parse(io.BytesIO(response.content), response_headers=dict(response.headers))
        # No version means the body is not a feed at all (e.g. a block page answered with 200);
        # a real but mislabelled feed still has one.
        if not feed.entries and (
            not feed.version
            or (feed.bozo and not isinstance(feed.bozo_exception, feedparser.NonXMLContentType))
        ):
            raise ValueError("Invalid RSS/Atom feed")

        feed_id = _feed_id(str(source.url), safe_feed_url)
        link_base = _sanitize_feed_url(str(response.url)) if response.history else safe_feed_url
        link_entries = _link_entries(response, link_base, feed.entries)
        pairs = zip(feed.entries, link_entries, strict=True)
        if feed.entries and not any(self._parse_date(entry) for entry in feed.entries):
            logger.warning("RSS feed %s has no entry with a date that Horizon can read", source.name)
        for ordinal, (entry, link_entry) in enumerate(pairs, start=1):
            try:
                published_at = self._parse_date(entry)
                if not published_at or published_at < since:
                    continue

                entry_id = entry.get("id", entry.get("link", ""))
                if not str(entry_id).strip():
                    # No guid and no link: use title and date so such entries
                    # do not all share one ID.
                    entry_id = f"{entry.get('title', '')}\n{published_at.isoformat()}"
                entry_hash = hashlib.sha256(str(entry_id).encode("utf-8")).hexdigest()[:16]
                raw_link = entry.get("link")
                link_missing = raw_link is None or (
                    isinstance(raw_link, str) and not raw_link.strip()
                )
                if link_missing:
                    item_url = safe_feed_url
                else:
                    link = link_entry.get("link") or raw_link
                    item_url = urljoin(link_base, link)

                content = None
                if not link_missing and source.content_extractor and self._extractors:
                    extractor = self._extractors.get(source.content_extractor)
                    if extractor:
                        content = await extractor.extract(item_url, self.client)
                if not content:
                    content = await asyncio.to_thread(self._extract_content, entry)

                metadata = {
                    "feed_name": source.name,
                    "category": source.category,
                    "tags": [tag.term for tag in entry.get("tags", [])],
                }
                if link_missing:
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

    def _parse_date(self, entry: dict) -> datetime:
        """Parse publication date from feed entry.

        Args:
            entry: Feed entry data

        Returns:
            datetime: Parsed publication date or None
        """
        day = None
        # Try different date fields
        for field in ["published", "updated", "created"]:
            if field in entry:
                try:
                    parsed_date, exact = _parse_date_field(entry, field)
                except Exception:
                    continue
                if exact and (day is None or abs(parsed_date - day) < timedelta(days=1)):
                    return parsed_date
                day = day or parsed_date

        return day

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
