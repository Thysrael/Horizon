from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from src.models import GDELTConfig
from src.scrapers.gdelt import GDELTScraper

SINCE = datetime(2026, 6, 27, 8, 30, 0, tzinfo=UTC)


def _mock_client(payload: dict | None = None) -> AsyncMock:
    response = MagicMock()
    response.json.return_value = payload if payload is not None else {}
    response.raise_for_status.return_value = None
    client = AsyncMock()
    client.get.return_value = response
    return client


def _articles_payload() -> dict:
    return {
        "articles": [
            {
                "url": "https://example.com/ai-1",
                "title": "AI breakthrough one",
                "seendate": "20260628T120000Z",
                "domain": "example.com",
                "sourcecountry": "United States",
                "language": "English",
                "socialimage": "https://example.com/img1.jpg",
            },
            {
                "url": "https://news.test/ai-2",
                "title": "AI breakthrough two",
                "seendate": "20260628T130000Z",
                "domain": "news.test",
                "sourcecountry": "United Kingdom",
                "language": "English",
            },
        ]
    }


def test_time_window_uses_startdatetime_when_no_timespan() -> None:
    client = _mock_client(_articles_payload())
    config = GDELTConfig(enabled=True, query="ai")
    scraper = GDELTScraper(config, client)

    asyncio.run(scraper.fetch(SINCE))

    params = client.get.call_args.kwargs["params"]
    assert params["startdatetime"] == SINCE.strftime("%Y%m%d%H%M%S")
    assert "enddatetime" in params
    assert "timespan" not in params


def test_time_window_uses_timespan_when_set() -> None:
    client = _mock_client(_articles_payload())
    config = GDELTConfig(enabled=True, query="ai", timespan="24h")
    scraper = GDELTScraper(config, client)

    asyncio.run(scraper.fetch(SINCE))

    params = client.get.call_args.kwargs["params"]
    assert params["timespan"] == "24h"
    assert "startdatetime" not in params
    assert "enddatetime" not in params


def test_language_and_country_appended_to_query() -> None:
    client = _mock_client(_articles_payload())
    config = GDELTConfig(
        enabled=True, query="ai", language="english", country="US"
    )
    scraper = GDELTScraper(config, client)

    asyncio.run(scraper.fetch(SINCE))

    params = client.get.call_args.kwargs["params"]
    assert params["query"] == "ai sourcelang:english sourcecountry:US"


def test_parses_articles_into_content_items() -> None:
    client = _mock_client(_articles_payload())
    config = GDELTConfig(enabled=True, query="ai", profile="gdelt-profile")
    scraper = GDELTScraper(config, client)

    items = asyncio.run(scraper.fetch(SINCE)).items

    assert len(items) == 2
    first = items[0]
    assert str(first.url) == "https://example.com/ai-1"
    assert first.title == "AI breakthrough one"
    assert first.published_at == datetime(2026, 6, 28, 12, 0, 0, tzinfo=UTC)
    assert first.metadata["domain"] == "example.com"
    assert first.metadata["sourcecountry"] == "United States"
    assert first.id.startswith("gdelt:article:")
    assert first.profile == "gdelt-profile"


@pytest.mark.parametrize("enabled, query", [(False, "ai"), (True, "   ")])
def test_disabled_or_blank_query_skips_request(enabled, query):
    client = AsyncMock()
    scraper = GDELTScraper(GDELTConfig(enabled=enabled, query=query), client)
    assert asyncio.run(scraper.fetch(SINCE)).items == []
    client.get.assert_not_awaited()


def test_http_error_returns_empty() -> None:
    client = AsyncMock()
    client.get.side_effect = httpx.HTTPError("boom")
    config = GDELTConfig(enabled=True, query="ai")
    scraper = GDELTScraper(config, client)

    assert asyncio.run(scraper.fetch(SINCE)).items == []


def test_missing_articles_key_returns_empty() -> None:
    client = _mock_client({"foo": "bar"})
    config = GDELTConfig(enabled=True, query="ai")
    scraper = GDELTScraper(config, client)

    assert asyncio.run(scraper.fetch(SINCE)).items == []


def test_bad_article_is_skipped_not_crashing() -> None:
    payload = {
        "articles": [
            {  # missing url -> skipped
                "title": "No URL",
                "seendate": "20260628T120000Z",
                "domain": "example.com",
            },
            {  # unparseable seendate -> skipped
                "url": "https://example.com/bad-date",
                "title": "Bad date",
                "seendate": "not-a-date",
                "domain": "example.com",
            },
            {  # valid -> kept
                "url": "https://example.com/good",
                "title": "Good one",
                "seendate": "20260628T140000Z",
                "domain": "example.com",
            },
        ]
    }
    client = _mock_client(payload)
    config = GDELTConfig(enabled=True, query="ai")
    scraper = GDELTScraper(config, client)

    items = asyncio.run(scraper.fetch(SINCE)).items

    assert len(items) == 1
    assert str(items[0].url) == "https://example.com/good"


def test_plain_text_error_is_shown_to_the_user() -> None:
    message = "Queries containing OR'd terms must be surrounded by ()."
    response = httpx.Response(200, text=f"\x1b{message}\n", request=httpx.Request("GET", "https://example.com"))
    client = AsyncMock()
    client.get.return_value = response
    scraper = GDELTScraper(GDELTConfig(enabled=True, query="ai OR robots"), client)

    result = asyncio.run(scraper.fetch(SINCE))

    assert result.items == []
    assert f"GDELT returned no JSON: {message}" in result.failures["articles"]


def test_non_string_article_fields_do_not_discard_valid_siblings() -> None:
    good = _articles_payload()["articles"][0]
    payload = {"articles": [
        {**good, "title": {"unexpected": "object"}},
        {**good, "url": 42},
        {**good, "seendate": ["20260628T120000Z"]},
        good,
    ]}
    scraper = GDELTScraper(GDELTConfig(enabled=True, query="ai"), _mock_client(payload))
    result = asyncio.run(scraper.fetch(SINCE))
    assert result.status == "success"
    assert [item.title for item in result.items] == [good["title"]]


@pytest.mark.parametrize("status, delay, final_status, attempts", [
    (429, "7", 200, 2),
    (429, "7", 429, 2),
    (429, "61", 429, 1),
    (500, "7", 500, 1),
], ids=["recovered", "still-limited", "over-budget", "server-error"])
def test_retry_only_once_within_budget(monkeypatch, status, delay, final_status, attempts):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(status, headers={"Retry-After": delay})
        return httpx.Response(final_status, json=_articles_payload())

    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await GDELTScraper(GDELTConfig(enabled=True, query="ai"), client).fetch(SINCE)

    result = asyncio.run(run())
    assert len(requests) == attempts
    if attempts == 2:
        assert requests[0].url == requests[1].url
        sleep.assert_awaited_once_with(float(delay))
    else:
        sleep.assert_not_awaited()
    if final_status == 200:
        assert result.status == "success" and len(result.items) == 2
    else:
        assert result.status == "failure" and not result.items
        assert str(final_status) in result.failures["articles"]
