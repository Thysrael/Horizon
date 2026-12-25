"""Regression tests for issue #314.

feedparser.parse() treats a short string argument as a local file path or
URL. Scrapers must hand it the already-fetched body as data (BytesIO), so a
short or hostile feed body can never trigger file or network access.
"""

from __future__ import annotations

import asyncio
import io
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.models import GoogleNewsConfig, RSSSourceConfig
from src.scrapers import google_news as google_news_module
from src.scrapers import rss as rss_module
from src.scrapers.google_news import GoogleNewsScraper
from src.scrapers.rss import RSSScraper

_SINCE = datetime(2026, 4, 24, tzinfo=timezone.utc)
_FEED = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Test</title>
  <item><guid>entry-1</guid><title>Item 1</title>
  <link>https://example.com/item-1</link>
  <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate></item>
</channel></rss>
"""


def _client(body: bytes) -> AsyncMock:
    response = MagicMock()
    response.content = body
    response.text = body.decode("utf-8", "replace")
    response.headers = {}
    response.history = []
    response.status_code = 200
    response.raise_for_status.return_value = None
    client = AsyncMock()
    client.get.return_value = response
    return client


def test_rss_short_body_is_not_opened_as_file(tmp_path) -> None:
    feed_file = tmp_path / "feed.xml"
    feed_file.write_text(_FEED, encoding="utf-8")
    # Body is exactly the path string: passed bare to feedparser it would
    # open and parse that file instead of treating the body as data.
    scraper = RSSScraper(
        [RSSSourceConfig(name="Test", url="https://example.com/feed.xml")],
        _client(str(feed_file).encode()),
    )
    result = asyncio.run(scraper.fetch(_SINCE))
    assert result.items == []
    assert any("Invalid RSS/Atom feed" in v for v in result.failures.values())


def test_google_news_short_body_is_not_opened_as_file(tmp_path) -> None:
    feed_file = tmp_path / "feed.xml"
    feed_file.write_text(_FEED, encoding="utf-8")
    scraper = GoogleNewsScraper(
        GoogleNewsConfig(enabled=True, query="ai"),
        _client(str(feed_file).encode()),
    )
    result = asyncio.run(scraper.fetch(_SINCE))
    assert result.items == []
    assert any(
        "Invalid Google News RSS feed" in v for v in result.failures.values()
    )


@pytest.mark.parametrize(
    "module", [rss_module, google_news_module]
)
def test_scrapers_pass_bytesio_to_feedparser(module, monkeypatch) -> None:
    seen: list = []
    real_parse = module.feedparser.parse

    def capture(data, **kwargs):
        seen.append(data)
        return real_parse(data, **kwargs)

    monkeypatch.setattr(module.feedparser, "parse", capture)
    if module is rss_module:
        scraper = RSSScraper(
            [RSSSourceConfig(name="Test", url="https://example.com/feed.xml")],
            _client(_FEED.encode()),
        )
        asyncio.run(scraper.fetch(_SINCE))
    elif module is google_news_module:
        scraper = GoogleNewsScraper(
            GoogleNewsConfig(enabled=True, query="ai"), _client(_FEED.encode())
        )
        asyncio.run(scraper.fetch(_SINCE))
    assert seen
    assert all(isinstance(arg, io.BytesIO) for arg in seen)
