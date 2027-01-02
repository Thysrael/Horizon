import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from rich.console import Console
import pytest

import src.orchestrator as orchestrator_module
from src.ai.errors import AIProviderUnavailableError
from src.models import (
    ClassificationResult,
    Comment,
    Config,
    ContentAnalysis,
    ContentItem,
    ProcessingResult,
    ProfileSettingsConfig,
    SourceType,
)
from src.orchestrator import HorizonOrchestrator
from src.processing.content import render_comments
from src.processing.deduplication import merge_content


def make_item(
    item_id: str,
    score: float,
    *,
    content: str | None = None,
    comments: list[Comment] | None = None,
    source_type: SourceType = SourceType.RSS,
) -> ContentItem:
    return ContentItem(
        id=item_id,
        source_type=source_type,
        title=f"title {item_id}",
        url=f"https://example.com/{item_id}",
        content=content,
        comments=comments or [],
        published_at=datetime.now(timezone.utc),
        profile="tech-news",
        processing=ProcessingResult(
            classification=ClassificationResult(
                profile="tech-news", method="source_override"
            ),
            analysis=ContentAnalysis(score=score, reason="test", summary=item_id),
        ),
    )


class FakeClient:
    def __init__(self, response: dict) -> None:
        self.response = response

    async def complete(self, **kwargs):  # type: ignore[no-untyped-def]
        return json.dumps(self.response)


def make_orchestrator() -> HorizonOrchestrator:
    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {},
    })
    return HorizonOrchestrator(config, SimpleNamespace(), console=Console(record=True))


def run_dedup(monkeypatch, items, response):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(orchestrator_module, "create_ai_client", lambda config: FakeClient(response))
    return asyncio.run(make_orchestrator().merge_topic_duplicates(items, log=False))


def test_primary_is_highest_score_regardless_of_model_order(monkeypatch) -> None:
    items = [make_item("high", 9.0), make_item("low", 8.0)]
    result = run_dedup(monkeypatch, items, {"duplicates": [[1, 0]]})

    assert [item.id for item in result] == ["high"]


def test_brackets_in_merged_titles_are_printed_as_text(monkeypatch) -> None:
    items = [make_item("high", 9.0), make_item("low", 8.0)]
    items[0].title = "Next.js breaks [/app] routing"
    items[1].title = "[p] Next.js routing [/docs]"
    monkeypatch.setattr(
        orchestrator_module, "create_ai_client", lambda config: FakeClient({"duplicates": [[0, 1]]})
    )
    orchestrator = make_orchestrator()

    result = asyncio.run(orchestrator.merge_topic_duplicates(items))

    assert result == [items[0]]
    output = orchestrator.console.export_text()
    assert "keep [0] Next.js breaks [/app] routing" in output
    assert "drop [1] [p] Next.js routing [/docs]" in output


def test_brackets_in_a_dedup_error_are_printed_as_text(monkeypatch) -> None:
    client = SimpleNamespace(complete=AsyncMock(side_effect=ValueError("bad reply [/json]")))
    monkeypatch.setattr(orchestrator_module, "create_ai_client", lambda config: client)
    items = [make_item("a", 9.0), make_item("b", 8.0)]
    orchestrator = make_orchestrator()

    assert asyncio.run(orchestrator.merge_topic_duplicates(items)) == items
    assert "bad reply [/json]" in orchestrator.console.export_text()


def profile_batch(concurrency):
    orchestrator = make_orchestrator()
    orchestrator.config.ai.analysis_concurrency = concurrency
    orchestrator.config.processing.profile_settings = {"tech-blog": ProfileSettingsConfig(topic_dedup=False)}
    items = []
    for score in (9, 8, 7):
        for profile in ("tech-news", "finance-news", "science-news", "tech-blog"):
            item = make_item(f"{profile}-{score}", score)
            item.processing.classification.profile = profile
            items.append(item)
    return orchestrator, items


@pytest.mark.parametrize("concurrency, expected_peak", [(1, 1), (2, 2), (5, 3)])
def test_profile_dedup_concurrency_and_order(concurrency, expected_peak):
    orchestrator, items = profile_batch(concurrency)
    active = peak = 0

    async def complete(**kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0)
        if "title tech-news" in kwargs["user"]:
            await asyncio.sleep(0)  # Finish after finance-news when running concurrently.
        active -= 1
        return json.dumps({"duplicates": [[0, 1]]})

    orchestrator.ai_client = SimpleNamespace(complete=complete)
    result = asyncio.run(orchestrator.filter_items(items, log=False))
    removed = {"tech-news-8", "finance-news-8", "science-news-8"}
    assert result.items == [item for item in items if item.id not in removed]
    assert peak == expected_peak


def test_invalid_indices_are_ignored(monkeypatch) -> None:
    items = [make_item(str(i), 9.0 - i) for i in range(3)]
    response = {"duplicates": [[True, 2], [2, 99], ["1", 2], "x", [1]]}
    result = run_dedup(monkeypatch, items, response)

    assert [item.id for item in result] == ["0", "1", "2"]


def test_overlapping_groups_are_merged_into_one_topic(monkeypatch) -> None:
    items = [
        make_item(str(i), 9.0 - i, content=f"article {i}") for i in range(4)
    ]
    response = {"duplicates": [[0, 1], [0, 2]]}
    result = run_dedup(monkeypatch, items, response)

    assert [item.id for item in result] == ["0", "3"]
    assert "article 1" in result[0].content and "article 2" in result[0].content


def test_duplicate_source_text_goes_into_body_while_primary_comments_stay_typed(monkeypatch) -> None:
    primary_comment = Comment(
        text="comment one",
        author="reader",
        source_type=SourceType.HACKERNEWS,
    )
    primary = make_item(
        "hn",
        9.0,
        content="story text",
        comments=[primary_comment],
        source_type=SourceType.HACKERNEWS,
    )
    dup = make_item("rss", 8.0, content="full article text")
    result = run_dedup(monkeypatch, [primary, dup], {"duplicates": [[0, 1]]})

    assert result[0].content == "story text\n\n--- From rss ---\nfull article text"
    assert result[0].comments == [primary_comment]
    assert "comment one" not in result[0].content
    assert render_comments(result[0].comments, result[0].source_type) == "[reader]: comment one"


def test_duplicate_comments_stay_comments(monkeypatch) -> None:
    duplicate_comment = Comment(
        text="comment two",
        author="reader",
        source_type=SourceType.HACKERNEWS,
    )
    primary = make_item("rss", 9.0, content="article text")
    dup = make_item(
        "hn",
        8.0,
        content="story text",
        comments=[duplicate_comment],
        source_type=SourceType.HACKERNEWS,
    )
    result = run_dedup(monkeypatch, [primary, dup], {"duplicates": [[0, 1]]})

    assert result[0].content == "article text\n\n--- From hackernews ---\nstory text"
    assert result[0].comments == [duplicate_comment]
    assert result[0].comments[0] is not duplicate_comment
    assert render_comments(result[0].comments, result[0].source_type) == (
        "--- From hackernews ---\n[reader]: comment two"
    )
    assert "comment two" not in (result[0].content or "")


def test_comment_only_duplicate_keeps_source_label(monkeypatch) -> None:
    duplicate_comment = Comment(
        text="useful comment",
        author="reader",
        source_type=SourceType.HACKERNEWS,
    )
    primary = make_item("rss", 9.0, content="article")
    dup = make_item(
        "hn",
        8.0,
        content=None,
        comments=[duplicate_comment],
        source_type=SourceType.HACKERNEWS,
    )
    result = run_dedup(monkeypatch, [primary, dup], {"duplicates": [[0, 1]]})

    assert result[0].content == "article"
    assert result[0].comments == [duplicate_comment]
    assert render_comments(result[0].comments, result[0].source_type) == (
        "--- From hackernews ---\n[reader]: useful comment"
    )


def test_merging_keeps_structured_comments_from_both_sources(monkeypatch) -> None:
    hn_comment = Comment(
        text="HN opinion",
        author="reader",
        source_type=SourceType.HACKERNEWS,
    )
    reddit_comment = Comment(
        text="Reddit opinion",
        author="alice",
        score=10,
        source_type=SourceType.REDDIT,
    )
    primary = make_item(
        "hn",
        9.0,
        content="story text",
        comments=[hn_comment],
        source_type=SourceType.HACKERNEWS,
    )
    dup = make_item(
        "reddit",
        8.0,
        content="self text",
        comments=[reddit_comment],
        source_type=SourceType.REDDIT,
    )

    result = run_dedup(monkeypatch, [primary, dup], {"duplicates": [[1, 0]]})

    assert result[0].id == "hn"
    assert result[0].content == "story text\n\n--- From reddit ---\nself text"
    assert result[0].comments == [hn_comment, reddit_comment]
    assert render_comments(result[0].comments, result[0].source_type) == (
        "[reader]: HN opinion\n\n"
        "--- From reddit ---\n"
        "[alice (10 pts)]: Reddit opinion"
    )


def test_comment_dedupe_uses_source_author_and_text(monkeypatch) -> None:
    primary = make_item(
        "primary",
        9.0,
        content="story",
        source_type=SourceType.HACKERNEWS,
        comments=[
            Comment(
                text="same words",
                author="alice",
                score=5,
                source_type=SourceType.HACKERNEWS,
            )
        ],
    )
    same_source_dup = make_item(
        "same-source",
        8.0,
        source_type=SourceType.HACKERNEWS,
        comments=[
            Comment(
                text="same words",
                author="alice",
                score=9,
                source_type=SourceType.HACKERNEWS,
            )
        ],
    )
    other_source_dup = make_item(
        "other-source",
        7.0,
        source_type=SourceType.REDDIT,
        comments=[
            Comment(
                text="same words",
                author="alice",
                score=8,
                source_type=SourceType.REDDIT,
            )
        ],
    )

    result = run_dedup(
        monkeypatch,
        [primary, same_source_dup, other_source_dup],
        {"duplicates": [[0, 1, 2]]},
    )

    assert [item.id for item in result] == ["primary"]
    assert [(comment.source_type, comment.score) for comment in result[0].comments] == [
        (SourceType.HACKERNEWS, 5),
        (SourceType.REDDIT, 8),
    ]


def test_merging_the_same_duplicate_again_is_idempotent() -> None:
    duplicate_comment = Comment(
        text="comment two",
        author="reader",
        source_type=SourceType.HACKERNEWS,
    )
    primary = make_item("rss", 9.0, content="article text")
    dup = make_item(
        "hn",
        8.0,
        content="story text",
        comments=[duplicate_comment],
        source_type=SourceType.HACKERNEWS,
    )

    merge_content(primary, dup)
    after_first_merge = primary.model_dump()
    merge_content(primary, dup)

    assert primary.model_dump() == after_first_merge
    assert primary.content == "article text\n\n--- From hackernews ---\nstory text"
    assert primary.comments == [duplicate_comment]


@pytest.mark.parametrize("response", [RuntimeError("timeout"), "invalid response"])
def test_recoverable_dedup_failure_preserves_candidates(response) -> None:
    orchestrator = make_orchestrator()
    orchestrator.ai_client = AsyncMock()
    orchestrator.ai_client.complete.side_effect = [response]
    items = [make_item("one", 9), make_item("two", 8)]

    result = asyncio.run(orchestrator.select_digest_items(items, log=False))

    assert result.items == items
    assert result.topic_dedup_removed == 0


@pytest.mark.parametrize("concurrency", [1, 2])
def test_account_failure_stops_queued_profiles_and_cancels_inflight(concurrency):
    orchestrator, items = profile_batch(concurrency)
    started = []
    cancelled = []

    async def complete(**kwargs):
        started.append(asyncio.current_task())
        if len(started) == 1:
            await asyncio.sleep(0)  # Let the other profiles start or queue.
            raise AIProviderUnavailableError("Provider unavailable")
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            cancelled.append(asyncio.current_task())
            raise

    async def run():
        orchestrator.ai_client = SimpleNamespace(complete=complete)
        with pytest.raises(AIProviderUnavailableError):
            await asyncio.wait_for(orchestrator.filter_items(items, log=False), timeout=2)
        assert len(started) == concurrency
        assert cancelled == started[1:]

    asyncio.run(run())
