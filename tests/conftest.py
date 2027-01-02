from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest


ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def scraper_sleep(monkeypatch):
    """Record rate-limit waits without replacing asyncio.sleep for unrelated tasks."""
    sleep = AsyncMock()
    monkeypatch.setattr("src.scrapers.base.sleep", sleep)
    return sleep


@pytest.fixture
def markdown_request():
    """Capture the real POST and check that its timeout stays local to that request."""
    def fetch(extractor, url, payload, expected_text, timeout):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json=payload)

        async def run():
            async with httpx.AsyncClient(timeout=30, transport=httpx.MockTransport(handler)) as client:
                assert await extractor.extract(url, client) == expected_text
                await client.get(url)

        asyncio.run(run())
        scrape, other = requests
        assert scrape.method == "POST"
        assert scrape.extensions["timeout"]["read"] == timeout
        assert other.extensions["timeout"]["read"] == 30
        return scrape

    return fetch


@pytest.fixture
def rss_article():
    """Exercise a real RSS fetch with a single mocked extractor response."""
    from src.extractors import ExtractorRegistry
    from src.models import RSSSourceConfig
    from src.scrapers.rss import RSSScraper

    feed = """<rss version="2.0"><channel><title>Test</title><item>
      <guid>one</guid><title>Article</title><link>https://example.com/article</link>
      <pubDate>Thu, 29 Oct 2026 12:00:00 GMT</pubDate>
      <description>Useful feed text</description>
    </item></channel></rss>"""

    def fetch(extractor, endpoint, payload):
        calls = []

        def handler(request):
            if request.method == "GET":
                return httpx.Response(200, text=feed)
            calls.append((request.method, str(request.url)))
            return httpx.Response(200, text=json.dumps(payload), headers={"Content-Type": "application/json"})

        async def run():
            source = RSSSourceConfig(
                name="Test", url="https://example.com/feed.xml", content_extractor=extractor,
            )
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                scraper = RSSScraper([source], client, extractors=ExtractorRegistry({}))
                return await scraper.fetch(datetime(2026, 10, 29, tzinfo=timezone.utc))

        result = asyncio.run(run())
        assert calls == [("POST", endpoint)]
        assert result.status == "success"
        assert not result.failures
        assert len(result.items) == 1
        return result.items[0]

    return fetch
