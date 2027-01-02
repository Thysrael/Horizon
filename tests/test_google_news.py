from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from src.models import GoogleNewsConfig
from src.scrapers.google_news import GoogleNewsScraper


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _feed(items_xml: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <title>Google News</title>
      {items_xml}
    </channel></rss>
    """


def _item(
    title: str,
    link: str,
    pub: str = "Sat, 27 Jun 2026 12:00:00 GMT",
    source: str | None = "Publisher",
) -> str:
    source_tag = f"<source>{source}</source>" if source is not None else ""
    return f"""
      <item>
        <title>{title}</title>
        <link>{link}</link>
        <guid>{link}</guid>
        <pubDate>{pub}</pubDate>
        <description>Summary text</description>
        {source_tag}
      </item>
    """


def _mock_client(text: str) -> AsyncMock:
    response = MagicMock()
    response.status_code = 200
    response.text = text
    response.content = text.encode("utf-8")
    response.raise_for_status.return_value = None
    client = AsyncMock()
    client.get.return_value = response
    return client


def test_short_window_uses_when_operator() -> None:
    client = _mock_client(_feed(_item("Foo - Publisher", "https://example.com/a")))
    config = GoogleNewsConfig(enabled=True, query="ai")
    scraper = GoogleNewsScraper(config, client)

    since = _now() - timedelta(hours=24)
    asyncio.run(scraper.fetch(since))

    q = client.get.call_args.kwargs["params"]["q"]
    assert "when:" in q
    assert q.endswith("h")
    assert q.startswith("ai ")


def test_long_window_uses_after_operator() -> None:
    client = _mock_client(_feed(_item("Foo - Publisher", "https://example.com/a")))
    config = GoogleNewsConfig(enabled=True, query="ai")
    scraper = GoogleNewsScraper(config, client)

    since = _now() - timedelta(days=30)
    asyncio.run(scraper.fetch(since))

    q = client.get.call_args.kwargs["params"]["q"]
    assert "after:" in q
    assert "when:" not in q


def test_ceid_defaults_when_unset() -> None:
    client = _mock_client(_feed(_item("Foo - Publisher", "https://example.com/a")))
    config = GoogleNewsConfig(enabled=True, query="ai", language="en", country="US")
    scraper = GoogleNewsScraper(config, client)

    asyncio.run(scraper.fetch(_now() - timedelta(hours=6)))

    params = client.get.call_args.kwargs["params"]
    assert params["ceid"] == "US:en"
    assert params["hl"] == "en"
    assert params["gl"] == "US"


def test_parses_feed_into_content_items() -> None:
    items_xml = _item(
        "Headline One - Publisher",
        "https://example.com/a",
        pub="Sat, 27 Jun 2026 12:00:00 GMT",
    ) + _item(
        "Headline Two - Other",
        "https://example.com/b",
        pub="Sat, 27 Jun 2026 13:00:00 GMT",
        source="Other",
    )
    items_xml = items_xml.replace(
        "Summary text",
        '<![CDATA[<ol><li><a href="https://example.com">R&amp;D</a>&nbsp;News</li>'
        '<li>Latency &lt; 10ms</li></ol>]]>',
        1,
    )
    client = _mock_client(_feed(items_xml))
    config = GoogleNewsConfig(
        enabled=True, query="ai", profile="google-news-profile"
    )
    scraper = GoogleNewsScraper(config, client)

    items = asyncio.run(scraper.fetch(_now() - timedelta(days=365))).items

    assert len(items) == 2
    first = items[0]
    assert first.title == "Headline One - Publisher"
    assert first.content == "R&D News\n\nLatency < 10ms"
    assert items[1].content == "Summary text"
    assert str(first.url) == "https://example.com/a"
    assert first.published_at == datetime(2026, 6, 27, 12, 0, 0, tzinfo=timezone.utc)
    assert first.id.startswith("google_news:article:")
    assert first.metadata["gn_query"] == "ai"
    assert first.metadata["source_name"] == "Publisher"
    assert first.profile == "google-news-profile"


@pytest.mark.parametrize("enabled, query", [(False, "ai"), (True, "   ")])
def test_disabled_or_blank_query_skips_request(enabled, query):
    client = AsyncMock()
    scraper = GoogleNewsScraper(GoogleNewsConfig(enabled=enabled, query=query), client)
    assert asyncio.run(scraper.fetch(_now())).items == []
    client.get.assert_not_awaited()


def test_http_error_returns_empty() -> None:
    client = AsyncMock()
    client.get.side_effect = httpx.HTTPError("boom")
    config = GoogleNewsConfig(enabled=True, query="ai")
    scraper = GoogleNewsScraper(config, client)

    assert asyncio.run(scraper.fetch(_now())).items == []


def test_entry_missing_link_or_title_is_skipped() -> None:
    items_xml = (
        _item("", "https://example.com/no-title")  # missing title
        + "<item><title>No link</title><pubDate>Sat, 27 Jun 2026 12:00:00 GMT</pubDate></item>"
        + _item("Good - Publisher", "https://example.com/good")
    )
    client = _mock_client(_feed(items_xml))
    config = GoogleNewsConfig(enabled=True, query="ai")
    scraper = GoogleNewsScraper(config, client)

    items = asyncio.run(scraper.fetch(_now() - timedelta(days=365))).items

    assert len(items) == 1
    assert str(items[0].url) == "https://example.com/good"


def test_max_results_cap() -> None:
    items_xml = "".join(
        _item(f"Item {i} - Pub", f"https://example.com/{i}") for i in range(5)
    )
    client = _mock_client(_feed(items_xml))
    config = GoogleNewsConfig(enabled=True, query="ai", max_results=2)
    scraper = GoogleNewsScraper(config, client)

    items = asyncio.run(scraper.fetch(_now() - timedelta(days=365))).items

    assert len(items) == 2


def test_precise_since_filter_runs_before_max_results_cap() -> None:
    items_xml = (
        _item("Old", "https://example.com/old", pub="Sat, 27 Jun 2026 11:59:59 GMT")
        + _item("Current", "https://example.com/current", pub="Sat, 27 Jun 2026 12:00:00 GMT")
    )
    scraper = GoogleNewsScraper(
        GoogleNewsConfig(enabled=True, query="ai", max_results=1), _mock_client(_feed(items_xml)),
    )
    result = asyncio.run(scraper.fetch(datetime(2026, 6, 27, 12, tzinfo=timezone.utc)))
    assert [item.title for item in result.items] == ["Current"]


@pytest.mark.parametrize("dates", [
    {"published": "27 Jun 2026 12:00:00"},
    {"published": "invalid", "updated": "27 Jun 2026 17:30:00 +0530"},
    {"created_parsed": (2026, 6, 27, 12, 0, 0, 5, 178, 0)},
])
def test_entry_dates_are_normalized_to_utc(dates):
    scraper = GoogleNewsScraper(GoogleNewsConfig(enabled=True, query="ai"), AsyncMock())
    item = scraper._entry_to_item({"title": "Update", "link": "https://example.com/news", **dates})
    assert item.published_at.isoformat() == "2026-06-27T12:00:00+00:00"
@pytest.mark.parametrize(
    "entry, expected",
    [
        (
            {"summary": "", "description": "Fallback description"},
            "Fallback description",
        ),
        (
            {
                "summary": "<p><br/></p>",
                "summary_detail": {"type": "text/html"},
                "description": "Fallback description",
            },
            "Fallback description",
        ),
        (
            {
                "summary": "   ",
                "description": "",
                "content": [
                    {"type": "image/png", "value": "not-text"},
                    {"type": "text/html", "value": "<p></p>"},
                    {"type": "text/html; charset=utf-8", "value": "<p>Body text</p>"},
                ],
            },
            "Body text",
        ),
        (
            {"summary": "   "},
            None,
        ),
    ],
)
def test_extract_content_falls_back_past_blank_or_non_text_fields(entry, expected):
    assert GoogleNewsScraper._extract_content(entry) == expected


def test_empty_description_falls_back_to_content_encoded() -> None:
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
      <channel>
        <title>Google News</title>
        <item>
          <title>Encoded Body - Publisher</title>
          <link>https://example.com/encoded</link>
          <guid>https://example.com/encoded</guid>
          <pubDate>Sat, 27 Jun 2026 12:00:00 GMT</pubDate>
          <description></description>
          <content:encoded><![CDATA[<p>Full article body</p>]]></content:encoded>
        </item>
      </channel>
    </rss>"""
    scraper = GoogleNewsScraper(GoogleNewsConfig(enabled=True, query="ai"), _mock_client(xml))
    items = asyncio.run(scraper.fetch(datetime(2026, 6, 26, tzinfo=timezone.utc))).items
    assert len(items) == 1
    assert items[0].content == "Full article body"
