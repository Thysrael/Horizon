from pathlib import Path
from datetime import datetime, timezone

from src.ai.prompting.enrichment import (
    artifact_prompt,
    block_prompt,
    item_context,
    tool_planning_prompt,
)
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentItem,
    Comment,
    ProcessingResult,
    SourceType,
)
from src.processing import ProfileRegistry
from src.processing.content import render_comments


PROFILES = ProfileRegistry.load(
    Path(__file__).resolve().parents[1] / "profiles", "tech-news"
)


def test_tool_planning_excludes_profile_writing_policy():
    profile = PROFILES.get("tech-news")
    blocks = profile.definition.enrichment.blocks

    planning = tool_planning_prompt(blocks)
    artifact = artifact_prompt(profile, "en", blocks)
    block = block_prompt(profile, "en", blocks[0], include_header=True)

    assert profile.enrichment_prompt not in planning
    assert profile.enrichment_prompt in artifact
    assert profile.enrichment_prompt in block
    assert all(configured.id in planning for configured in blocks)
    assert "Block `background` is required" in planning
    assert "history_search" in planning
    assert "at most 3 short results" in planning
    assert "Request at most one history search per item" in planning


def test_enrichment_prompts_name_russian_as_the_target_language():
    profile = PROFILES.get("tech-news")
    blocks = profile.definition.enrichment.blocks

    assert "Write the complete artifact in Russian (language tag `ru`)." in artifact_prompt(
        profile, "ru", blocks
    )
    assert "Write the complete artifact in Russian (language tag `ru`)." in block_prompt(
        profile, "ru", blocks[0], include_header=True
    )


def test_enrichment_context_uses_profile_content_budget():
    profile = PROFILES.get("tech-blog")
    item = ContentItem(
        id="rss:test:blog",
        source_type=SourceType.RSS,
        title="Long article",
        url="https://example.com/blog",
        published_at=datetime.now(timezone.utc),
        profile="tech-blog",
        content="OPENING" + "A" * 25000 + "MIDDLE" + "B" * 25000 + "ENDING",
        processing=ProcessingResult(
            classification=ClassificationResult(
                profile="tech-blog", method="source_override"
            ),
            analysis=ContentAnalysis(
                score=8,
                reason="Deep article",
                summary="A long argument",
            ),
        ),
    )

    context = item_context(item, profile, include_content=True)

    assert "[Opening excerpt]" in context
    assert "[Middle excerpt]" in context
    assert "[Closing excerpt]" in context
    assert "OPENING" in context
    assert "MIDDLE" in context
    assert "ENDING" in context


def test_enrichment_context_renders_typed_comments_in_a_separate_section():
    item = ContentItem(
        id="reddit:subreddit:p1",
        source_type=SourceType.REDDIT,
        title="A discussion",
        url="https://example.com/post",
        published_at=datetime.now(timezone.utc),
        profile="tech-news",
        content="Post body that mentions --- Top Comments --- as ordinary text.",
        comments=[
            Comment(
                text="A useful Reddit reply",
                author="alice",
                score=10,
                source_type=SourceType.REDDIT,
            )
        ],
    )

    context = item_context(item, PROFILES.get("tech-news"), include_content=True)

    source_section, comments_section = context.split("\n\n# Community comments\n\n", 1)
    assert "# Source content\n\n" + item.content in source_section
    assert "--- Top Comments ---" in source_section
    assert "A useful Reddit reply" not in source_section
    assert comments_section == "[alice (10 pts)]: A useful Reddit reply"


def test_enrichment_comment_limit_stays_2000_after_rendering():
    comment = Comment(
        text="".join(f"comment-{index:04d} " for index in range(300)),
        author="alice",
        source_type=SourceType.REDDIT,
    )
    item = ContentItem(
        id="reddit:subreddit:p2",
        source_type=SourceType.REDDIT,
        title="A long discussion",
        url="https://example.com/post-2",
        published_at=datetime.now(timezone.utc),
        profile="tech-news",
        content="Post body",
        comments=[comment],
    )
    rendered = render_comments(item.comments, item.source_type)

    context = item_context(item, PROFILES.get("tech-news"), include_content=True)

    comments_section = context.split("\n\n# Community comments\n\n", 1)[1]
    assert comments_section == rendered[:2000]
    assert len(comments_section) == 2000


def test_enrichment_context_omits_body_and_comments_when_content_is_excluded():
    item = ContentItem(
        id="reddit:subreddit:p3",
        source_type=SourceType.REDDIT,
        title="Not included",
        url="https://example.com/post-3",
        published_at=datetime.now(timezone.utc),
        content="Hidden body",
        comments=[
            Comment(
                text="Hidden comment",
                author="alice",
                source_type=SourceType.REDDIT,
            )
        ],
    )

    context = item_context(item, PROFILES.get("tech-news"), include_content=False)

    assert "# Source content\n\nNo source content available." in context
    assert "# Community comments\n\nNo community comments available." in context
    assert "Hidden body" not in context
    assert "Hidden comment" not in context
