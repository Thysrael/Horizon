from unittest.mock import AsyncMock

import pytest

from src.models import Comment, HackerNewsConfig, SourceType
from src.scrapers.hackernews import HackerNewsScraper


def test_hackernews_html_is_decoded_into_body_and_typed_comments():
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())
    item = scraper._parse_story({
        "id": 42, "time": 1793534400, "title": "Ask HN: AT&amp;T &lt;5ms?",
        "text": "<p>AT&amp;T announced &lt;5ms.</p><p>More evidence.</p>",
    }, [{"by": "reader", "text": "<p>It&#39;s <b>not</b> confirmed&nbsp;yet.</p>"}])
    assert item.title == "Ask HN: AT&T <5ms?"
    assert item.content == "AT&T announced <5ms.\n\nMore evidence."
    assert "It's not confirmed" not in item.content
    assert len(item.comments) == 1
    comment = item.comments[0]
    assert comment.author == "reader"
    assert comment.source_type is SourceType.HACKERNEWS
    assert comment.score is None
    assert comment.replies is None
    assert "It's not confirmed" in comment.text
    assert "<p>" not in comment.text
    assert "<b>" not in comment.text
    assert "&#39;" not in comment.text


def test_hackernews_without_story_text_has_no_body_and_keeps_comments():
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())

    item = scraper._parse_story(
        {"id": 7, "time": 1793534400, "title": "A link"},
        [{"by": "reader", "text": "<p>Useful reply</p>"}],
    )

    assert item.content is None
    assert item.comments == [
        Comment(
            text="Useful reply",
            author="reader",
            source_type=SourceType.HACKERNEWS,
        )
    ]


def test_hackernews_comment_truncation_is_kept_on_the_comment_field():
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())

    item = scraper._parse_story(
        {"id": 8, "time": 1793534400, "title": "A story", "text": "Story body"},
        [{"by": "reader", "text": "x" * 510}],
    )

    assert item.content == "Story body"
    assert len(item.comments[0].text) == 500
    assert item.comments[0].text.endswith("...")


def test_hackernews_paragraphs_without_closing_tags_keep_their_boundaries():
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())
    item = scraper._parse_story(
        {"id": 42, "time": 1793534400, "title": "Ask HN", "text": "Intro<p>First<p>Second"},
        [{"text": "See <a href='https://example.org'>this</a><p>More &amp; more"}],
    )
    assert item.content == "Intro\n\nFirst\n\nSecond"
    assert item.comments[0].text == "See this\n\nMore & more"


def test_hackernews_shortened_links_keep_the_full_url():
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())
    item = scraper._parse_story(
        {
            "id": 43, "time": 1793534400, "title": "Long link",
            "text": (
                'Read <a href="https:&#x2F;&#x2F;example.org&#x2F;a&#x2F;very-long-path" rel="nofollow">'
                "https:&#x2F;&#x2F;example.org&#x2F;a&#x2F;very-long...</a> now"
            ),
        },
        [{"by": "reader", "text": '<a href="https://example.com/post-long" rel="nofollow">https://example.com/post-long...</a>'}],
    )
    assert item.content == "Read https://example.org/a/very-long-path now"
    assert item.comments[0].text == "https://example.com/post-long"


def test_hackernews_ellipsis_that_is_not_a_shortened_link_is_kept():
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())
    item = scraper._parse_story(
        {"id": 44, "time": 1793534400, "title": "Docs", "text": (
            '<a href="https://example.org/docs">Read more...</a> and '
            '<a href="https://example.org/other">...</a>'
        )},
        [],
    )
    assert item.content == "Read more... and ..."


@pytest.mark.parametrize(
    ("raw_url", "expected_url"),
    [
        ("", "https://news.ycombinator.com/item?id=55"),
        (None, "https://news.ycombinator.com/item?id=55"),
        ("   ", "https://news.ycombinator.com/item?id=55"),
        ("item?id=99999", "https://news.ycombinator.com/item?id=99999"),
        ("/item?id=99999", "https://news.ycombinator.com/item?id=99999"),
        ("not a url", "https://news.ycombinator.com/item?id=55"),
        ("https://[broken", "https://news.ycombinator.com/item?id=55"),
        ("ftp://files.example.org/archive.tar.gz", "https://news.ycombinator.com/item?id=55"),
        ("http://exa mple.org/bad", "https://news.ycombinator.com/item?id=55"),
        ("https://example.org/post", "https://example.org/post"),
    ],
)
def test_hackernews_story_url_resolves_relative_and_falls_back_on_invalid(raw_url, expected_url):
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())
    item = scraper._parse_story(
        {"id": 55, "time": 1793534400, "title": "Ask HN", "url": raw_url, "by": None},
        [],
    )
    assert str(item.url) == expected_url
    assert item.author == "unknown"
