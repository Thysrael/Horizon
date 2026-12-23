from unittest.mock import AsyncMock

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


def test_hackernews_text_preserves_code_indentation_and_line_breaks():
    from src.scrapers.hackernews import _html_text
    text = _html_text("<p>Example<br>next line</p><pre>def f():\n    return 1</pre>")
    assert text == "Example\nnext line\n\ndef f():\n    return 1"


def test_hackernews_paragraphs_without_closing_tags_keep_their_boundaries():
    scraper = HackerNewsScraper(HackerNewsConfig(), AsyncMock())
    item = scraper._parse_story(
        {"id": 42, "time": 1793534400, "title": "Ask HN", "text": "Intro<p>First<p>Second"},
        [{"text": "See <a href='https://example.org'>this</a><p>More &amp; more"}],
    )
    assert item.content == "Intro\n\nFirst\n\nSecond"
    assert item.comments[0].text == "See this\n\nMore & more"


def test_whitespace_between_closed_blocks_does_not_add_paragraph_breaks():
    from src.scrapers.hackernews import _html_text

    assert _html_text("<p>A</p>\n<p>B</p>") == "A\n\nB"
    assert _html_text("<div>A</div>   <p>B</p>") == "A\n\nB"
    assert _html_text("<p>A</p>\n  <pre>  x\n\n    y</pre>") == "A\n\n  x\n\n    y"


def test_leading_preformatted_code_indentation_is_preserved():
    from src.scrapers.hackernews import _html_text
    assert _html_text("<pre><code>    indented\n    second</code></pre>") == "    indented\n    second"
