from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging
from unittest.mock import AsyncMock
from unittest.mock import MagicMock

import feedparser
import httpx
import pytest

from src.models import RSSSourceConfig
from src.scrapers.feed import parse_feed_date
from src.scrapers.rss import RSSScraper

_FEED = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Test</title>
  <item>
    <guid>entry-1</guid>
    <title>Item 1</title>
    <link>https://example.com/item-1</link>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
    <description>Short summary from feed.</description>
  </item>
</channel></rss>
"""
_SINCE = datetime(2026, 4, 24, 0, 0, tzinfo=timezone.utc)


def _make_feed_client(feed_text: str) -> AsyncMock:
    response = MagicMock()
    response.text = feed_text
    response.content = feed_text.encode("utf-8")
    response.headers = {}
    response.history = []
    response.raise_for_status.return_value = None
    client = AsyncMock()
    client.get.return_value = response
    return client


def test_rss_ids_are_deterministic() -> None:
    client = _make_feed_client(_FEED)
    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed.xml", profile="rss-profile"
    )
    scraper = RSSScraper([source], client)

    first_item = asyncio.run(scraper.fetch(_SINCE)).items[0]
    first = first_item.id
    second = asyncio.run(scraper.fetch(_SINCE)).items[0].id

    assert first == second
    assert first == "rss:example.com_feed.xml:5e2d5d1e58e94d76"
    assert first_item.profile == "rss-profile"


@pytest.mark.parametrize("guid", ["", "   "], ids=["empty", "whitespace"])
def test_blank_guids_use_article_links_for_ids(guid) -> None:
    def item(link):
        return f"""<item><title>Daily update</title><link>{link}</link>
            <guid isPermaLink="false">{guid}</guid>
            <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate></item>"""

    links = ["https://example.com/a", "https://example.com/b"]
    entries = "".join(item(link) for link in links)
    feed = f'<rss version="2.0"><channel><title>Test</title>{entries}</channel></rss>'
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    async def fetch(body):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
        async with httpx.AsyncClient(transport=transport) as client:
            return await RSSScraper([source], client).fetch(_SINCE)

    result = asyncio.run(fetch(feed))
    without_guid = asyncio.run(fetch(feed.replace(f'<guid isPermaLink="false">{guid}</guid>', "")))
    assert [str(i.url) for i in result.items] == links
    assert len({i.id for i in result.items}) == 2
    assert [i.id for i in result.items] == [i.id for i in without_guid.items]


def test_timezone_less_pubdate_is_treated_as_utc() -> None:
    client = _make_feed_client(_FEED.replace(" GMT", ""))
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")
    scraper = RSSScraper([source], client)

    items = asyncio.run(scraper.fetch(_SINCE)).items

    assert len(items) == 1
    assert items[0].published_at == datetime(
        2026, 4, 24, 12, 0, tzinfo=timezone.utc
    )


def _make_registry(name: str, extractor):
    registry = MagicMock()
    registry.get.side_effect = lambda n: extractor if n == name else None
    return registry


def test_content_extractor_replaces_feed_content() -> None:
    client = _make_feed_client(_FEED)
    extractor = AsyncMock()
    extractor.extract.return_value = "Full article text from extractor."

    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed.xml", content_extractor="my-ext"
    )
    scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))
    items = asyncio.run(scraper.fetch(_SINCE)).items

    assert len(items) == 1
    assert items[0].content == "Full article text from extractor."
    extractor.extract.assert_awaited_once_with("https://example.com/item-1", client)


def test_concurrent_feeds_share_extraction_only_within_one_fetch():
    sources = [
        RSSSourceConfig(name=name, url=f"https://{name}.example/feed", profile=name,
                        category=name, content_extractor="full")
        for name in ("all", "tech")
    ]
    extractor = AsyncMock()

    async def extract(url, client):
        await asyncio.sleep(0.01)  # Let the other feed reach the same article.
        return f"Article {extractor.extract.await_count}"

    extractor.extract.side_effect = extract
    scraper = RSSScraper(sources, _make_feed_client(_FEED), _make_registry("full", extractor))
    for run in (1, 2):
        result = asyncio.run(scraper.fetch(_SINCE))
        assert extractor.extract.await_count == run
        assert [i.content for i in result.items] == [f"Article {run}"] * 2
        assert [(i.profile, i.metadata["category"]) for i in result.items] == [
            ("all", "all"), ("tech", "tech"),
        ]
        assert result.items[0].id != result.items[1].id


_THREE_ENTRIES = _FEED.replace(
    "</channel>",
    """<item>
    <guid>entry-2</guid><title>Item 2</title>
    <link>https://example.com/item-2</link>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
  </item>
  <item>
    <guid>entry-3</guid><title>Item 3</title>
    <link>https://example.com/item-3</link>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
  </item>
</channel>""",
)


def test_extraction_retries_misses_and_keys_by_extractor_and_exact_url():
    feed = _THREE_ENTRIES.replace("item-2", "item-1").replace("item-3", "item-1?utm_source=rss")
    sources = [
        RSSSourceConfig(name=name, url=f"https://example.com/{name}", content_extractor=name)
        for name in ("full", "plain")
    ]
    registry = MagicMock()
    registry.get.return_value.extract = AsyncMock(side_effect=[
        None, "Full", "Tracked full", "Plain", "Tracked plain",
    ])
    result = asyncio.run(RSSScraper(sources, _make_feed_client(feed), registry).fetch(_SINCE))
    assert [i.content for i in result.items] == [
        "Short summary from feed.", "Full", "Tracked full", "Plain", "Plain", "Tracked plain",
    ]


def test_invalid_entry_url_keeps_siblings_and_reports_warning(caplog) -> None:
    feed = _THREE_ENTRIES.replace("https://example.com/item-2", "mailto:invalid")
    client = _make_feed_client(feed)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    with caplog.at_level(logging.WARNING, logger="src.scrapers.rss"):
        result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert [item.title for item in result.items] == ["Item 1", "Item 3"]
    assert result.status == "partial_failure"
    assert result.successful == 1
    assert set(result.failures) == {"Test/entry:2"}
    assert result.failures["Test/entry:2"].startswith("ValidationError:")
    assert len(caplog.records) == 1
    warning = caplog.records[0].getMessage()
    assert "Test/entry:2" in warning
    assert "ValidationError" in warning
    assert "validation error" in warning
    assert "mailto:invalid" not in warning
    assert "input_value" not in warning


def test_invalid_entry_tags_keep_siblings(monkeypatch, caplog) -> None:
    parsed = feedparser.parse(_THREE_ENTRIES)
    parsed.entries[1]["tags"] = [object()]
    monkeypatch.setattr(feedparser, "parse", lambda _, **kwargs: parsed)
    client = _make_feed_client(_THREE_ENTRIES)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    with caplog.at_level(logging.WARNING, logger="src.scrapers.rss"):
        result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert [item.title for item in result.items] == ["Item 1", "Item 3"]
    assert result.status == "partial_failure"
    assert set(result.failures) == {"Test/entry:2"}
    assert "AttributeError" in caplog.text
    assert "term" in caplog.text


def test_all_invalid_entries_report_each_failure() -> None:
    feed = _THREE_ENTRIES.replace("https://example.com/item-", "mailto:invalid-")
    client = _make_feed_client(feed)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.items == []
    assert result.status == "failure"
    assert result.successful == 0
    assert set(result.failures) == {
        "Test/entry:1", "Test/entry:2", "Test/entry:3"
    }


@pytest.mark.parametrize("feed", [
    '<rss version="2.0"><channel/></rss>',
    _FEED.replace("Fri, 24 Apr 2026 12:00:00 GMT", "not a date"),
    _FEED.replace("24 Apr", "23 Apr"),
], ids=["empty", "undated", "old"])
def test_empty_or_filtered_feed_is_successful(feed) -> None:
    client = _make_feed_client(feed)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.items == []
    assert result.status == "empty"
    assert result.successful == 1
    assert result.failures == {}


def test_http_error_remains_a_feed_failure() -> None:
    client = _make_feed_client(_FEED)
    client.get.return_value.raise_for_status.side_effect = httpx.HTTPStatusError(
        "Service unavailable", request=httpx.Request("GET", "https://example.com/feed.xml"),
        response=httpx.Response(503),
    )
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.items == []
    assert result.status == "failure"
    assert result.successful == 0
    assert set(result.failures) == {"Test"}
    assert result.failures["Test"].startswith("HTTPStatusError:")


@pytest.mark.parametrize("parse_raises", [False, True], ids=["bozo", "exception"])
def test_parser_error_remains_a_feed_failure(monkeypatch, parse_raises) -> None:
    if parse_raises:
        def parse(_, **kwargs):
            raise ValueError("Parser failed")
        monkeypatch.setattr(feedparser, "parse", parse)
    client = _make_feed_client("not an RSS feed")
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.items == []
    assert result.status == "failure"
    assert result.successful == 0
    assert set(result.failures) == {"Test"}
    assert result.failures["Test"].startswith("ValueError:")


def test_date_processing_error_is_isolated(monkeypatch) -> None:
    client = _make_feed_client(_THREE_ENTRIES)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")
    scraper = RSSScraper([source], client)

    def parse(entry):
        if entry.title == "Item 2":
            raise TypeError("Unexpected date object")
        return parse_feed_date(entry)

    monkeypatch.setattr("src.scrapers.rss.parse_feed_date", parse)
    result = asyncio.run(scraper.fetch(_SINCE))

    assert [item.title for item in result.items] == ["Item 1", "Item 3"]
    assert result.status == "partial_failure"
    assert result.failures == {"Test/entry:2": "TypeError: Unexpected date object"}


def test_extractor_error_is_isolated_and_reason_is_concise(caplog) -> None:
    client = _make_feed_client(_THREE_ENTRIES)
    extractor = AsyncMock()
    extractor.extract.side_effect = ["First article", RuntimeError(
        "Extraction failed\nentry payload must not be logged"
    ), "Third article"]
    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed.xml", content_extractor="my-ext"
    )
    scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))

    with caplog.at_level(logging.WARNING, logger="src.scrapers.rss"):
        result = asyncio.run(scraper.fetch(_SINCE))

    assert [item.content for item in result.items] == ["First article", "Third article"]
    assert result.status == "partial_failure"
    assert result.failures == {"Test/entry:2": "RuntimeError: Extraction failed"}
    assert "entry payload" not in caplog.text


def test_entry_cancellation_propagates() -> None:
    client = _make_feed_client(_FEED)
    extractor = AsyncMock()
    extractor.extract.side_effect = asyncio.CancelledError()
    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed.xml", content_extractor="my-ext"
    )
    scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(scraper.fetch(_SINCE))


def test_content_extractor_falls_back_on_none() -> None:
    client = _make_feed_client(_FEED)
    extractor = AsyncMock()
    extractor.extract.return_value = None  # extraction failed

    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed.xml", content_extractor="my-ext"
    )
    scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))
    items = asyncio.run(scraper.fetch(_SINCE)).items

    assert len(items) == 1
    assert items[0].content == "Short summary from feed."


def test_unknown_extractor_name_ignored() -> None:
    client = _make_feed_client(_FEED)
    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed.xml", content_extractor="nonexistent"
    )
    scraper = RSSScraper([source], client, extractors=_make_registry("other", AsyncMock()))
    items = asyncio.run(scraper.fetch(_SINCE)).items

    assert len(items) == 1
    assert items[0].content == "Short summary from feed."


_FULL_CONTENT = "<p>The <strong>full</strong> article about R&amp;D includes &lt;b&gt;.</p>"
_FULL_TEXT = "The full article about R&D includes <b>."
_FULL_RSS_FEED = _FEED.replace(
    '<rss version="2.0">',
    '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
).replace(
    "</item>", f"<content:encoded><![CDATA[{_FULL_CONTENT}]]></content:encoded></item>"
)
_FULL_ATOM_FEED = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Test</title><id>https://example.com/</id>
  <updated>2026-04-24T12:00:00Z</updated>
  <entry>
    <id>entry-1</id><title>Item 1</title>
    <link href="https://example.com/item-1"/>
    <updated>2026-04-24T12:00:00Z</updated>
    <summary>Short summary from feed.</summary>
    <content type="html"><![CDATA[{_FULL_CONTENT}]]></content>
  </entry>
</feed>
"""


@pytest.mark.parametrize("feed,link,expected", [
    (_FEED, "/articles/1", "https://news.example/articles/1"),
    (_FULL_ATOM_FEED, "posts/1", "https://news.example/daily/posts/1"),
    (_FEED, "//blog.example/post", "https://blog.example/post"),
    (
        _FEED.replace("<item>", '<item xml:base="../archive/">'),
        "posts/1",
        "https://news.example/archive/posts/1",
    ),
], ids=["root-relative", "path-relative", "protocol-relative", "xml-base"])
def test_relative_links_use_final_feed_url_for_item_and_extractor(feed, link, expected) -> None:
    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed", content_extractor="my-ext"
    )
    extractor = AsyncMock()
    extractor.extract.return_value = None

    def respond(request):
        if request.url.host == "example.com":
            return httpx.Response(302, headers={
                "Location": "https://user:pass@news.example/daily/feed.xml?key=secret",
            })
        return httpx.Response(200, text=feed.replace("https://example.com/item-1", link))

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))
            result = await scraper.fetch(_SINCE)
            assert [str(item.url) for item in result.items] == [expected]
            extractor.extract.assert_awaited_once_with(expected, client)

    asyncio.run(run())


@pytest.mark.parametrize("headers,expected", [
    ({}, "https://news.example/a/b/posts/1"),
    ({"Content-Location": "../archive/"}, "https://news.example/a/archive/posts/1"),
    ({"Content-Location": "https://blog.example/news/"}, "https://blog.example/news/posts/1"),
])
def test_relative_links_without_redirect(headers, expected) -> None:
    source = RSSSourceConfig(
        name="Test", url="https://news.example/a/b/feed.xml", content_extractor="my-ext"
    )
    client = _make_feed_client(_FEED.replace("https://example.com/item-1", "posts/1"))
    client.get.return_value.headers = httpx.Headers(headers)
    extractor = AsyncMock()
    extractor.extract.return_value = None
    scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))

    item, = asyncio.run(scraper.fetch(_SINCE)).items

    assert str(item.url) == expected
    extractor.extract.assert_awaited_once_with(expected, client)


@pytest.mark.parametrize("feed,expected_hash", [
    (_FEED, "bacf019a9460131b"),
    (_FULL_ATOM_FEED, "bacf019a9460131b"),
    (_FEED.replace("<guid>entry-1</guid>", ""), "14f613e61f33849b"),
], ids=["rss-guid", "atom-id", "link-as-id"])
def test_relative_xml_base_preserves_entry_id(feed, expected_hash) -> None:
    feed = feed.replace("<channel>", '<channel xml:base="../archive/">')
    feed = feed.replace("<entry>", '<entry xml:base="../archive/">')
    client = _make_feed_client(feed.replace("https://example.com/item-1", "posts/1"))
    source = RSSSourceConfig(
        name="Test", url="https://news.example/daily/feed.xml", content_extractor="my-ext"
    )
    extractor = AsyncMock()
    extractor.extract.return_value = None
    scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))

    item, = asyncio.run(scraper.fetch(_SINCE)).items

    assert item.id == f"rss:news.example_daily_feed.xml:{expected_hash}"
    assert str(item.url) == "https://news.example/archive/posts/1"
    extractor.extract.assert_awaited_once_with(str(item.url), client)


@pytest.mark.parametrize("feed", [_FULL_RSS_FEED, _FULL_ATOM_FEED], ids=["rss", "atom"])
def test_full_feed_content_is_not_hidden_by_summary(feed) -> None:
    client = _make_feed_client(feed)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.status == "success"
    assert len(result.items) == 1
    assert result.items[0].content == _FULL_TEXT


@pytest.mark.parametrize("title, expected", [
    ("R&amp;amp;D &lt;b&gt;news&lt;/b&gt;", "R&D news"),
    ("New AI R&amp;D", "New AI R&D"),
    ("<![CDATA[Report on AT&T]]>", "Report on AT&T"),
])
def test_atom_decodes_html_title_but_preserves_plain_content(title, expected):
    literal = "Use <b> and &amp; literally in this code example."
    feed = _FULL_ATOM_FEED.replace(
        "<title>Item 1</title>", f'<title type="html">{title}</title>'
    ).replace('<content type="html">', '<content type="text">').replace(_FULL_CONTENT, literal)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")
    result = asyncio.run(RSSScraper([source], _make_feed_client(feed)).fetch(_SINCE))
    [item] = result.items
    assert item.title == expected
    assert item.content == literal


def test_atom_parameterized_xhtml_content_is_not_hidden_by_summary() -> None:
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Test</title><id>https://example.com/</id>
  <updated>2026-04-24T12:00:00Z</updated>
  <author><name>Example</name></author>
  <entry>
    <id>https://example.com/item-1</id><title>Item 1</title>
    <link href="https://example.com/item-1"/>
    <updated>2026-04-24T12:00:00Z</updated>
    <summary>Short summary from feed.</summary>
    <content type="application/xhtml+xml; charset=utf-8"><![CDATA[{_FULL_CONTENT}]]></content>
  </entry>
</feed>
"""
    parsed = feedparser.parse(feed)
    assert not parsed.bozo
    assert parsed.entries[0].content[0].type == "application/xhtml+xml; charset=utf-8"
    assert parsed.entries[0].content[0].value == _FULL_CONTENT
    client = _make_feed_client(feed)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.status == "success"
    assert len(result.items) == 1
    assert result.items[0].content == _FULL_TEXT


def test_atom_inline_png_content_does_not_hide_summary() -> None:
    png = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
        "+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Test</title><id>https://example.com/</id>
  <updated>2026-04-24T12:00:00Z</updated>
  <author><name>Example</name></author>
  <entry>
    <id>https://example.com/item-1</id><title>Item 1</title>
    <link href="https://example.com/item-1"/>
    <updated>2026-04-24T12:00:00Z</updated>
    <summary>Readable summary.</summary>
    <content type="image/png">{png}</content>
  </entry>
</feed>
"""
    parsed = feedparser.parse(feed)
    assert not parsed.bozo
    assert parsed.entries[0].content[0].type == "image/png"
    assert parsed.entries[0].content[0].value == png
    client = _make_feed_client(feed)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.status == "success"
    assert len(result.items) == 1
    assert result.items[0].content == "Readable summary."


def test_atom_summary_separates_adjacent_earthquake_details():
    # Reduced from the USGS daily Atom feed, event aka2026zxfjpx.
    entry = feedparser.parse(
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><summary type="html"><![CDATA['
        '<dl><dt>Time</dt><dd>2026-12-31 11:42:05 UTC</dd>'
        '<dd>2026-12-31 11:42:05 UTC at epicenter</dd>'
        '<dt>Location</dt><dd>61.202°N 147.773°W</dd><dt>Depth</dt><dd>22.90 km</dd></dl>'
        ']]></summary></entry></feed>'
    ).entries[0]
    scraper = RSSScraper([], _make_feed_client(_FEED))
    assert scraper._extract_content(entry).splitlines() == [
        "Time", "2026-12-31 11:42:05 UTC", "2026-12-31 11:42:05 UTC at epicenter",
        "Location", "61.202°N 147.773°W", "Depth", "22.90 km",
    ]


@pytest.mark.parametrize("fields,expected", [
    ({"content": [{"value": "whole"}], "summary": "tease"}, "whole"),
    ({"content": [{"value": "short"}], "summary": "A longer summary"}, "A longer summary"),
    ({"content": [{"value": "tiny"}, {"value": "The longest alternative"}],
      "summary": "A summary"}, "The longest alternative"),
    ({"content": [{"value": "first"}, {"value": "later"}]}, "first"),
    ({"content": [{"value": "Article"}], "summary": "  \n"}, "Article"),
    ({"content": [{"value": "Article"}], "summary": None}, "Article"),
    ({"content": [None, "not a mapping", {"value": 42}, {"value": "Full article"}],
      "summary": "Teaser"}, "Full article"),
    ({"content": [{"value": 42}], "summary": "Text summary"}, "Text summary"),
    ({"content": [{"value": "  \n"}], "summary": ""}, ""),
    ({}, ""),
    ({"description": "Description only"}, "Description only"),
    ({"content": [{}]}, ""),
    ({"content": 42, "summary": "Fallback summary"}, "Fallback summary"),
    ({"content": [{"type": "text/html", "value": "<a href='https://example.com'>Go</a>"}],
      "summary": "A useful summary"}, "A useful summary"),
    ({"content": [{"type": "text/markdown", "value": "Example: `<b>` &amp;"}]}, "Example: `<b>` &amp;"),
    ({"content": [{"value": "  <p>" + "article " * 3000 + "</p>\n"}],
      "summary": "Teaser"}, "  <p>" + "article " * 3000 + "</p>\n"),
], ids=[
    "content_wins_tie", "longer_summary", "later_content", "first_content_wins_tie",
    "blank_summary", "nonstring_summary", "malformed_alternatives", "nonstring_values",
    "blank_candidates", "missing_candidates", "description_only", "missing_value",
    "malformed_content_container", "ignore_markup_length", "literal_markdown", "preserve_representation",
])
def test_content_selection_candidates(fields, expected) -> None:
    scraper = RSSScraper([], _make_feed_client(_FEED))

    assert scraper._extract_content(feedparser.FeedParserDict(fields)) == expected


@pytest.mark.parametrize("media_type,is_text", [
    ("", True),
    ("text/plain", True),
    ("text/html", True),
    ("text/markdown", True),
    ("html", True),
    ("xhtml", True),
    ("application/xhtml+xml", True),
    ("application/xhtml+xml; charset=utf-8", True),
    (" APPLICATION/XHTML+XML ; charset=UTF-8 ", True),
    ("text/plain; charset=utf-8", True),
    ("image/png", False),
    ("audio/mpeg", False),
    ("application/octet-stream", False),
    ("application/xml", False),
    (None, False),
    (42, False),
])
def test_content_selection_respects_media_type(media_type, is_text) -> None:
    scraper = RSSScraper([], _make_feed_client(_FEED))
    entry = feedparser.FeedParserDict({
        "content": [{"type": media_type, "value": "Full article"}],
        "summary": "Summary",
    })

    assert scraper._extract_content(entry) == ("Full article" if is_text else "Summary")


@pytest.mark.parametrize("extracted", ["Markdown: `<p>` &amp;", None], ids=["override", "fallback"])
def test_extractor_still_overrides_longest_feed_content(extracted) -> None:
    client = _make_feed_client(_FULL_RSS_FEED)
    extractor = AsyncMock()
    extractor.extract.return_value = extracted
    source = RSSSourceConfig(
        name="Test", url="https://example.com/feed.xml", content_extractor="my-ext"
    )
    scraper = RSSScraper([source], client, extractors=_make_registry("my-ext", extractor))

    result = asyncio.run(scraper.fetch(_SINCE))

    assert result.status == "success"
    assert result.items[0].content == (extracted if extracted is not None else _FULL_TEXT)
    extractor.extract.assert_awaited_once_with("https://example.com/item-1", client)


def test_linkless_entry_strips_credentials_and_query_from_fallback_url_and_id() -> None:
    feed = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Private</title>
  <item>
    <guid isPermaLink="false">entry-no-link</guid>
    <title>No Link</title>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
    <description>Body 1</description>
  </item>
  <item>
    <guid isPermaLink="false">entry-empty-link</guid>
    <title>Empty Link</title>
    <link>   </link>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
    <description>Body 2</description>
  </item>
</channel></rss>
"""
    client = _make_feed_client(feed)
    source = RSSSourceConfig(
        name="Private",
        url="https://user:pass@private.example/headlines/newrss?key=super-secret-token#frag",
    )
    items = asyncio.run(RSSScraper([source], client).fetch(_SINCE)).items

    assert len(items) == 2
    for item in items:
        assert str(item.url) == "https://private.example/headlines/newrss"
        assert "super-secret-token" not in str(item.url)
        assert "user:pass" not in str(item.url)
        assert "super-secret-token" not in item.id
        assert "user:pass" not in item.id
        assert item.id.startswith("rss:private.example_headlines_newrss_q")


def test_linked_entry_does_not_leak_feed_query_credentials_into_item_id() -> None:
    feed = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Private</title>
  <item>
    <guid>entry-linked</guid>
    <title>Linked Item</title>
    <link>https://private.example/article/1</link>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
    <description>Body</description>
  </item>
</channel></rss>
"""
    client = _make_feed_client(feed)
    source = RSSSourceConfig(
        name="Private",
        url="https://private.example/headlines/newrss?key=super-secret-token",
    )
    items = asyncio.run(RSSScraper([source], client).fetch(_SINCE)).items

    assert len(items) == 1
    assert str(items[0].url) == "https://private.example/article/1"
    assert "super-secret-token" not in items[0].id
    assert items[0].id.startswith("rss:private.example_headlines_newrss_q")


def test_feeds_differing_only_by_query_keep_distinct_ids() -> None:
    feed = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Search</title>
  <item>
    <guid isPermaLink="false">shared-guid</guid>
    <title>Shared</title>
    <link>https://example.com/article</link>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
    <description>Body</description>
  </item>
</channel></rss>
"""
    sources = [
        RSSSourceConfig(name="A", url="https://example.com/search?id=1"),
        RSSSourceConfig(name="B", url="https://example.com/search?id=2"),
    ]
    ids = [
        asyncio.run(RSSScraper([source], _make_feed_client(feed)).fetch(_SINCE)).items[0].id
        for source in sources
    ]

    assert ids[0] != ids[1]
    assert all(item_id.startswith("rss:example.com_search_q") for item_id in ids)
    assert all("id=" not in item_id for item_id in ids)


def test_linkless_rss_id_preserves_raw_date_offset(monkeypatch):
    # Without a parsed timestamp, the historical ID includes the original offset.
    feed = feedparser.parse(_FEED)
    feed.entries = [{"title": "Item 1", "published": "Fri, 24 Apr 2026 12:00:00 +0530"}]
    monkeypatch.setattr(feedparser, "parse", lambda *args, **kwargs: feed)
    source = RSSSourceConfig(name="Test", url="https://example.com/feed.xml")
    item, = asyncio.run(RSSScraper([source], _make_feed_client(_FEED)).fetch(_SINCE)).items
    assert item.published_at.isoformat() == "2026-04-24T12:00:00+05:30"
    assert item.id == "rss:example.com_feed.xml:5bb383d0542d4d76"


def test_linkless_entries_without_guid_stay_distinct_and_are_flagged() -> None:
    from src.scrapers.base import URL_IS_FALLBACK_KEY

    feed = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Notes</title>
  <item>
    <title>First</title>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
  </item>
  <item>
    <title>Second</title>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
  </item>
  <item>
    <title>Linked</title>
    <link>https://example.com/linked</link>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
  </item>
</channel></rss>
"""
    source = RSSSourceConfig(name="Notes", url="https://example.com/notes.xml")
    items = asyncio.run(RSSScraper([source], _make_feed_client(feed)).fetch(_SINCE)).items

    assert [item.title for item in items] == ["First", "Second", "Linked"]
    assert len({item.id for item in items}) == 3
    assert items[0].metadata[URL_IS_FALLBACK_KEY] is True
    assert items[1].metadata[URL_IS_FALLBACK_KEY] is True
    assert URL_IS_FALLBACK_KEY not in items[2].metadata


def test_feed_http_error_redacts_expanded_query_credentials(monkeypatch) -> None:
    monkeypatch.setenv("FEED_SECRET", "s3cr3t-value")
    client = _make_feed_client(_FEED)
    expanded = "https://private.example/feed?key=s3cr3t-value"
    client.get.return_value.raise_for_status.side_effect = httpx.HTTPStatusError(
        f"Client error '403 Forbidden' for url '{expanded}'",
        request=httpx.Request("GET", expanded),
        response=httpx.Response(403),
    )
    source = RSSSourceConfig(
        name="Private",
        url="https://private.example/feed?key=${FEED_SECRET}",
    )

    result = asyncio.run(RSSScraper([source], client).fetch(_SINCE))

    assert result.status == "failure"
    assert result.failures["Private"].startswith("HTTPStatusError:")
    assert "403" in result.failures["Private"]
    assert "s3cr3t-value" not in result.failures["Private"]


def test_feed_error_with_malformed_url_is_redacted_without_aborting_other_feeds() -> None:
    good_source = RSSSourceConfig(name="Good", url="https://good.example/feed.xml")
    bad_source = RSSSourceConfig(name="Broken", url="https://broken.example/feed.xml")
    good_response = _make_feed_client(_FEED).get.return_value

    async def fake_get(url: str, **kwargs):
        if "broken.example" in url:
            raise ValueError(
                "Invalid redirect 'https://user:s3cr3t@[broken/feed?token=tok1' "
                "and 'https://other:pw@host.example:99999/feed?token=tok2'"
            )
        return good_response

    client = AsyncMock()
    client.get.side_effect = fake_get

    result = asyncio.run(RSSScraper([bad_source, good_source], client).fetch(_SINCE))

    assert len(result.items) == 1
    assert "Broken" in result.failures
    assert result.failures["Broken"].count("<invalid-url>") == 2
    assert "s3cr3t" not in result.failures["Broken"]
    assert "tok1" not in result.failures["Broken"]
    assert "tok2" not in result.failures["Broken"]