from __future__ import annotations

import json
from pathlib import Path

import pytest
from dotenv import load_dotenv
from rich.console import Console

from src.ai.client import create_ai_client
from src.models import AIConfig, AIProvider, Config
from src.setup import wizard


class _StopWizard(Exception):
    """Raised by a stubbed load_presets() to short-circuit main() for tests."""


def _prepare_main(monkeypatch, load_presets_calls):
    """Wire main() up to run until the preset-loading step, then stop."""

    def fake_load_presets(**kwargs):
        load_presets_calls.append(kwargs)
        raise _StopWizard()

    monkeypatch.setattr(wizard, "load_dotenv", lambda: None)
    monkeypatch.setattr(wizard, "configure_logging", lambda console, level=None: None)
    monkeypatch.setattr(wizard.console, "print", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        wizard,
        "configure_ai",
        lambda: AIConfig(provider=AIProvider.OLLAMA, model="llama3.1", api_key_env=""),
    )
    monkeypatch.setattr(wizard, "get_interests", lambda: "test interests")
    monkeypatch.setattr(wizard, "load_presets", fake_load_presets)


def test_configure_ai_allows_ollama_without_api_key(monkeypatch):
    answers = iter(
        [
            "ollama",
            "llama3.2",
            "http://nas.local:11434",
            "",
            "zh,en",
        ]
    )

    prompt_consoles = []

    def answer_prompt(*args, **kwargs):
        prompt_consoles.append(kwargs.get("console"))
        return next(answers)

    monkeypatch.setattr(wizard.Prompt, "ask", answer_prompt)
    monkeypatch.setattr(wizard.console, "print", lambda *args, **kwargs: None)

    config = wizard.configure_ai()

    assert config == AIConfig(
        provider=AIProvider.OLLAMA,
        model="llama3.2",
        base_url="http://nas.local:11434",
        api_key_env="",
        temperature=0.3,
        max_tokens=8192,
        languages=["zh", "en"],
    )
    assert prompt_consoles == [wizard.console] * 5


@pytest.mark.parametrize("endpoint, warned", [("https://example.openai.azure.com", False), ("", True)])
def test_configure_ai_saves_a_usable_azure_config(monkeypatch, endpoint, warned):
    answers = {"AI provider": "azure", "Model name": "my-deployment", "Azure API version": "2025-01-01-preview"}
    printed = []
    monkeypatch.setattr(wizard, "load_dotenv", lambda: None)
    monkeypatch.setattr(wizard.Prompt, "ask", lambda text, default=None, **kwargs: answers.get(text, default))
    monkeypatch.setattr(wizard.console, "print", lambda *args, **kwargs: printed.append(str(args)))
    monkeypatch.setenv("AZURE_OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", endpoint)

    config = wizard.configure_ai()

    assert config.azure_endpoint_env == "AZURE_OPENAI_ENDPOINT"
    assert config.api_version == "2025-01-01-preview"
    assert any("AZURE_OPENAI_ENDPOINT is not set" in text for text in printed) is warned
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://example.openai.azure.com")
    assert create_ai_client(config).model == "my-deployment"


def test_ai_recommendations_available_for_ollama_without_api_key():
    config = AIConfig(
        provider=AIProvider.OLLAMA,
        model="llama3.1",
        api_key_env="",
    )

    assert wizard._ai_recommendations_available(config) is True


def test_ai_recommendations_require_api_key_for_cloud_provider(monkeypatch):
    config = AIConfig(
        provider=AIProvider.OPENAI,
        model="gpt-4",
        api_key_env="OPENAI_API_KEY",
    )
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert wizard._ai_recommendations_available(config) is False

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    assert wizard._ai_recommendations_available(config) is True


def test_brackets_in_recommended_sources_are_printed_as_text(monkeypatch):
    console = Console(record=True, width=120)
    monkeypatch.setattr(wizard, "console", console)
    monkeypatch.setattr(wizard.Prompt, "ask", lambda *args, **kwargs: "")
    source = {"type": "[/t]", "description": "Docs for the [/app] router [p]", "origin": "[/o]", "config": {}}

    assert wizard.select_sources([], [source]) == [source]
    output = console.export_text()
    for text in ("[/t]", "Docs for the [/app] router [p]", "[/o]"):
        assert text in output


def test_build_config_hackernews_follows_selection_and_count():
    ai = AIConfig(provider=AIProvider.OLLAMA, model="llama3.1", api_key_env="")

    rss_config = wizard.build_config(
        ai,
        [{"type": "rss", "config": {"name": "News", "url": "https://example.com/feed"}}],
    )
    default_config = wizard.build_config(ai, [])

    assert rss_config.sources.hackernews.enabled is False
    assert wizard._count_sources(rss_config) == 1
    assert default_config.sources.hackernews.enabled is False
    assert wizard._count_sources(default_config) == 0


def test_wizard_profile_defaults_match_example():
    path = Path(__file__).resolve().parents[1] / "data/config.example.json"
    example = Config.model_validate_json(path.read_text(encoding="utf-8"))
    default_config = wizard.build_config(example.ai, [])
    settings = default_config.processing.profile_settings
    assert settings == example.processing.profile_settings
    assert default_config.digest.profile_order == example.digest.profile_order
    for name in ("tech-news", "finance-news", "ai-creator", "flightsim-news"):
        assert settings[name].threshold == 7.0
    assert settings["tech-blog"].threshold == 4.0
    assert settings["tech-blog"].topic_dedup is False


def test_merge_keeps_distinct_trending_charts():
    ai = AIConfig(provider=AIProvider.OLLAMA, model="test", api_key_env="")
    existing = wizard.build_config(ai, [{"type": "github_trending", "config": {}}])
    filters = [
        {"since": "daily"},
        {"since": "weekly"},
        {"since": "weekly", "language": "python"},
        {"since": " WEEKLY ", "language": "Python"},
        {"since": "weekly", "language": "python", "spoken_language": "zh"},
    ]
    new = wizard.build_config(ai, [{"type": "github_trending", "config": cfg} for cfg in filters])

    charts = wizard.merge_configs(new, existing).sources.github
    assert [(c.since, c.language, c.spoken_language) for c in charts] == [
        (None, None, None),
        ("weekly", None, None),
        ("weekly", "python", None),
        ("weekly", "python", "zh"),
    ]


def test_merge_only_deduplicates_additions_and_preserves_existing_routes():
    existing = Config.model_validate({
        "ai": {"provider": "ollama", "model": "test", "api_key_env": ""},
        "sources": {
            "rss": [
                {"name": profile, "url": "https://example.com/feed", "profile": profile}
                for profile in ("tech-news", "tech-blog")
            ],
            "reddit": {"subreddits": [{"subreddit": "python", "sort": sort} for sort in ("hot", "new")]},
        },
    })
    channel = {"type": "telegram", "config": {"channel": "updates"}}
    additions = wizard.build_config(existing.ai, [channel, channel])

    merged = wizard.merge_configs(additions, existing)

    assert [feed.profile for feed in merged.sources.rss] == ["tech-news", "tech-blog"]
    assert [sub.sort for sub in merged.sources.reddit.subreddits] == ["hot", "new"]
    assert [entry.channel for entry in merged.sources.telegram.channels] == ["updates"]
    assert not existing.sources.telegram.channels
    assert merged.sources.rss[0] is not existing.sources.rss[0]
    assert merged.sources.telegram.channels[0] is not additions.sources.telegram.channels[0]


def test_source_count_excludes_empty_and_disabled_targets():
    config = Config.model_validate({
        "ai": {"provider": "ollama", "model": "test", "api_key_env": ""},
        "sources": {
            "hackernews": {"enabled": False},
            "reddit": {"users": [{"username": "alice"}], "subreddits": [{"subreddit": "python"}]},
            "twitter": {"users": ["bob", " "], "keywords": ["AI"]},
            "openbb": {"watchlists": [{"name": "empty"}, {"name": "off", "symbols": ["A"], "enabled": False}]},
            "google_news": {"enabled": True, "query": " "},
        },
    })

    assert wizard._count_sources(config) == 4


def test_merge_configs_preserves_all_existing_configuration_and_deduplicates_lists():
    existing = Config.model_validate(
        {
            "ai": {"provider": "openai", "model": "old", "api_key_env": "OLD_KEY"},
            "collection": {"time_window_hours": 36},
            "digest": {"max_items": 9},
            "extractors": {"html": {"type": "trafilatura", "favor_precision": True}},
            "email": {
                "imap_server": "imap.example.com", "smtp_server": "smtp.example.com",
                "email_address": "alerts@example.com", "enabled": True,
            },
            "webhook": {"url_env": "WEBHOOK_URL", "enabled": True},
            "sources": {
                "github": [
                    {"type": "user_events", "username": "alice", "enabled": False, "category": "old"},
                    {"type": "repo_releases", "owner": "acme", "repo": "core", "enabled": True},
                ],
                "hackernews": {"enabled": False, "fetch_top_stories": 77, "min_score": 12},
                "rss": [{"name": "Old", "url": "https://example.com/feed", "enabled": False}],
                "reddit": {
                    "enabled": False, "fetch_comments": 42,
                    "subreddits": [{"subreddit": "python", "enabled": False, "min_score": 99}],
                    "users": [{"username": "spez", "enabled": False, "fetch_limit": 3}],
                },
                "telegram": {
                    "enabled": False,
                    "channels": [{"channel": "updates", "enabled": False, "fetch_limit": 7}],
                },
                "twitter": {"enabled": True, "users": ["openai"], "fetch_limit": 4},
                "openbb": {"enabled": True, "watchlists": [{"name": "tech", "symbols": ["NVDA"]}]},
                "ossinsight": {"enabled": True, "keywords": ["agent"], "max_items": 8},
                "gdelt": {"enabled": True, "query": "robotics", "max_records": 13},
                "google_news": {"enabled": True, "query": "semiconductors", "country": "GB"},
            },
        }
    )
    new = wizard.build_config(
        AIConfig(provider=AIProvider.OLLAMA, model="new", api_key_env=""),
        [
            {"type": "github_user", "config": {"username": "alice"}},
            {"type": "github_user", "config": {"username": "alice"}},
            {"type": "rss", "config": {"name": "New", "url": "https://example.com/feed"}},
            {"type": "reddit_subreddit", "config": {"subreddit": "python"}},
            {"type": "reddit_user", "config": {"username": "spez"}},
            {"type": "telegram", "config": {"channel": "updates"}},
        ],
    )

    merged = wizard.merge_configs(new, existing)

    assert merged.extractors == existing.extractors
    assert merged.email == existing.email
    assert merged.webhook == existing.webhook
    assert merged.ai == new.ai
    assert merged.collection == existing.collection
    assert merged.digest == existing.digest
    for name in ("hackernews", "twitter", "openbb", "ossinsight", "gdelt", "google_news"):
        assert getattr(merged.sources, name) == getattr(existing.sources, name)
    assert merged.sources.reddit.enabled is False
    assert merged.sources.reddit.fetch_comments == 42
    assert merged.sources.telegram.enabled is False
    assert len(merged.sources.github) == 2
    assert len(merged.sources.rss) == 1
    assert len(merged.sources.reddit.subreddits) == 1
    assert len(merged.sources.reddit.users) == 1
    assert len(merged.sources.telegram.channels) == 1
    assert merged.sources.github[0].enabled is False
    assert merged.sources.github[0].category == "old"
    assert merged.sources.rss[0].enabled is False
    assert merged.sources.rss[0].name == "Old"
    assert merged.sources.reddit.subreddits[0].enabled is False
    assert merged.sources.reddit.subreddits[0].min_score == 99
    assert merged.sources.reddit.users[0].enabled is False
    assert merged.sources.reddit.users[0].fetch_limit == 3
    assert merged.sources.telegram.channels[0].enabled is False
    assert merged.sources.telegram.channels[0].fetch_limit == 7


def test_merge_configs_enables_sources_when_new_targets_are_added():
    existing = Config.model_validate({
        "ai": {"provider": "ollama", "model": "old", "api_key_env": ""},
        "sources": {
            "hackernews": {"enabled": False},
            "reddit": {"enabled": False},
            "telegram": {"enabled": False},
        },
    })
    new = wizard.build_config(
        AIConfig(provider=AIProvider.OLLAMA, model="new", api_key_env=""),
        [
            {"type": "hackernews", "config": {}},
            {"type": "reddit_subreddit", "config": {"subreddit": "python"}},
            {"type": "telegram", "config": {"channel": "updates"}},
        ],
    )

    merged = wizard.merge_configs(new, existing)

    assert merged.sources.hackernews.enabled is True
    assert merged.sources.reddit.enabled is True
    assert merged.sources.telegram.enabled is True


def test_data_dir_and_config_flags_are_forwarded_to_storage_and_presets(monkeypatch, tmp_path):
    data_dir = tmp_path / "state"
    data_dir.mkdir()
    (data_dir / "presets.json").touch()
    config_path = tmp_path / "custom" / "horizon.json"
    storage_calls = []
    load_presets_calls = []

    class RecordingStorage:
        def __init__(self, data_dir, config_path):
            storage_calls.append({"data_dir": data_dir, "config_path": config_path})

        def load_config(self):
            raise FileNotFoundError

    _prepare_main(monkeypatch, load_presets_calls)
    monkeypatch.setattr(wizard, "StorageManager", RecordingStorage)
    monkeypatch.setattr(
        "sys.argv",
        ["horizon-wizard", "--data-dir", str(data_dir), "--config", str(config_path)],
    )

    with pytest.raises(_StopWizard):
        wizard.main()

    assert storage_calls == [{"data_dir": str(data_dir), "config_path": str(config_path)}]
    assert load_presets_calls == [
        {"presets_path": str(data_dir / "presets.json"), "prefer_api": True}
    ]


def test_data_dir_and_config_default_to_data_directory(monkeypatch):
    storage_calls = []
    load_presets_calls = []

    class RecordingStorage:
        def __init__(self, data_dir, config_path):
            storage_calls.append({"data_dir": data_dir, "config_path": config_path})

        def load_config(self):
            raise FileNotFoundError

    _prepare_main(monkeypatch, load_presets_calls)
    monkeypatch.setattr(wizard, "StorageManager", RecordingStorage)
    monkeypatch.setattr("sys.argv", ["horizon-wizard"])

    with pytest.raises(_StopWizard):
        wizard.main()

    assert storage_calls == [{"data_dir": "data", "config_path": None}]
    assert load_presets_calls == [
        {"presets_path": str(Path("data") / "presets.json"), "prefer_api": True}
    ]


def test_missing_custom_presets_falls_back_to_bundled_file(monkeypatch, tmp_path):
    load_presets_calls = []

    class RecordingStorage:
        def __init__(self, data_dir, config_path):
            pass

        def load_config(self):
            raise FileNotFoundError

    _prepare_main(monkeypatch, load_presets_calls)
    monkeypatch.setattr(wizard, "StorageManager", RecordingStorage)
    monkeypatch.setattr(
        "sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path / "state")]
    )

    with pytest.raises(_StopWizard):
        wizard.main()

    assert load_presets_calls == [
        {"presets_path": str(Path("data") / "presets.json"), "prefer_api": True}
    ]


def test_log_level_flag_is_forwarded_to_configure_logging(monkeypatch):
    logging_calls = []
    load_presets_calls = []

    class RecordingStorage:
        def __init__(self, data_dir, config_path):
            pass

        def load_config(self):
            raise FileNotFoundError

    _prepare_main(monkeypatch, load_presets_calls)
    monkeypatch.setattr(wizard, "StorageManager", RecordingStorage)
    monkeypatch.setattr(
        wizard,
        "configure_logging",
        lambda console, level=None: logging_calls.append(level),
    )
    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--log-level", "debug"])

    with pytest.raises(_StopWizard):
        wizard.main()

    assert logging_calls == ["DEBUG"]


@pytest.mark.parametrize(
    "previous, merge, selected, expected",
    [
        pytest.param(None, False, [], True, id="fresh-default"),
        pytest.param(False, False, [], True, id="replace-default"),
        pytest.param(False, True, [], False, id="keep-disabled"),
        pytest.param(True, True, [], True, id="keep-enabled"),
        pytest.param(False, True, [{"type": "hackernews"}], True, id="explicit-selection"),
    ],
)
def test_wizard_saves_hackernews_setting(monkeypatch, tmp_path, previous, merge, selected, expected):
    ai = AIConfig(provider=AIProvider.OLLAMA, model="test", api_key_env="")
    storage = wizard.StorageManager(data_dir=str(tmp_path))
    if previous is not None:
        storage.save_config(Config(ai=ai, sources={"hackernews": {"enabled": previous}}))

    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path)])
    monkeypatch.setattr(wizard, "load_dotenv", lambda: None)
    monkeypatch.setattr(wizard, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(wizard, "configure_ai", lambda: ai)
    monkeypatch.setattr(wizard, "get_interests", lambda: "test")
    monkeypatch.setattr(wizard, "load_presets", lambda **kwargs: {"domains": []})
    monkeypatch.setattr(wizard, "_ai_recommendations_available", lambda config: False)
    monkeypatch.setattr(wizard, "select_sources", lambda *args: selected)
    monkeypatch.setattr(wizard.Confirm, "ask", lambda *args, **kwargs: merge)

    wizard.main()

    assert storage.load_config().sources.hackernews.enabled is expected


@pytest.mark.parametrize("content", ["{broken", '{"version": "1.0", "ai": {}}'])
def test_wizard_rejects_an_invalid_config_before_asking_anything(monkeypatch, tmp_path, capsys, content):
    path = tmp_path / "config.json"
    path.write_text(content)
    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path)])
    monkeypatch.setattr(wizard, "load_dotenv", lambda: None)
    monkeypatch.setattr(wizard, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(wizard, "console", Console(stderr=True, width=1000))
    monkeypatch.setattr(wizard, "configure_ai", lambda: pytest.fail("The wizard asked a question"))

    with pytest.raises(SystemExit) as error:
        wizard.main()

    assert error.value.code == 1
    assert f"Fix or move {path}" in capsys.readouterr().err
    assert path.read_text() == content


def test_wizard_reports_an_unreadable_env_file(monkeypatch, tmp_path, capsys):
    (tmp_path / ".env").write_bytes("KEY=x".encode("utf-16"))
    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path)])
    monkeypatch.setattr(wizard, "load_dotenv", lambda: load_dotenv(tmp_path / ".env"))
    monkeypatch.setattr(wizard, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(wizard, "console", Console(stderr=True, width=1000))

    with pytest.raises(SystemExit) as error:
        wizard.main()

    assert error.value.code == 1
    assert "Cannot read .env" in capsys.readouterr().err


def test_wizard_accepts_a_config_with_a_url_from_the_env_file(monkeypatch, tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({
        "ai": {"provider": "ollama", "model": "test", "api_key_env": ""},
        "sources": {"rss": [{"name": "Private", "url": "${TEST_FEED_URL}"}]},
    }))
    load_presets_calls = []
    _prepare_main(monkeypatch, load_presets_calls)
    monkeypatch.setattr(
        wizard, "load_dotenv", lambda: monkeypatch.setenv("TEST_FEED_URL", "https://example.com/feed")
    )
    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path)])

    with pytest.raises(_StopWizard):
        wizard.main()

    assert len(load_presets_calls) == 1
