"""web_search link filtering, retry budget, and pipeline publish with no search results."""
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from rich.console import Console

from src.ai.enricher import ContentEnricher
from src.models import (
    ClassificationResult,
    Config,
    ContentAnalysis,
    ContentItem,
    ProcessingResult,
    SourceType,
)
from src.processing import ProfileRegistry, _web_search_worker as worker
from src.processing.tools import ToolRegistry
from src.services.publisher import DigestPublisher
from src.storage.manager import StorageManager

_RELATIVE = {"title": "redirect", "href": "/go/v1/AT5gJRYJ", "body": ""}


def _absolute(n: int) -> dict[str, str]:
    return {"title": f"page {n}", "href": f"https://example.com/{n}", "body": "text"}


@pytest.fixture
def ddgs(monkeypatch):
    backend = Mock()
    monkeypatch.setitem(sys.modules, "ddgs", backend)
    return backend.DDGS


@pytest.mark.parametrize(
    "answers,urls,calls",
    [
        ([[_RELATIVE, _absolute(1), _RELATIVE, _absolute(2), _absolute(3), _absolute(4)]],
         [f"https://example.com/{n}" for n in (1, 2, 3)], 1),
        ([[_RELATIVE] * 3, [_absolute(1)]], ["https://example.com/1"], 2),
        ([[_RELATIVE] * 3, []], [], 2),
        ([[]], [], 1),
        ([[{"href": "http://"}, {"href": "HTTPS://Example.com/a"}]], ["HTTPS://Example.com/a"], 1),
        ([[{"href": "javascript:alert(1)"}, {"href": "ftp://example.com/"}, {"href": None}, {}, _absolute(1)]],
         ["https://example.com/1"], 1),
        ([[{"href": " https://example.com/1\n"}]], ["https://example.com/1"], 1),
    ],
    ids=["relative_links_are_skipped", "all_relative_is_retried", "nothing_absolute", "no_results",
         "unlinkable_is_skipped", "other_schemes_and_missing_links_are_skipped", "padding_is_stripped"],
)
def test_web_search_returns_absolute_links_only(ddgs, answers, urls, calls) -> None:
    search = ddgs.return_value.text
    search.side_effect = answers
    assert [r["href"] for r in worker._search("q", 60)] == urls
    assert search.call_count == calls
    assert all(call.kwargs["max_results"] == 10 for call in search.call_args_list)


@pytest.mark.parametrize("seconds_per_answer,timeouts", [(40, [60, 20]), (70, [60])],
                         ids=["retry_gets_the_time_left", "no_retry_after_the_deadline"])
def test_web_search_attempts_share_the_search_timeout(ddgs, monkeypatch, seconds_per_answer, timeouts) -> None:
    monkeypatch.setattr(worker, "monotonic", Mock(side_effect=[0, seconds_per_answer, 2 * seconds_per_answer]))
    ddgs.return_value.text.return_value = [_RELATIVE]
    assert worker._search("q", 60) == []
    assert [call.kwargs["timeout"] for call in ddgs.call_args_list] == timeouts


PROFILES = ProfileRegistry.load(Path(__file__).resolve().parents[1] / "profiles", "tech-news")


def _make_item() -> ContentItem:
    return ContentItem(
        id="rss:test:item",
        source_type=SourceType.RSS,
        title="A technical release",
        url="https://example.com/item",
        content="A project released a new architecture.",
        published_at=datetime.now(timezone.utc),
        profile="tech-news",
        processing=ProcessingResult(
            classification=ClassificationResult(
                profile="tech-news", method="source_override"
            ),
            analysis=ContentAnalysis(
                score=8.5,
                reason="Important release",
                summary="A new architecture was released.",
                tags=["systems"],
            ),
        ),
    )


class _MockLLM:
    """Answers tool planning with one web_search request and returns required blocks."""

    async def complete(self, system, user, temperature=None, max_tokens=None):
        if "tool_requests" in system:
            return json.dumps({
                "tool_requests": [{
                    "block_id": "background",
                    "tool": "web_search",
                    "arguments": {"query": "project architecture"},
                    "purpose": "context",
                }]
            })
        return json.dumps({
            "title": "New architecture released",
            "blocks": [
                {"id": "summary", "title": "Summary", "content": "A new architecture was released.",
                 "source_refs": []},
                {"id": "background", "title": "Background", "content": "Prior context is limited.",
                 "source_refs": []},
            ],
        })


def test_tool_registry_web_search_returns_empty_on_worker_failure(monkeypatch) -> None:
    async def fake_run(query, timeout_sec):
        return []

    monkeypatch.setattr("src.processing.tools._run_search_subprocess", fake_run)
    registry = ToolRegistry()
    result = asyncio.run(
        registry.execute(
            request_id="tool-1",
            block_id="background",
            tool="web_search",
            arguments={"query": "anything"},
        )
    )
    assert result.results == []


def test_batch_enriches_and_publishes_when_all_searches_time_out(monkeypatch, tmp_path) -> None:
    """With zero search results, enrichment and publishing must complete normally."""
    monkeypatch.chdir(tmp_path)  # Keep the generated Pages post out of the real archive.
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "1")
    monkeypatch.setenv("HORIZON_WEB_SEARCH_KILL_GRACE", "0.1")
    code = "import time; time.sleep(60)"
    monkeypatch.setattr(
        "src.processing.tools._worker_command",
        lambda q, t: [sys.executable, "-c", code],
    )

    config = Config(
        ai={"provider": "openai", "model": "test-model", "api_key_env": "TEST_API_KEY",
            "languages": ["en"]},
        sources={},
        webhook={"enabled": False},
    )

    async def run():
        storage = StorageManager(data_dir=str(tmp_path / "data"))
        item = _make_item()
        enricher = ContentEnricher(
            _MockLLM(),
            PROFILES,
            ["en"],
            tools=ToolRegistry(storage.summaries_dir),
            concurrency=1,
        )
        batch = await enricher.enrich_batch([item])
        publisher = DigestPublisher(
            config, storage, PROFILES, Console(), {"document": "[doc]", "warning": "[warn]", "save": "[save]"}
        )
        published = await publisher.publish([item], total_fetched=1, date="2026-12-30")
        return batch, published, storage

    batch, published, storage = asyncio.run(run())
    assert batch.succeeded_count == 1
    assert not batch.failures
    assert len(published) == 1
    saved = storage.summaries_dir / "horizon-2026-12-30-en.md"
    assert saved.exists()
    assert "A new architecture was released" in saved.read_text(encoding="utf-8")
