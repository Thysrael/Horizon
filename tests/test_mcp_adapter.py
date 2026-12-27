from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.mcp.horizon_adapter import (
    _load_mcp_secrets,
    apply_source_filter,
    dicts_to_items,
    get_enabled_sources,
    items_to_dicts,
    load_config,
    load_environment,
    resolve_config_path,
    resolve_horizon_path,
)
from src.models import (
    AIProvider,
    Comment,
    Config,
    ContentItem,
    RETIRED_SOURCE_TYPES,
    SOURCE_REGISTRY,
    SourceType,
)
from src.mcp.errors import HorizonMcpError
from src.mcp.service import HorizonPipelineService


def test_resolve_horizon_path_accepts_explicit_repo() -> None:
    repo_root = Path(__file__).resolve().parents[1]

    assert resolve_horizon_path(str(repo_root)) == repo_root.resolve()


def test_workspace_supplies_data_and_environment_without_loading_code(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/models.py").write_text("raise RuntimeError('workspace code must not load')")
    (tmp_path / ".env").write_text("HORIZON_TEST_BASE=https://example.com/v1\n")
    monkeypatch.delenv("HORIZON_TEST_BASE", raising=False)
    monkeypatch.setattr("src.mcp.horizon_adapter._load_mcp_secrets", lambda *args, **kwargs: None)
    (tmp_path / "config.json").write_text(json.dumps({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "UNUSED_KEY",
               "base_url": "${HORIZON_TEST_BASE}"},
        "sources": {},
    }))
    before = list(sys.path)
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    ctx, _, _ = service._build_context(str(tmp_path), "config.json", None)

    assert type(ctx.config) is Config
    assert ctx.config.ai.base_url == "https://example.com/v1"
    assert ctx.horizon_path == tmp_path
    assert sys.path == before


def test_explicit_missing_workspace_does_not_fall_back(tmp_path):
    with pytest.raises(HorizonMcpError) as error:
        resolve_horizon_path(str(tmp_path / "missing"))
    assert error.value.code == "HZ_INVALID_HORIZON_PATH"


def test_resolve_config_path_defaults_to_repo_data_config(tmp_path: Path) -> None:
    # Create a temporary config.json so resolve_config_path doesn't raise
    config_path = tmp_path / "data" / "config.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("{}", encoding="utf-8")

    assert resolve_config_path(tmp_path) == config_path.resolve()


def test_load_mcp_secrets_loads_generic_env_keys(tmp_path: Path, monkeypatch) -> None:
    secrets_path = tmp_path / "mcp.secrets.json"
    secrets_path.write_text(
        json.dumps(
            {
                "env": {
                    "ANTHROPIC_API_KEY": "sk-ant-test",
                    "CUSTOM_TOKEN": "token-123",
                    "lowercase": "ignored",
                }
            }
        ),
        encoding="utf-8",
    )

    repo_root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("HORIZON_MCP_SECRETS_PATH", str(secrets_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("CUSTOM_TOKEN", raising=False)

    _load_mcp_secrets(repo_root, override=False)

    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-test"
    assert os.environ["CUSTOM_TOKEN"] == "token-123"
    assert "lowercase" not in os.environ


def test_environment_follows_edited_files_without_changing_other_workspaces(tmp_path, monkeypatch) -> None:
    keys = ("HZ_TEST_KEY", "HZ_TEST_SECRET", "HZ_TEST_LAUNCH", "HZ_TEST_OTHER")
    for key in keys:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HZ_TEST_LAUNCH", "launch")
    monkeypatch.delenv("HORIZON_MCP_SECRETS_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    first, second = tmp_path / "first", tmp_path / "second"
    (first / "data").mkdir(parents=True)
    second.mkdir()

    def load(workspace):
        load_environment(workspace)
        return [os.getenv(key) for key in keys]

    (first / ".env").write_text("HZ_TEST_KEY=old\nHZ_TEST_LAUNCH=file\n")
    (first / "data/mcp.secrets.json").write_text('{"HZ_TEST_SECRET": "secret"}')
    assert load(first) == ["old", "secret", "launch", None]
    (first / ".env").write_text("HZ_TEST_KEY=new\n")
    assert load(first) == ["new", "secret", "launch", None]
    # A run for the first workspace can still be using its values.
    (second / ".env").write_text("HZ_TEST_KEY=second\nHZ_TEST_OTHER=other\n")
    assert load(second) == ["new", "secret", "launch", "other"]
    (first / ".env").unlink()
    assert load(first) == [None, "secret", "launch", "other"]


def test_load_config_expands_env_vars(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "ai": {
                    "provider": "openai",
                    "model": "test-model",
                    "api_key_env": "OPENAI_API_KEY",
                    "base_url": "${TEST_BASE_URL}/v1",
                },
                "sources": {},
                "collection": {},
                "digest": {},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TEST_BASE_URL", "https://api.example.com")
    config = load_config(config_path)

    assert config.ai.base_url == "https://api.example.com/v1"


def test_apply_source_filter_handles_twitter_and_openbb() -> None:
    config = Config.model_validate(
        {
            "ai": {
                "provider": AIProvider.OPENAI,
                "model": "test-model",
                "api_key_env": "OPENAI_API_KEY",
            },
            "sources": {
                "twitter": {
                    "enabled": True,
                    "users": ["openai"],
                    "keywords": ["LLM"],
                },
                "openbb": {
                    "enabled": True,
                    "watchlists": [{"name": "ai", "symbols": ["NVDA"]}],
                },
            },
            "collection": {},
            "digest": {},
        }
    )

    filtered, chosen, unknown = apply_source_filter(config, ["twitter"])

    assert chosen == ["twitter"]
    assert unknown == []
    assert filtered.sources.twitter.enabled is True
    assert filtered.sources.twitter.users == ["openai"]
    assert filtered.sources.twitter.keywords == ["LLM"]
    assert filtered.sources.openbb.enabled is False
    assert filtered.sources.openbb.watchlists == []

    filtered_openbb, chosen_openbb, unknown_openbb = apply_source_filter(
        config, ["openbb"]
    )
    assert chosen_openbb == ["openbb"]
    assert unknown_openbb == []
    assert filtered_openbb.sources.twitter.enabled is False
    assert filtered_openbb.sources.twitter.users == []
    assert filtered_openbb.sources.twitter.keywords == []


def test_mcp_source_registry_covers_model_source_types() -> None:
    assert set(SOURCE_REGISTRY) == {
        source.value for source in SourceType
    } - RETIRED_SOURCE_TYPES


def test_source_reporting_ignores_enabled_sources_without_targets() -> None:
    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "KEY"},
        "sources": {
            "reddit": {"users": [{"username": "alice", "enabled": False}]},
            "twitter": {"keywords": [" "]},
            "openbb": {"watchlists": [{"name": "empty"}]},
            "gdelt": {"enabled": True, "query": " "},
        },
    })

    assert get_enabled_sources(config) == ["hackernews"]
    assert apply_source_filter(config, None)[1] == ["hackernews"]


def test_mcp_filter_and_reporting_support_every_registered_source() -> None:
    config = Config.model_validate(
        {
            "ai": {"provider": "openai", "model": "test", "api_key_env": "KEY"},
            "collection": {},
            "digest": {},
            "sources": {
                "github": [{"type": "user_events", "username": "alice"}],
                "hackernews": {"enabled": True},
                "rss": [{"name": "Feed", "url": "https://example.com/feed"}],
                "reddit": {"enabled": True, "subreddits": [{"subreddit": "python"}]},
                "telegram": {"enabled": True, "channels": [{"channel": "updates"}]},
                "twitter": {"enabled": True, "users": ["openai"]},
                "bluesky": {"enabled": True, "users": [{"handle": "bsky.app"}]},
                "openbb": {"enabled": True, "watchlists": [{"name": "tech", "symbols": ["NVDA"]}]},
                "ossinsight": {"enabled": True},
                "gdelt": {"enabled": True},
                "google_news": {"enabled": True},
            },
        }
    )

    assert set(get_enabled_sources(config)) == set(SOURCE_REGISTRY)
    for source_name in SOURCE_REGISTRY:
        filtered, chosen, unknown = apply_source_filter(config, [source_name])
        assert chosen == [source_name]
        assert unknown == []
        assert get_enabled_sources(filtered) == [source_name]

    _, chosen, unknown = apply_source_filter(config, ["google_news", "invalid"])
    assert chosen == ["google_news"]
    assert unknown == ["invalid"]


def test_mcp_item_round_trip_keeps_typed_comments_and_body_separate() -> None:
    item = ContentItem(
        id="reddit:subreddit:p1",
        source_type=SourceType.REDDIT,
        title="A post",
        url="https://example.com/post",
        content="Post body only",
        comments=[
            Comment(
                text="A Reddit reply",
                author="alice",
                score=10,
                source_type=SourceType.REDDIT,
            ),
            Comment(
                text="A Twitter reply",
                author="bob",
                score=5,
                replies=2,
                source_type=SourceType.TWITTER,
            ),
        ],
        published_at=datetime(2026, 4, 26, 12, 0, tzinfo=timezone.utc),
    )

    payload = items_to_dicts([item])
    restored = dicts_to_items(payload)

    assert payload[0]["content"] == "Post body only"
    assert payload[0]["comments"] == [
        {
            "text": "A Reddit reply",
            "author": "alice",
            "score": 10,
            "replies": None,
            "source_type": "reddit",
        },
        {
            "text": "A Twitter reply",
            "author": "bob",
            "score": 5,
            "replies": 2,
            "source_type": "twitter",
        },
    ]
    assert restored == [item]


def test_mcp_legacy_payload_defaults_comments_and_does_not_migrate_inline_text() -> None:
    legacy_content = "Old body\n\n--- Top Comments ---\n\n[alice]: legacy inline reply"
    payload = [
        {
            "id": "rss:feed:legacy",
            "source_type": "rss",
            "title": "Legacy item",
            "url": "https://example.com/legacy",
            "content": legacy_content,
            "published_at": "2026-04-26T12:00:00Z",
        }
    ]

    restored = dicts_to_items(payload)

    assert len(restored) == 1
    assert restored[0].content == legacy_content
    assert restored[0].comments == []
