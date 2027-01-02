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


def test_story_with_null_score_is_skipped():
    scraper = HackerNewsScraper(HackerNewsConfig(min_score=10), AsyncMock())
    scraper._fetch_story = AsyncMock(return_value={
        "id": 2, "title": "No score", "type": "story", "score": None, "time": 1793534400,
    })
    scraper._fetch_comments = AsyncMock(return_value=[])
    assert asyncio.run(scraper._fetch_story_item(2, datetime(2026, 10, 1, tzinfo=timezone.utc))) == []
    scraper._fetch_comments.assert_not_awaited()


def test_fetch_with_naive_since_compares_story_timestamp_after_score_check():
    client = AsyncMock()
    topstories_response = AsyncMock()
    topstories_response.raise_for_status = lambda: None
    topstories_response.json = lambda: [3, 4]
    client.get = AsyncMock(return_value=topstories_response)

    scraper = HackerNewsScraper(HackerNewsConfig(min_score=10, fetch_top_stories=2), client)
    stories = {
        3: {"id": 3, "title": "Fresh story", "type": "story", "score": 250, "time": 1793534400, "url": "https://example.org/fresh"},
        4: {"id": 4, "title": "Old story", "type": "story", "score": 250, "time": 1767225600, "url": "https://example.org/old"},
    }
    scraper._fetch_story = AsyncMock(side_effect=lambda sid: stories[sid])
    scraper._fetch_comments = AsyncMock(return_value=[])

    result = asyncio.run(scraper.fetch(datetime(2026, 10, 1)))
    assert not result.failures
    assert [item.title for item in result.items] == ["Fresh story"]
