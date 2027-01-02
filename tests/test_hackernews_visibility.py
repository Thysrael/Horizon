import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import httpx
import pytest

from src.models import HackerNewsConfig
from src.scrapers.hackernews import HackerNewsScraper


@pytest.mark.parametrize("fields", [{"dead": True}, {"deleted": True}, {"type": "comment"}, {"score": None}])
def test_ineligible_stories_are_not_included_or_enriched(fields):
    scraper = HackerNewsScraper(HackerNewsConfig(min_score=10), AsyncMock())
    scraper._fetch_story = AsyncMock(return_value={
        "id": 1, "title": "Unavailable", "type": "story", "score": 1000,
        "time": 1793534400, "kids": [2], **fields,
    })
    scraper._fetch_comments = AsyncMock(return_value=[])
    result = asyncio.run(scraper._fetch_story_item(1, datetime(2026, 10, 1, tzinfo=timezone.utc)))
    assert result == []
    scraper._fetch_comments.assert_not_awaited()


def test_fetch_treats_naive_since_as_utc():
    since = datetime(2026, 10, 1)
    cutoff = int(since.replace(tzinfo=timezone.utc).timestamp())
    responses = {
        "/v0/topstories.json": [3, 4],
        "/v0/item/3.json": {"id": 3, "title": "Fresh story", "score": 250, "time": cutoff},
        "/v0/item/4.json": {"id": 4, "title": "Old story", "score": 250, "time": cutoff - 1},
    }

    async def fetch():
        transport = httpx.MockTransport(lambda req: httpx.Response(200, json=responses[req.url.path]))
        async with httpx.AsyncClient(transport=transport) as client:
            return await HackerNewsScraper(HackerNewsConfig(min_score=10), client).fetch(since)

    result = asyncio.run(fetch())
    assert not result.failures
    assert [item.title for item in result.items] == ["Fresh story"]
