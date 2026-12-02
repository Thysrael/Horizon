"""Tests for global pre-analysis AI item budget and RSS source balancing."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from io import StringIO
from unittest.mock import AsyncMock, patch

from pydantic import ValidationError
import pytest
from rich.console import Console

from src.models import (
    AIConfig,
    Config,
    ContentItem,
    ProcessingConfig,
    SourcesConfig,
    SourceType,
)
from src.orchestrator import HorizonOrchestrator
from src.storage.manager import StorageManager


def _make_item(
    idx: int,
    *,
    source_type: SourceType,
    metadata: dict | None = None,
    author: str = "author",
) -> ContentItem:
    return ContentItem(
        id=f"{source_type.value}:test:{idx}",
        source_type=source_type,
        title=f"Title {idx}",
        url=f"https://example.com/{idx}",
        content="Body",
        author=author,
        published_at=datetime.now(timezone.utc),
        metadata=metadata or {},
    )


def _make_orchestrator(tmp_path, max_items_to_analyze: int | None) -> HorizonOrchestrator:
    config = Config(
        ai=AIConfig(provider="openai", model="test", api_key_env="TEST_API_KEY"),
        sources=SourcesConfig(),
        processing=ProcessingConfig(max_items_to_analyze=max_items_to_analyze),
    )
    return HorizonOrchestrator(
        config,
        StorageManager(str(tmp_path / "data")),
        console=Console(file=StringIO()),
    )


def test_analyze_items_respects_max_items_to_analyze_with_fair_source_balancing(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("TEST_API_KEY", "dummy-key")
    orchestrator = _make_orchestrator(tmp_path, max_items_to_analyze=6)
    items = (
        [
            _make_item(i, source_type=SourceType.RSS, metadata={"feed_name": "Flood"})
            for i in range(20)
        ]
        + [_make_item(20 + i, source_type=SourceType.HACKERNEWS, author=f"hn{i}") for i in range(3)]
        + [
            _make_item(30 + i, source_type=SourceType.GITHUB, metadata={"repo": "org/repo"})
            for i in range(3)
        ]
    )
    # Note: HN items without repo/channel/etc. fall back to item.author in _sub_source_label;
    # set a uniform author on HN items so all 3 share one sub-source bucket.
    for item in items:
        if item.source_type == SourceType.HACKERNEWS:
            item.metadata = {"source_name": "hackernews"}

    with patch("src.orchestrator.ContentAnalyzer") as analyzer_cls:
        analyzer = analyzer_cls.return_value
        analyzer.analyze_batch = AsyncMock(side_effect=lambda batch: batch)

        result = asyncio.run(orchestrator.analyze_items(items))

    analyzer.analyze_batch.assert_awaited_once()
    submitted = analyzer.analyze_batch.await_args.args[0]
    assert len(result) == 6
    assert len(submitted) == 6
    assert sum(1 for item in submitted if item.source_type == SourceType.RSS) == 2
    assert sum(1 for item in submitted if item.source_type == SourceType.HACKERNEWS) == 2
    assert sum(1 for item in submitted if item.source_type == SourceType.GITHUB) == 2


def test_analyze_items_none_limit_disables_cap(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("TEST_API_KEY", "dummy-key")
    orchestrator = _make_orchestrator(tmp_path, max_items_to_analyze=None)
    items = [
        _make_item(i, source_type=SourceType.RSS, metadata={"feed_name": "Feed"})
        for i in range(12)
    ]

    with patch("src.orchestrator.ContentAnalyzer") as analyzer_cls:
        analyzer = analyzer_cls.return_value
        analyzer.analyze_batch = AsyncMock(side_effect=lambda batch: batch)

        result = asyncio.run(orchestrator.analyze_items(items))

    assert len(result) == 12
    assert len(analyzer.analyze_batch.await_args.args[0]) == 12


@pytest.mark.parametrize("bad_limit", [0, -5, True])
def test_processing_config_rejects_invalid_max_items_to_analyze(bad_limit) -> None:
    with pytest.raises(ValidationError):
        ProcessingConfig(max_items_to_analyze=bad_limit)
