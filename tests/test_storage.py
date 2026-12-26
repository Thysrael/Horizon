import json
from types import SimpleNamespace
from typing import cast

import pytest
from pathlib import Path
from src.common import files as file_utils
from src.storage.manager import StorageManager, ConfigError, _expand_env_vars, safe_output_path
from src.models import AIConfig, Config, RSSSourceConfig
from pydantic import ValidationError

def test_load_config_missing_file(tmp_path):
    storage = StorageManager(data_dir=str(tmp_path))
    with pytest.raises(FileNotFoundError):
        storage.load_config()

def test_load_config_invalid_json(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text("invalid json", encoding="utf-8")
    
    storage = StorageManager(data_dir=str(tmp_path))
    with pytest.raises(ConfigError) as excinfo:
        storage.load_config()
    assert "Invalid JSON in configuration file" in str(excinfo.value)
    assert str(config_path) in str(excinfo.value)

def test_load_config_validation_failure(tmp_path):
    config_path = tmp_path / "config.json"
    # Missing required 'ai' and 'sources' fields
    config_path.write_text(json.dumps({}), encoding="utf-8")
    
    storage = StorageManager(data_dir=str(tmp_path))
    with pytest.raises(ConfigError) as excinfo:
        storage.load_config()
    assert "Configuration validation failed" in str(excinfo.value)
    assert str(config_path) in str(excinfo.value)

def test_load_config_success(tmp_path):
    config_path = tmp_path / "config.json"
    config_data = {
        "ai": {
            "provider": "anthropic",
            "model": "claude-3-sonnet",
            "api_key_env": "ANTHROPIC_API_KEY"
        },
        "sources": {
            "hackernews": {"enabled": True}
        },
        "collection": {
            "time_window_hours": 24
        }
    }
    config_path.write_text(json.dumps(config_data), encoding="utf-8")
    
    storage = StorageManager(data_dir=str(tmp_path))
    config = storage.load_config()
    assert config.collection.time_window_hours == 24
    assert config.ai.provider == "anthropic"


@pytest.mark.parametrize(
    ("legacy_key", "legacy_value"),
    [
        ("version", "2.0"),
        ("filtering", {"time_window_hours": 24}),
    ],
)
def test_config_rejects_removed_top_level_fields(legacy_key, legacy_value):
    data = {
        "ai": {
            "provider": "openai",
            "model": "test",
            "api_key_env": "OPENAI_API_KEY",
        },
        "sources": {},
        legacy_key: legacy_value,
    }

    with pytest.raises(ValidationError):
        Config.model_validate(data)


def test_custom_config_path_overrides_data_directory(tmp_path):
    config_path = tmp_path / "config" / "custom.json"
    storage = StorageManager(
        data_dir=str(tmp_path / "data"),
        config_path=str(config_path),
    )

    assert storage.config_path == config_path


def test_save_config_creates_custom_config_parent(tmp_path):
    config_path = tmp_path / "config" / "nested" / "custom.json"
    storage = StorageManager(
        data_dir=str(tmp_path / "data"),
        config_path=str(config_path),
    )
    config = cast(Config, SimpleNamespace(model_dump=lambda mode: {"example": "value"}))

    assert storage.save_config(config) == config_path
    assert json.loads(config_path.read_text(encoding="utf-8")) == {"example": "value"}


class TestExpandEnvVars:
    """Recursive ${VAR} expansion on config dicts/lists/strings."""

    def test_expands_simple_reference(self, monkeypatch):
        monkeypatch.setenv("FOO", "bar")
        assert _expand_env_vars("prefix-${FOO}-suffix") == "prefix-bar-suffix"

    def test_expands_multiple_references_in_one_string(self, monkeypatch):
        monkeypatch.setenv("A", "1")
        monkeypatch.setenv("B", "2")
        assert _expand_env_vars("${A}/${B}") == "1/2"

    def test_leaves_unset_var_as_placeholder(self, monkeypatch):
        monkeypatch.delenv("MISSING", raising=False)
        assert _expand_env_vars("${MISSING}") == "${MISSING}"

    def test_ignores_non_matching_patterns(self):
        assert _expand_env_vars("no braces here") == "no braces here"
        assert _expand_env_vars("$FOO without braces") == "$FOO without braces"
        assert _expand_env_vars("${123INVALID}") == "${123INVALID}"

    def test_recurses_into_dict(self, monkeypatch):
        monkeypatch.setenv("HOST", "api.example.com")
        result = _expand_env_vars({"url": "https://${HOST}/v1", "port": 443})
        assert result == {"url": "https://api.example.com/v1", "port": 443}

    def test_recurses_into_list(self, monkeypatch):
        monkeypatch.setenv("X", "hi")
        assert _expand_env_vars(["${X}", "plain", 7]) == ["hi", "plain", 7]

    def test_preserves_non_string_leaves(self):
        assert _expand_env_vars(42) == 42
        assert _expand_env_vars(3.14) == 3.14
        assert _expand_env_vars(True) is True
        assert _expand_env_vars(None) is None

    def test_deeply_nested(self, monkeypatch):
        monkeypatch.setenv("TOKEN", "secret")
        value = {
            "a": [
                {"b": "Bearer ${TOKEN}"},
                {"b": ["${TOKEN}", 1]},
            ],
        }
        out = _expand_env_vars(value)
        assert out["a"][0]["b"] == "Bearer secret"
        assert out["a"][1]["b"] == ["secret", 1]


def test_load_config_expands_env_vars_in_ai_base_url(tmp_path, monkeypatch):
    """Integration: proves base_url is env-expandable end-to-end.

    This is exactly the use case that keeps private/tenant endpoint
    URLs out of version control.
    """
    monkeypatch.setenv("HORIZON_AI_BASE_URL", "https://private-proxy.example/v1")
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({
        "ai": {
            "provider": "openai",
            "model": "gpt-4o",
            "api_key_env": "OPENAI_API_KEY",
            "base_url": "${HORIZON_AI_BASE_URL}",
        },
        "sources": {"hackernews": {"enabled": True}},
        "collection": {"time_window_hours": 24},
    }), encoding="utf-8")

    storage = StorageManager(data_dir=str(tmp_path))
    config = storage.load_config()
    assert config.ai.base_url == "https://private-proxy.example/v1"


@pytest.mark.parametrize("language", ["en", "zh-CN", "pt_BR", "sr-Latn-RS"])
def test_ai_config_accepts_normal_language_codes(language):
    config = AIConfig(provider="openai", model="gpt-4o", api_key_env="OPENAI_API_KEY", languages=[language])
    assert config.languages == [language]


@pytest.mark.parametrize("language", ["../outside", "en/../../outside", "en\\outside", ".", ""])
def test_ai_config_rejects_unsafe_language_codes(language):
    with pytest.raises(ValidationError):
        AIConfig(provider="openai", model="gpt-4o", api_key_env="OPENAI_API_KEY", languages=[language])


def test_save_config_keeps_env_var_references(tmp_path, monkeypatch):
    """The setup wizard loads the config, merges sources into it and saves it."""
    monkeypatch.setenv("AI_HOST", "https://ai.example.com")
    monkeypatch.setenv("LWN_KEY", "s3cret")
    monkeypatch.setenv("FEED_URL", "https://feeds.example.com/t0ken")
    lwn = {"name": "LWN", "url": "https://lwn.net/full_text?key=${LWN_KEY}"}
    private = {"name": "Private", "url": "${FEED_URL}"}
    raw = {
        "ai": {
            "provider": "openai",
            "model": "gpt-5",
            "api_key_env": "OPENAI_API_KEY",
            "base_url": "${AI_HOST}",
        },
        "sources": {"rss": [lwn, private]},
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    storage = StorageManager(data_dir=str(tmp_path))

    config = storage.load_config()
    config.sources.rss.insert(0, RSSSourceConfig(name="New", url="https://new.example.com/feed"))
    storage.save_config(config)

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["ai"]["base_url"] == "${AI_HOST}"
    assert [s["url"] for s in saved["sources"]["rss"][1:]] == [lwn["url"], private["url"]]
    assert storage.load_config() == config

    # A value that was changed is saved as it is now.
    config.ai.base_url = "https://other.example.com"
    storage.save_config(config)
    assert storage.load_config().ai.base_url == "https://other.example.com"


def test_save_config_keeps_env_var_reference_of_a_renamed_source(tmp_path, monkeypatch):
    monkeypatch.setenv("LWN_KEY", "s3cret")
    url = "https://lwn.net/full_text?key=${LWN_KEY}"
    raw = {
        "ai": {"provider": "openai", "model": "gpt-5", "api_key_env": "OPENAI_API_KEY"},
        "sources": {"rss": [{"name": "Other", "url": "https://other.example.com"}, {"name": "LWN", "url": url}]},
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    storage = StorageManager(data_dir=str(tmp_path))

    config = storage.load_config()
    config.sources.rss[1].name = "LWN.net"
    storage.save_config(config)

    rss = json.loads(path.read_text(encoding="utf-8"))["sources"]["rss"]
    assert [(s["name"], s["url"]) for s in rss] == [
        ("Other", "https://other.example.com/"),
        ("LWN.net", url),
    ]


def test_save_config_keeps_each_reference_when_two_sources_share_a_value(tmp_path, monkeypatch):
    monkeypatch.setenv("URL_A", "https://feeds.example.com/shared")
    monkeypatch.setenv("URL_B", "https://feeds.example.com/shared")
    raw = {
        "ai": {"provider": "openai", "model": "gpt-5", "api_key_env": "OPENAI_API_KEY"},
        "sources": {
            "rss": [
                {"name": "First", "url": "${URL_A}"},
                {"name": "Second", "url": "${URL_B}"},
            ]
        },
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    storage = StorageManager(data_dir=str(tmp_path))

    config = storage.load_config()
    config.sources.rss[1].name = "Second Renamed"
    storage.save_config(config)

    rss = json.loads(path.read_text(encoding="utf-8"))["sources"]["rss"]
    assert [(s["name"], s["url"]) for s in rss] == [
        ("First", "${URL_A}"),
        ("Second Renamed", "${URL_B}"),
    ]


@pytest.mark.parametrize("content", ["{ not json", '{"ai": {}}', b"\xff\xfe"])
def test_save_config_does_not_replace_a_config_it_cannot_read(tmp_path, content):
    path = tmp_path / "config.json"
    content = content if isinstance(content, bytes) else content.encode()
    path.write_bytes(content)
    backup = tmp_path / "config.json.bak"
    backup.write_text("last good config", encoding="utf-8")
    storage = StorageManager(data_dir=str(tmp_path))
    config = Config.model_validate(
        {"ai": {"provider": "openai", "model": "gpt-5", "api_key_env": "OPENAI_API_KEY"}, "sources": {}}
    )

    with pytest.raises(ValueError):
        storage.save_config(config)

    assert path.read_bytes() == content
    assert backup.read_text(encoding="utf-8") == "last good config"


def test_save_daily_summary_defensively_rejects_path_escape(tmp_path):
    storage = StorageManager(data_dir=str(tmp_path / "data"))
    with pytest.raises(ValueError, match="escapes intended root"):
        storage.save_daily_summary("2026-07-13", "secret", language="../../../../outside")
    assert not (tmp_path / "outside.md").exists()


def test_safe_output_path_rejects_escape_from_other_output_roots(tmp_path):
    with pytest.raises(ValueError, match="escapes intended root"):
        safe_output_path(tmp_path / "docs" / "_posts", "../../../outside.md")


def test_save_daily_summary_replace_failure_preserves_destination(tmp_path, monkeypatch):
    storage = StorageManager(data_dir=str(tmp_path))
    destination = storage.save_daily_summary("2026-07-13", "existing")

    def fail_replace(source, target):
        raise OSError("replace failed")

    monkeypatch.setattr(file_utils.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        storage.save_daily_summary("2026-07-13", "replacement")

    assert destination.read_text(encoding="utf-8") == "existing"
    assert list(destination.parent.glob(f".{destination.name}.*.tmp")) == []


def test_save_subscribers_replace_failure_preserves_destination(tmp_path, monkeypatch):
    storage = StorageManager(data_dir=str(tmp_path))

    def fail_replace(source, target):
        raise OSError("replace failed")

    monkeypatch.setattr(file_utils.os, "replace", fail_replace)

    subscribers_path = tmp_path / "subscribers.json"
    subscribers_path.write_text('["old"]', encoding="utf-8")
    with pytest.raises(OSError, match="replace failed"):
        storage._save_subscribers(["new"])

    assert subscribers_path.read_text(encoding="utf-8") == '["old"]'
    assert list(tmp_path.glob(f".{subscribers_path.name}.*.tmp")) == []
