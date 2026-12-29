"""Parsing and validation shared by scrapers that consume RSS or Atom."""

import asyncio
import io

import feedparser


async def parse_feed(
    content: bytes, *, response_headers: dict[str, str] | None = None
) -> feedparser.FeedParserDict:
    """Parse a downloaded feed without blocking other sources on the event loop."""
    # Pass a stream so feedparser never treats the body as a path or URL.
    return await asyncio.to_thread(
        feedparser.parse, io.BytesIO(content), response_headers=response_headers
    )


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
