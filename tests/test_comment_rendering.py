from src.models import Comment, SourceType
from src.processing.content import render_comments, render_visible_content


def test_render_comments_preserves_hackernews_style() -> None:
    comments = [
        Comment(
            text="First HN comment",
            author="alice",
            source_type=SourceType.HACKERNEWS,
        ),
        Comment(
            text="Second HN comment",
            author="bob",
            source_type=SourceType.HACKERNEWS,
        ),
    ]

    assert render_comments(comments, SourceType.HACKERNEWS) == (
        "[alice]: First HN comment\n\n[bob]: Second HN comment"
    )


def test_render_comments_preserves_reddit_style_and_score() -> None:
    comments = [
        Comment(
            text="First Reddit comment",
            author="alice",
            score=10,
            source_type=SourceType.REDDIT,
        ),
        Comment(
            text="Second Reddit comment",
            author="bob",
            score=None,
            source_type=SourceType.REDDIT,
        ),
    ]

    assert render_comments(comments, SourceType.REDDIT) == (
        "[alice (10 pts)]: First Reddit comment\n\n[bob (0 pts)]: Second Reddit comment"
    )


def test_render_comments_preserves_twitter_style_counts_and_line_spacing() -> None:
    comments = [
        Comment(
            text="First reply",
            author="@alice",
            score=20,
            replies=1,
            source_type=SourceType.TWITTER,
        ),
        Comment(
            text="Second reply",
            author="bob",
            score=None,
            replies=None,
            source_type=SourceType.TWITTER,
        ),
    ]

    assert render_comments(comments, SourceType.TWITTER) == (
        "[@alice | ❤️ 20 | 💬 1] First reply\n"
        "[@bob | ❤️ 0 | 💬 0] Second reply"
    )


def test_render_comments_empty_list_returns_empty_text() -> None:
    assert render_comments([]) == ""


def test_render_comments_labels_comments_merged_from_another_source() -> None:
    comments = [
        Comment(
            text="native comment",
            author="reader",
            source_type=SourceType.HACKERNEWS,
        ),
        Comment(
            text="duplicate comment",
            author="alice",
            score=10,
            source_type=SourceType.REDDIT,
        ),
    ]

    assert render_comments(comments, SourceType.HACKERNEWS) == (
        "[reader]: native comment\n\n"
        "--- From reddit ---\n"
        "[alice (10 pts)]: duplicate comment"
    )


def test_render_comments_labels_comment_only_duplicate_and_source_transitions() -> None:
    reddit_comment = Comment(
        text="useful comment",
        author="alice",
        score=10,
        source_type=SourceType.REDDIT,
    )
    assert render_comments([reddit_comment], SourceType.RSS) == (
        "--- From reddit ---\n[alice (10 pts)]: useful comment"
    )

    comments = [
        Comment(text="hn", author="a", source_type=SourceType.HACKERNEWS),
        Comment(text="reddit", author="b", score=1, source_type=SourceType.REDDIT),
        Comment(text="hn again", author="c", source_type=SourceType.HACKERNEWS),
    ]
    assert render_comments(comments, SourceType.HACKERNEWS) == (
        "[a]: hn\n\n"
        "--- From reddit ---\n[b (1 pts)]: reddit\n\n"
        "--- From hackernews ---\n[c]: hn again"
    )


def test_render_comments_without_item_source_uses_first_source_as_native() -> None:
    comments = [
        Comment(text="hn", author="a", source_type=SourceType.HACKERNEWS),
        Comment(text="reddit", author="b", score=1, source_type=SourceType.REDDIT),
    ]

    assert render_comments(comments) == (
        "[a]: hn\n\n--- From reddit ---\n[b (1 pts)]: reddit"
    )


def test_render_visible_content_joins_body_and_comments_with_canonical_heading() -> None:
    comments = [
        Comment(text="First reply", author="alice", source_type=SourceType.HACKERNEWS),
        Comment(text="Second reply", author="bob", source_type=SourceType.HACKERNEWS),
    ]

    assert render_visible_content("Story body", comments, SourceType.HACKERNEWS) == (
        "Story body\n\n--- Top Comments ---\n\n"
        "[alice]: First reply\n\n[bob]: Second reply"
    )


def test_render_visible_content_handles_missing_body_or_comments() -> None:
    comment = Comment(
        text="Comment only",
        author="alice",
        score=10,
        source_type=SourceType.REDDIT,
    )

    assert render_visible_content(None, [comment], SourceType.REDDIT) == (
        "--- Top Comments ---\n\n[alice (10 pts)]: Comment only"
    )
    assert render_visible_content("  Body only  ", [], SourceType.REDDIT) == "Body only"
    assert "--- Top Comments ---" not in render_visible_content(
        "  Body only  ", [], SourceType.REDDIT
    )
    assert render_visible_content(None, [], None) == ""


def test_render_visible_content_keeps_merged_source_headers() -> None:
    comment = Comment(
        text="Duplicate discussion",
        author="alice",
        source_type=SourceType.HACKERNEWS,
    )

    assert render_visible_content("RSS body", [comment], SourceType.RSS) == (
        "RSS body\n\n--- Top Comments ---\n\n"
        "--- From hackernews ---\n[alice]: Duplicate discussion"
    )
