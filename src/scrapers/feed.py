"""Shared helpers for scrapers that consume RSS or Atom."""

import calendar
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import feedparser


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
