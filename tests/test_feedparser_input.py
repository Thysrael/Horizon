"""Regression tests for issue #314.

feedparser.parse() treats a short string argument as a local file path or
URL. Scrapers must hand it the already-fetched body as data (BytesIO), so a
short or hostile feed body can never trigger file or network access.
"""

from __future__ import annotations

import asyncio
import io
import threading
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import feedparser
import httpx
import pytest

from src.models import GoogleNewsConfig, RedditConfig, RedditSubredditConfig, RSSSourceConfig
from src.scrapers.google_news import GoogleNewsScraper
from src.scrapers.reddit import RedditScraper
from src.scrapers.rss import RSSScraper

_SINCE = datetime(2026, 4, 24, tzinfo=timezone.utc)
_FEED = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Test</title>
  <item><guid>entry-1</guid><title>Item 1</title>
  <link>https://example.com/item-1</link>
  <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate></item>
</channel></rss>
"""


def _feed_transport(body, content_type):
    def handler(request):
        if request.url.host == "old.reddit.com":
            return httpx.Response(500)
        if request.url.path.endswith("/hot.json"):
            return httpx.Response(403)
        return httpx.Response(200, text=body, headers={"Content-Type": content_type})

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("body, content_type, status", [
    ("", "text/html", "failure"),
    ("", "application/xml", "failure"),
    ("<html><body>Unavailable</body></html>", "text/html", "failure"),
    ('<rss version="2.0"><channel><title>News</title></channel></rss>', "application/rss+xml", "empty"),
    # Ordinary RSS accepts feeds served with a misleading Content-Type.
    ('<feed xmlns="http://www.w3.org/2005/Atom"><title>News</title></feed>', "text/html", "empty"),
], ids=["empty-html", "empty-xml", "block-page", "empty-rss", "mislabeled-atom"])
def test_empty_feeds_vs_invalid_responses(body, content_type, status):
    async def run():
        async with httpx.AsyncClient(transport=_feed_transport(body, content_type)) as client:
            reddit = RedditConfig(enabled=True, subreddits=[RedditSubredditConfig(subreddit="news")])
            cases = [
                (RSSScraper([RSSSourceConfig(name="Test", url="https://example.com/feed")], client),
                 "Test", "Invalid RSS/Atom feed"),
                (GoogleNewsScraper(GoogleNewsConfig(enabled=True, query="ai"), client),
                 "search", "Invalid Google News RSS feed"),
                (RedditScraper(reddit, client), "r/news", "HTML: HTTP 500; JSON: HTTP 403; RSS: invalid feed"),
            ]
            for scraper, target, diagnostic in cases:
                result = await scraper.fetch(_SINCE)
                assert result.status == status, (target, result.failures)
                assert not result.items
                assert result.successful == (1 if status == "empty" else 0)
                if status == "failure":
                    assert diagnostic in result.failures[target]

    asyncio.run(run())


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


@pytest.mark.parametrize("scraper, config", [
    (RSSScraper, [RSSSourceConfig(name="Test", url="https://example.com/feed.xml")]),
    (GoogleNewsScraper, GoogleNewsConfig(enabled=True, query="ai")),
    (RedditScraper, RedditConfig(subreddits=[RedditSubredditConfig(subreddit="news")], fetch_comments=0)),
], ids=["rss", "google-news", "reddit"])
def test_scrapers_parse_bytesio_off_event_loop(scraper, config, monkeypatch) -> None:
    seen = []
    real_parse = feedparser.parse

    def capture(data, **kwargs):
        seen.append((data, threading.get_ident()))
        return real_parse(data, **kwargs)

    monkeypatch.setattr(feedparser, "parse", capture)

    async def run():
        # Exercise the extra RSS parse for relative document bases, too.
        body = _FEED.replace("<item>", '<item xml:base="../news/">')
        async with httpx.AsyncClient(transport=_feed_transport(body, "application/rss+xml")) as client:
            return await scraper(config, client).fetch(_SINCE)

    result = asyncio.run(run())
    assert result.status == "success", result.failures
    assert seen
    assert all(isinstance(data, io.BytesIO) for data, _ in seen)
    assert all(thread != threading.get_ident() for _, thread in seen)
