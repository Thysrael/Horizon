import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from src.models import Comment, ContentItem, RSSSourceConfig, SourceType
from src.orchestrator import HorizonOrchestrator
from src.processing.content import render_comments
from src.scrapers.base import URL_IS_FALLBACK_KEY
from src.scrapers.rss import RSSScraper


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def item(
    item_id: str,
    url: str,
    *,
    source_type: SourceType = SourceType.RSS,
    content: str | None = None,
    comments: list[Comment] | None = None,
    metadata: dict | None = None,
    profile: str | list[str] | None = None,
) -> ContentItem:
    return ContentItem(
        id=item_id,
        source_type=source_type,
        title=item_id,
        url=url,
        content=content,
        comments=comments or [],
        published_at=NOW,
        metadata=metadata or {},
        profile=profile,
    )


def merge(items: list[ContentItem]) -> list[ContentItem]:
    orchestrator = object.__new__(HorizonOrchestrator)
    return orchestrator.merge_cross_source_duplicates(items)


def test_normalizes_host_case_default_ports_path_trailing_slash_and_fragment() -> None:
    items = [
        item("one", "https://EXAMPLE.com:443/story/#first"),
        item("two", "https://example.com/story#second", source_type=SourceType.REDDIT),
    ]

    result = merge(items)

    assert len(result) == 1
    assert result[0].metadata["merged_sources"] == ["rss", "reddit"]


def test_preserves_scheme_and_non_default_port_distinctions() -> None:
    items = [
        item("https", "https://example.com/story"),
        item("http", "http://example.com/story"),
        item("custom-port", "https://example.com:8443/story"),
    ]

    result = merge(items)

    assert [merged.id for merged in result] == ["https", "http", "custom-port"]


def test_preserves_meaningful_query_parameters_and_their_order() -> None:
    items = [
        item("page-one", "https://example.com/story?page=1&sort=new"),
        item("page-two", "https://example.com/story?page=2&sort=new"),
        item("reordered", "https://example.com/story?sort=new&page=1"),
    ]

    result = merge(items)

    assert [merged.id for merged in result] == ["page-one", "page-two", "reordered"]


def test_removes_only_common_tracking_parameters() -> None:
    items = [
        item(
            "tracked",
            "https://example.com/story?id=42&utm_source=newsletter&fbclid=abc&GCLID=xyz",
        ),
        item("clean", "https://example.com/story?id=42", source_type=SourceType.REDDIT),
        item("meaningful", "https://example.com/story?id=42&source=newsletter"),
    ]

    result = merge(items)

    assert len(result) == 2
    assert result[0].metadata["merged_sources"] == ["rss", "reddit"]
    assert result[1].id == "meaningful"


def test_merge_preserves_richest_content_and_combines_metadata() -> None:
    items = [
        item("short", "https://example.com/story", content="short", metadata={"score": 12}),
        item(
            "rich",
            "https://example.com/story/",
            source_type=SourceType.REDDIT,
            content="the richer primary content",
            metadata={"comments": 4},
        ),
    ]

    result = merge(items)

    assert len(result) == 1
    assert result[0].id == "rich"
    assert result[0].content == "the richer primary content\n\n--- From rss ---\nshort"
    assert result[0].metadata == {
        "comments": 4,
        "score": 12,
        "merged_sources": ["rss", "reddit"],
    }


def test_returns_deep_copies_without_mutation_and_is_idempotent() -> None:
    singleton = item("single", "https://single.example/item", metadata={"nested": {"value": 1}})
    duplicate = item(
        "duplicate",
        "https://example.com/item",
        content="duplicate content",
        metadata={"nested": {"value": 2}},
    )
    primary = item(
        "primary",
        "https://example.com/item/",
        source_type=SourceType.REDDIT,
        content="primary content is longer",
        metadata={"discussion": {"count": 3}},
    )
    inputs = [singleton, duplicate, primary]
    before = [original.model_dump() for original in inputs]

    first = merge(inputs)
    first_before = [merged.model_dump() for merged in first]
    second = merge(first)

    assert [original.model_dump() for original in inputs] == before
    assert [merged.model_dump() for merged in first] == first_before
    assert second == first
    assert first[0] is not singleton
    assert first[0].metadata is not singleton.metadata
    assert first[0].metadata["nested"] is not singleton.metadata["nested"]
    assert first[1] is not primary
    assert first[1].metadata["nested"] is not duplicate.metadata["nested"]


def test_candidate_profile_routes_are_hashable_and_preserve_route_distinctions() -> None:
    items = [
        item(
            "candidate-one",
            "https://example.com/story",
            profile=["tech-news", "finance-news"],
        ),
        item(
            "candidate-two",
            "https://example.com/story/",
            source_type=SourceType.TELEGRAM,
            profile=["tech-news", "finance-news"],
        ),
        item(
            "different-order",
            "https://example.com/story",
            profile=["finance-news", "tech-news"],
        ),
    ]

    result = merge(items)

    assert len(result) == 2
    assert result[0].metadata["merged_sources"] == ["rss", "telegram"]
    assert result[1].id == "different-order"


def test_merge_keeps_duplicate_source_text_out_of_primary_comments() -> None:
    hn_comment = Comment(
        text="a long discussion about the story",
        author="a",
        source_type=SourceType.HACKERNEWS,
    )
    reddit_comment = Comment(
        text="ok",
        author="b",
        score=2,
        source_type=SourceType.REDDIT,
    )
    items = [
        item(
            "discussion",
            "https://example.com/story",
            source_type=SourceType.HACKERNEWS,
            comments=[hn_comment],
        ),
        item("feed", "https://example.com/story", content="article text"),
        item(
            "thread",
            "https://example.com/story",
            source_type=SourceType.REDDIT,
            content="self text",
            comments=[reddit_comment],
        ),
    ]

    result = merge(items)[0]

    assert result.id == "discussion"
    assert result.content == "--- From rss ---\narticle text\n\n--- From reddit ---\nself text"
    assert result.comments == [hn_comment, reddit_comment]
    assert "a long discussion about the story" not in (result.content or "")
    assert "ok" not in (result.content or "")
    assert render_comments(result.comments, result.source_type) == (
        "[a]: a long discussion about the story\n\n"
        "--- From reddit ---\n"
        "[b (2 pts)]: ok"
    )


def test_primary_richness_counts_body_text_and_comment_text() -> None:
    announcement = item(
        "announcement",
        "https://example.com/story",
        content="tiny",
        comments=[
            Comment(text="x" * 100, author="reader", source_type=SourceType.HACKERNEWS)
        ],
        source_type=SourceType.HACKERNEWS,
    )
    article = item(
        "article",
        "https://example.com/story",
        content="a" * 50,
        source_type=SourceType.RSS,
    )

    result = merge([announcement, article])

    assert len(result) == 1
    assert result[0].id == "announcement"
    assert result[0].content == "tiny\n\n--- From rss ---\n" + "a" * 50
    assert result[0].comments == announcement.comments


def test_merge_with_typed_comments_is_idempotent_and_does_not_mutate_inputs() -> None:
    comment = Comment(
        text="A community reply",
        author="reader",
        source_type=SourceType.HACKERNEWS,
    )
    inputs = [
        item("feed", "https://example.com/story", content="article text"),
        item(
            "discussion",
            "https://example.com/story",
            source_type=SourceType.HACKERNEWS,
            content="story text",
            comments=[comment],
        ),
    ]
    before = [original.model_dump() for original in inputs]

    first = merge(inputs)
    second = merge(first)

    assert [original.model_dump() for original in inputs] == before
    assert second == first
    assert len(first) == 1
    assert len(first[0].comments) == 1
    assert first[0].comments[0] is not comment
    assert first[0].comments[0] == comment


def test_items_with_fallback_urls_are_never_merged() -> None:
    feed_url = "https://example.com/feed"
    items = [
        item("first", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
        item("second", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
        item("real", feed_url),
        item("twin", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
        item("twin", feed_url, metadata={URL_IS_FALLBACK_KEY: True}),
    ]

    result = merge(items)

    assert [merged.id for merged in result] == ["first", "second", "real", "twin", "twin"]
    assert [merged.id for merged in merge(result)] == [merged.id for merged in result]


def test_feed_entries_on_one_page_stay_separate_but_merge_with_their_copies() -> None:
    page = "https://example.com/notes"
    items = [
        item("a", f"{page}#a", metadata={"feed_name": "All"}),
        item("b", f"{page}#b", metadata={"feed_name": "All"}),
        item("again", f"{page}/#a", metadata={"feed_name": "All"}),
        item("other-feed", f"{page}#b", metadata={"feed_name": "News"}),
        item("discussion", f"{page}#a", source_type=SourceType.HACKERNEWS),
        item("page", page, source_type=SourceType.REDDIT),
        item("article", "https://example.com/article", metadata={"feed_name": "All"}),
        item("comments", "https://example.com/article#comments", metadata={"feed_name": "All"}),
    ]

    result = merge(items)

    assert [(merged.id, merged.metadata.get("merged_sources")) for merged in result] == [
        ("a", ["rss", "hackernews"]), ("b", ["rss"]), ("page", None), ("article", ["rss"]),
    ]
    assert merge(result) == result


_LINKLESS_FEED = """<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0"><channel><title>Notes</title>
  <item>
    <guid isPermaLink="false">a</guid>
    <title>First note</title>
    <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
    <description>One</description>
  </item>
  <item>
    <guid isPermaLink="false">b</guid>
    <title>Second note</title>
    <pubDate>Fri, 24 Apr 2026 12:30:00 GMT</pubDate>
    <description>Two</description>
  </item>
  <item>
    <title>Third note</title>
    <pubDate>Fri, 24 Apr 2026 13:00:00 GMT</pubDate>
  </item>
  <item>
    <title>Fourth note</title>
    <pubDate>Fri, 24 Apr 2026 14:00:00 GMT</pubDate>
  </item>
</channel></rss>
"""


def test_linkless_rss_entries_stay_separate_through_the_merge() -> None:
    response = MagicMock()
    response.content = _LINKLESS_FEED.encode("utf-8")
    response.headers = {}
    response.raise_for_status.return_value = None
    client = AsyncMock()
    client.get.return_value = response
    source = RSSSourceConfig(name="Notes", url="https://example.com/notes.xml")
    since = datetime(2026, 4, 24, tzinfo=timezone.utc)

    fetched = asyncio.run(RSSScraper([source], client).fetch(since)).items
    merged = merge(fetched)

    assert len(fetched) == 4
    assert [entry.title for entry in merged] == [
        "First note",
        "Second note",
        "Third note",
        "Fourth note",
    ]
    assert len({entry.id for entry in merged}) == 4
