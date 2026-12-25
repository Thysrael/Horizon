import asyncio
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.ai.classifier import ContentClassifier
from src.ai.prompting.classification import classification_user_prompt
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentArtifact,
    ContentItem,
    Comment,
    ProcessingResult,
    SourceType,
)
from src.processing import ProfileRegistry


BASE_PROFILES = ProfileRegistry.load(
    Path(__file__).resolve().parents[1] / "profiles", "tech-news"
)
TECH_PROFILE = BASE_PROFILES.get("tech-news")
OTHER_PROFILE = replace(
    TECH_PROFILE,
    definition=TECH_PROFILE.definition.model_copy(
        update={"id": "other", "name": "Other"}
    ),
)
PROFILES = ProfileRegistry(
    {"tech-news": TECH_PROFILE, "other": OTHER_PROFILE},
    "tech-news",
)


def make_processed_item(
    *, requested: str, classified: str, method: str = "source_override"
) -> ContentItem:
    return ContentItem(
        id="rss:test:item",
        source_type=SourceType.RSS,
        title="A release",
        url="https://example.com/item",
        published_at=datetime.now(timezone.utc),
        profile=requested,
        processing=ProcessingResult(
            classification=ClassificationResult(
                profile=classified,
                method=method,
                confidence=0.9 if method == "ai_match" else None,
                reason="Earlier classification" if method == "ai_match" else None,
            ),
            analysis=ContentAnalysis(
                score=8,
                reason="Relevant",
                summary="A release",
            ),
            artifacts={
                "en": ContentArtifact(language="en", title="A release")
            },
        ),
    )


def test_explicit_profile_refresh_clears_incoherent_processing_state():
    item = make_processed_item(requested="tech-news", classified="other")

    profile = asyncio.run(
        ContentClassifier(SimpleNamespace(), PROFILES).resolve(item)
    )

    assert profile.id == "tech-news"
    assert item.processing is not None
    assert item.processing.classification == ClassificationResult(
        profile="tech-news", method="source_override"
    )
    assert item.processing.analysis is None
    assert item.processing.artifacts == {}


def test_explicit_profile_refresh_preserves_coherent_processing_state():
    item = make_processed_item(requested="tech-news", classified="tech-news")
    prior_analysis = item.processing.analysis
    prior_artifacts = item.processing.artifacts

    asyncio.run(ContentClassifier(SimpleNamespace(), PROFILES).resolve(item))

    assert item.processing.classification == ClassificationResult(
        profile="tech-news", method="source_override"
    )
    assert item.processing.analysis is prior_analysis
    assert item.processing.artifacts is prior_artifacts


def test_resolved_ai_profile_is_not_rewritten_as_source_override():
    item = make_processed_item(
        requested="tech-news",
        classified="tech-news",
        method="ai_match",
    )
    prior_classification = item.processing.classification

    profile = asyncio.run(
        ContentClassifier(SimpleNamespace(), PROFILES).resolve(item)
    )

    assert profile.id == "tech-news"
    assert item.processing.classification is prior_classification
    assert item.processing.classification.method == "ai_match"
    assert item.processing.classification.confidence == 0.9


def test_candidate_profiles_restrict_ai_catalog():
    requests = []

    async def complete(**kwargs):
        requests.append(kwargs)
        return '{"profile":"finance-news","confidence":0.95,"reason":"Finance first"}'

    item = ContentItem(
        id="telegram:test:1",
        source_type=SourceType.TELEGRAM,
        title="Central bank cuts rates",
        url="https://example.com/finance",
        content="The central bank reduced its benchmark rate.",
        published_at=datetime.now(timezone.utc),
        profile=[" tech-news ", "finance-news"],
    )

    profile = asyncio.run(
        ContentClassifier(SimpleNamespace(complete=complete), BASE_PROFILES).resolve(item)
    )

    assert profile.id == "finance-news"
    assert item.processing is not None
    assert item.processing.classification.method == "ai_match"
    assert "## tech-news:" in requests[0]["user"]
    assert "## finance-news:" in requests[0]["user"]
    assert "## tech-blog:" not in requests[0]["user"]


@pytest.mark.parametrize("candidates", [[], ["other", " other "], ["auto"]])
def test_invalid_candidate_list_does_not_fall_back_to_unrestricted_routing(candidates):
    item = make_processed_item(requested="tech-news", classified="tech-news")
    item.profile = candidates

    with pytest.raises(ValueError, match="profile candidate"):
        asyncio.run(ContentClassifier(SimpleNamespace(), PROFILES).resolve(item))


def test_candidate_classification_failure_falls_back_within_candidates():
    async def complete(**kwargs):
        return '{"profile":"tech-news","confidence":0.9,"reason":"Wrong catalog"}'

    item = ContentItem(
        id="telegram:test:2",
        source_type=SourceType.TELEGRAM,
        title="Quarterly earnings",
        url="https://example.com/earnings",
        published_at=datetime.now(timezone.utc),
        profile=["finance-news", "tech-blog"],
    )

    profile = asyncio.run(
        ContentClassifier(SimpleNamespace(complete=complete), BASE_PROFILES).resolve(item)
    )

    assert profile.id == "finance-news"
    assert item.processing is not None
    assert item.processing.classification.profile == "finance-news"
    assert item.processing.classification.confidence == 0


def _excerpt_from_prompt(prompt: str) -> str:
    return prompt.split("Excerpt: ", 1)[1].split("\n\nReturn:\n", 1)[0]


def test_classification_excerpt_joins_canonical_hackernews_body_and_comments():
    item = ContentItem(
        id="hackernews:story:1",
        source_type=SourceType.HACKERNEWS,
        title="A discussion",
        url="https://news.ycombinator.com/item?id=1",
        content="Story body",
        comments=[
            Comment(
                text="First reply",
                author="alice",
                source_type=SourceType.HACKERNEWS,
            ),
            Comment(
                text="Second reply",
                author="bob",
                source_type=SourceType.HACKERNEWS,
            ),
        ],
        published_at=datetime.now(timezone.utc),
    )

    excerpt = _excerpt_from_prompt(classification_user_prompt(item, PROFILES))

    assert excerpt == (
        "Story body\n\n--- Top Comments ---\n\n"
        "[alice]: First reply\n\n[bob]: Second reply"
    )
    assert excerpt.count("--- Top Comments ---") == 1


def test_classification_excerpt_joins_canonical_twitter_body_and_comments():
    item = ContentItem(
        id="twitter:tweet:1",
        source_type=SourceType.TWITTER,
        title="A tweet",
        url="https://twitter.com/example/status/1",
        content="Tweet body",
        comments=[
            Comment(
                text="First reply",
                author="alice",
                score=20,
                replies=1,
                source_type=SourceType.TWITTER,
            ),
            Comment(
                text="Second reply",
                author="bob",
                score=5,
                replies=0,
                source_type=SourceType.TWITTER,
            ),
        ],
        published_at=datetime.now(timezone.utc),
    )

    excerpt = _excerpt_from_prompt(classification_user_prompt(item, PROFILES))

    assert excerpt == (
        "Tweet body\n\n--- Top Comments ---\n\n"
        "[@alice | ❤️ 20 | 💬 1] First reply\n"
        "[@bob | ❤️ 5 | 💬 0] Second reply"
    )
    assert excerpt.count("--- Top Comments ---") == 1


def test_classification_excerpt_is_still_stripped_and_truncated_at_2000():
    body = "A" * 1900
    comment_text = "B" * 100
    item = ContentItem(
        id="hackernews:story:2",
        source_type=SourceType.HACKERNEWS,
        title="A long discussion",
        url="https://news.ycombinator.com/item?id=2",
        content=f"  {body}  ",
        comments=[
            Comment(
                text=comment_text,
                author="reader",
                source_type=SourceType.HACKERNEWS,
            )
        ],
        published_at=datetime.now(timezone.utc),
    )
    visible = f"{body}\n\n--- Top Comments ---\n\n[reader]: {comment_text}"

    excerpt = _excerpt_from_prompt(classification_user_prompt(item, PROFILES))

    assert excerpt == visible[:2000]
    assert len(excerpt) == 2000
    assert excerpt.startswith(body)
    assert "--- Top Comments ---" in excerpt
    assert "Community Comments:" not in excerpt


def test_classification_excerpt_without_comments_is_the_stripped_body():
    item = ContentItem(
        id="rss:feed:plain",
        source_type=SourceType.RSS,
        title="Plain article",
        url="https://example.com/plain",
        content="  Plain body only.  ",
        published_at=datetime.now(timezone.utc),
    )

    excerpt = _excerpt_from_prompt(classification_user_prompt(item, PROFILES))

    assert excerpt == "Plain body only."


def test_classification_excerpt_treats_legacy_marker_as_ordinary_body_text():
    body = "Body before\n\n--- Top Comments ---\n\nBody after"
    item = ContentItem(
        id="rss:feed:marker",
        source_type=SourceType.RSS,
        title="Body contains a marker",
        url="https://example.com/marker",
        content=body,
        comments=[
            Comment(
                text="A real typed comment",
                author="alice",
                source_type=SourceType.RSS,
            )
        ],
        published_at=datetime.now(timezone.utc),
    )

    excerpt = _excerpt_from_prompt(classification_user_prompt(item, PROFILES))

    assert excerpt == (
        f"{body}\n\n--- Top Comments ---\n\n[alice]: A real typed comment"
    )
    assert excerpt.count("--- Top Comments ---") == 2
