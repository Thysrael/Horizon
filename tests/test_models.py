from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.models import Comment, ContentItem, SourceType


def make_item(**overrides) -> ContentItem:
    fields = {
        "id": "reddit:subreddit:p1",
        "source_type": SourceType.REDDIT,
        "title": "A post",
        "url": "https://example.com/post",
        "content": "Post body",
        "published_at": datetime(2026, 4, 26, 12, 0, tzinfo=timezone.utc),
    }
    fields.update(overrides)
    return ContentItem(**fields)


def test_content_item_defaults_to_no_body_and_no_comments() -> None:
    item = make_item(content=None)

    assert item.content is None
    assert item.comments == []

    item_without_content = ContentItem(
        id="rss:feed:1",
        source_type=SourceType.RSS,
        title="A link",
        url="https://example.com/link",
        published_at=datetime(2026, 4, 26, 12, 0, tzinfo=timezone.utc),
    )
    assert item_without_content.content is None
    assert item_without_content.comments == []


def test_comment_defaults_for_optional_fields() -> None:
    comment = Comment(text="Useful reply")

    assert comment.text == "Useful reply"
    assert comment.author is None
    assert comment.score is None
    assert comment.replies is None
    assert comment.source_type is None


def test_content_item_round_trips_body_and_typed_comments_through_json() -> None:
    item = make_item(
        comments=[
            Comment(
                text="Reddit reply",
                author="alice",
                score=10,
                source_type=SourceType.REDDIT,
            ),
            Comment(
                text="Tweet reply",
                author="bob",
                score=5,
                replies=2,
                source_type=SourceType.TWITTER,
            ),
        ]
    )

    payload = item.model_dump(mode="json")
    restored = ContentItem.model_validate_json(item.model_dump_json())

    assert payload["content"] == "Post body"
    assert payload["comments"][0] == {
        "text": "Reddit reply",
        "author": "alice",
        "score": 10,
        "replies": None,
        "source_type": "reddit",
    }
    assert restored == item
    assert isinstance(restored.comments[0], Comment)
    assert restored.comments[1].source_type is SourceType.TWITTER


def test_content_item_without_comments_round_trips_and_legacy_payload_uses_empty_default() -> None:
    item = make_item(comments=[])

    restored = ContentItem.model_validate_json(item.model_dump_json())
    assert restored == item
    assert restored.comments == []

    legacy_payload = item.model_dump(mode="json")
    del legacy_payload["comments"]
    legacy_restored = ContentItem.model_validate(legacy_payload)
    assert legacy_restored.comments == []


def test_extra_fields_are_still_forbidden_on_comment_and_content_item() -> None:
    with pytest.raises(ValidationError):
        Comment(text="reply", comment_id="platform-id")

    with pytest.raises(ValidationError):
        make_item(unknown_field=True)
