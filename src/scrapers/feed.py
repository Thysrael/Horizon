"""Validation shared by scrapers that consume RSS or Atom."""

import feedparser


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
