import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from src.models import HackerNewsConfig
from src.scrapers.hackernews import HackerNewsScraper


@pytest.mark.parametrize("visibility", [{"dead": True}, {"deleted": True}, {"type": "comment"}])
def test_non_live_stories_are_not_included_or_enriched(visibility):
    scraper = HackerNewsScraper(HackerNewsConfig(min_score=0), AsyncMock())
    scraper._fetch_story = AsyncMock(return_value={
        "id": 1, "title": "Unavailable", "type": "story", "score": 1000,
        "time": 1793534400, "kids": [2], **visibility,
    })
    scraper._fetch_comments = AsyncMock(return_value=[])
    result = asyncio.run(scraper._fetch_story_item(1, datetime(2026, 10, 1, tzinfo=timezone.utc)))
    assert result == []
    scraper._fetch_comments.assert_not_awaited()


def test_story_with_null_score_and_naive_since_does_not_raise():
    scraper = HackerNewsScraper(HackerNewsConfig(min_score=10), AsyncMock())
    scraper._fetch_story = AsyncMock(return_value={
        "id": 2, "title": "No score", "type": "story", "score": None, "time": 1793534400,
    })
    scraper._fetch_comments = AsyncMock(return_value=[])
    assert asyncio.run(scraper._fetch_story_item(2, datetime(2026, 10, 1))) == []
    scraper._fetch_comments.assert_not_awaited()
