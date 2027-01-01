"""Shared helpers for scrapers that consume RSS or Atom."""

import asyncio
import calendar
import io
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import feedparser


async def parse_feed(
    content: bytes, *, response_headers: dict[str, str] | None = None
) -> feedparser.FeedParserDict:
    """Parse a downloaded feed without blocking other sources on the event loop."""
    # Pass a stream so feedparser never treats the body as a path or URL.
    return await asyncio.to_thread(
        feedparser.parse, io.BytesIO(content), response_headers=response_headers
    )


def parse_feed_date(entry: dict) -> datetime | None:
    """Prefer feedparser's UTC timestamp, falling back to the original date string."""
    for field in ("published", "updated", "created"):
        # Check membership first: feedparser aliases missing updated fields to published.
        parsed_field = f"{field}_parsed"
        try:
            if parsed_field in entry and entry[parsed_field]:
                return datetime.fromtimestamp(calendar.timegm(entry[parsed_field]), tz=UTC)
            if field in entry and isinstance(entry[field], str):
                moment = parsedate_to_datetime(entry[field])
                # RSS fallback IDs include isoformat(), so preserve explicit offsets.
                return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
        except (TypeError, ValueError, OverflowError, OSError, IndexError):
            continue
    return None


def validate_feed(feed: feedparser.FeedParserDict, *, allow_mislabeled: bool = False) -> bool:
    """Keep recoverable entries, but require a recognizable feed for an empty result."""
    if feed.entries:
        return True
    # An empty body can omit version; a well-formed HTML page can have bozo=False.
    if not feed.get("version"):
        return False
    return not feed.bozo or (
        allow_mislabeled and isinstance(feed.get("bozo_exception"), feedparser.NonXMLContentType)
    )
