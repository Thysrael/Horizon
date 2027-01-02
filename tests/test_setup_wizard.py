from __future__ import annotations

import json
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from dotenv import load_dotenv
from rich.console import Console

from src.ai.client import create_ai_client
from src.models import AIConfig, AIProvider, Config
from src.setup import ai_recommend, presets, wizard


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


def test_preset_wins_before_toggle_and_when_building_directly(monkeypatch):
    ai = AIConfig(provider=AIProvider.OLLAMA, model="test", api_key_env="")
    url = "https://example.com/feed"
    preset = {"type": "rss", "origin": "preset", "config": {"name": "Blog", "url": url}}
    duplicate = {"type": "rss", "origin": "ai", "config": {"name": "AI alias", "url": url, "profile": "auto"}}
    channel = {"type": "telegram", "origin": "ai", "config": {"channel": "updates"}}
    monkeypatch.setattr(wizard.Prompt, "ask", lambda *args, **kwargs: "2")

    assert wizard.select_sources([preset], [duplicate, channel]) == [preset]
    built = wizard.build_config(ai, [preset, duplicate, channel, channel])
    assert [feed.name for feed in built.sources.rss] == ["Blog"]
    assert wizard._count_sources(built) == 2


def test_preset_routes_survive_selection_build_and_merge_for_new_targets(monkeypatch):
    ai = AIConfig(provider=AIProvider.OLLAMA, model="test", api_key_env="")
    routes = ["tech-news", "tech-blog", ["tech-news", "tech-blog"], ["tech-blog", "tech-news"]]
    feeds = [
        {"type": "rss", "config": {"url": "https://example.com/feed", "name": "Blog", "profile": route}}
        for route in [*routes, routes[2]]
    ]
    library = {"domains": [{"keywords": ["python"], "sources": feeds}]}
    matched = [src for src, _ in presets.match_sources("python", library)]
    assert matched == presets.collect_sources_from_domains(presets.match_domains("python", library))
    monkeypatch.setattr(wizard.Prompt, "ask", lambda *args, **kwargs: "")
    built = wizard.build_config(ai, wizard.select_sources(matched, []))
    merged = wizard.merge_configs(built, wizard.build_config(ai, []))

    assert [feed.profile for feed in built.sources.rss] == routes
    assert [feed.profile for feed in merged.sources.rss] == routes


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
    for name in ("tech-news", "finance-news", "ai-creator", "flightsim-news", "science-news"):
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

    assert len(new.sources.github) == 4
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
    feed = {"type": "rss", "config": {"url": "https://example.com/feed", "name": "Automatic"}}
    additions = wizard.build_config(existing.ai, [channel, feed])
    additions.sources.telegram.channels *= 2

    merged = wizard.merge_configs(additions, existing)

    assert [feed.profile for feed in merged.sources.rss] == ["tech-news", "tech-blog"]
    assert [sub.sort for sub in merged.sources.reddit.subreddits] == ["hot", "new"]
    assert [entry.channel for entry in merged.sources.telegram.channels] == ["updates"]
    assert not existing.sources.telegram.channels
    assert merged.sources.rss[0] is not existing.sources.rss[0]
    assert merged.sources.telegram.channels[0] is not additions.sources.telegram.channels[0]


def test_new_subreddit_keeps_distinct_listings():
    ai = AIConfig(provider=AIProvider.OLLAMA, model="test", api_key_env="")
    listings = [("hot", "day"), ("hot", "week"), ("new", "day"), ("top", "day"), ("top", "week")]
    built = wizard.build_config(ai, [
        {"type": "reddit_subreddit", "config": {"subreddit": "python", "sort": sort, "time_filter": period}}
        for sort, period in listings
    ])
    merged = wizard.merge_configs(built, wizard.build_config(ai, []))

    assert [(sub.sort, sub.time_filter) for sub in merged.sources.reddit.subreddits] == [
        ("hot", "day"), ("new", "day"), ("top", "day"), ("top", "week"),
    ]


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
    load_presets_calls = []

    _prepare_main(monkeypatch, load_presets_calls)
    storage = _mock_empty_storage(monkeypatch)
    monkeypatch.setattr(
        "sys.argv",
        ["horizon-wizard", "--data-dir", str(data_dir), "--config", str(config_path)],
    )

    with pytest.raises(_StopWizard):
        wizard.main()

    storage.assert_called_once_with(data_dir=str(data_dir), config_path=str(config_path))
    assert load_presets_calls == [
        {"presets_path": str(data_dir / "presets.json"), "prefer_api": True}
    ]


def _mock_empty_storage(monkeypatch):
    storage = Mock()
    storage.return_value.load_config.side_effect = FileNotFoundError
    monkeypatch.setattr(wizard, "StorageManager", storage)
    return storage

def test_data_dir_and_config_default_to_data_directory(monkeypatch):
    load_presets_calls = []
    _prepare_main(monkeypatch, load_presets_calls)
    storage = _mock_empty_storage(monkeypatch)
    monkeypatch.setattr("sys.argv", ["horizon-wizard"])

    with pytest.raises(_StopWizard):
        wizard.main()

    storage.assert_called_once_with(data_dir="data", config_path=None)
    assert load_presets_calls == [
        {"presets_path": str(Path("data") / "presets.json"), "prefer_api": True}
    ]


def test_missing_custom_presets_falls_back_to_bundled_file(monkeypatch, tmp_path):
    load_presets_calls = []

    _prepare_main(monkeypatch, load_presets_calls)
    _mock_empty_storage(monkeypatch)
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

    _prepare_main(monkeypatch, load_presets_calls)
    _mock_empty_storage(monkeypatch)
    monkeypatch.setattr(
        wizard,
        "configure_logging",
        lambda console, level=None: logging_calls.append(level),
    )
    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--log-level", "debug"])

    with pytest.raises(_StopWizard):
        wizard.main()

    assert logging_calls == ["DEBUG"]


@pytest.fixture
def offline_wizard(monkeypatch, tmp_path):
    ai = AIConfig(provider=AIProvider.OLLAMA, model="test", api_key_env="")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(wizard, "load_dotenv", lambda: None)
    monkeypatch.setattr(wizard, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(wizard, "configure_ai", lambda: ai)
    monkeypatch.setattr(wizard, "get_interests", lambda: "test")
    monkeypatch.setattr(wizard, "load_presets", lambda **kwargs: {"domains": []})
    monkeypatch.setattr(wizard, "_ai_recommendations_available", lambda config: False)
    monkeypatch.setattr(wizard, "select_sources", lambda *args: [])
    monkeypatch.setattr(wizard, "console", Console(stderr=True, width=200))
    return ai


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
def test_wizard_saves_hackernews_setting(offline_wizard, monkeypatch, tmp_path, previous, merge, selected, expected):
    storage = wizard.StorageManager(data_dir=str(tmp_path))
    if previous is not None:
        storage.save_config(Config(ai=offline_wizard, sources={"hackernews": {"enabled": previous}}))

    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path)])
    monkeypatch.setattr(wizard, "select_sources", lambda *args: selected)
    monkeypatch.setattr(wizard.Confirm, "ask", lambda *args, **kwargs: merge)

    wizard.main()

    assert storage.load_config().sources.hackernews.enabled is expected


@pytest.mark.parametrize("paths, command", [
    ([], "Run horizon to start"),
    (["--data-dir", "my news"], "Run horizon --data-dir 'my news' to start"),
    (["--data-dir", "state", "--config", "ai.json"], "Run horizon --data-dir state --config ai.json to start"),
])
def test_wizard_shows_the_command_for_the_saved_config(offline_wizard, monkeypatch, capsys, paths, command):
    monkeypatch.setattr("sys.argv", ["horizon-wizard", *paths])

    wizard.main()

    assert command in capsys.readouterr().err


@pytest.mark.parametrize("name, content, message", [
    ("config.json", b"{broken", "Fix or move"),
    ("config.json", b'{"version": "1.0", "ai": {}}', "Fix or move"),
    (".env", "KEY=x".encode("utf-16"), "Cannot read .env"),
])
def test_wizard_rejects_invalid_files_before_prompting(monkeypatch, tmp_path, capsys, name, content, message):
    path = tmp_path / name
    path.write_bytes(content)
    monkeypatch.setattr("sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path)])
    monkeypatch.setattr(wizard, "load_dotenv", lambda: load_dotenv(tmp_path / ".env"))
    monkeypatch.setattr(wizard, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(wizard, "configure_ai", lambda: pytest.fail("The wizard asked a question"))
    monkeypatch.setattr(wizard, "console", Console(stderr=True))

    with pytest.raises(SystemExit) as error:
        wizard.main()

    assert error.value.code == 1
    assert message in capsys.readouterr().err
    assert path.read_bytes() == content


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


@pytest.fixture
def run_wizard(monkeypatch, tmp_path):
    """Run the whole wizard with a local preset file and return its output."""
    def run(ai_available=False):
        (tmp_path / "presets.json").write_text('{"domains": []}')
        output = StringIO()
        monkeypatch.setattr("sys.argv", ["horizon-wizard", "--data-dir", str(tmp_path)])
        monkeypatch.setattr(wizard, "load_dotenv", lambda: None)
        monkeypatch.setattr(wizard, "configure_logging", lambda *args, **kwargs: None)
        monkeypatch.setattr(
            wizard, "configure_ai", lambda: AIConfig(provider=AIProvider.OLLAMA, model="test", api_key_env="")
        )
        monkeypatch.setattr(wizard, "get_interests", lambda: "test")
        monkeypatch.setattr(wizard, "_ai_recommendations_available", lambda config: ai_available)
        monkeypatch.setattr(wizard, "select_sources", lambda *args: [])
        monkeypatch.setattr(wizard.Confirm, "ask", lambda *args, **kwargs: True)
        monkeypatch.setattr(wizard, "console", Console(file=output, width=200))
        wizard.main()
        assert (tmp_path / "config.json").exists()
        return output.getvalue()

    return run


@pytest.mark.parametrize("offline, reachable, expected", [
    ("0", True, "Loaded preset sources from API"),
    ("0", False, "Could not load presets from the API. Using local presets."),
    ("1", True, "Using local presets (offline mode)"),
])
def test_wizard_names_the_preset_source(monkeypatch, run_wizard, offline, reachable, expected):
    def get(url, **kwargs):
        if not reachable:
            raise httpx.ConnectTimeout("timed out")
        return httpx.Response(200, json={"categories": []}, request=httpx.Request("GET", url))

    monkeypatch.setenv("HORIZON_OFFLINE", offline)
    monkeypatch.setattr(presets.httpx, "get", get)

    output = run_wizard()

    messages = ("Loaded preset sources from API", "Could not load presets from the API", "offline mode")
    assert expected in output
    assert sum(message in output for message in messages) == 1


def test_wizard_reports_a_failed_ai_request_and_continues(monkeypatch, run_wizard):
    class Client:
        async def complete(self, **kwargs):
            error = RuntimeError("Incorrect API key provided: sk-test")
            error.status_code = 401
            raise error

    monkeypatch.setenv("HORIZON_OFFLINE", "1")
    monkeypatch.setattr(ai_recommend, "create_ai_client", lambda config: Client())

    output = run_wizard(ai_available=True)

    assert "AI recommendations failed: RuntimeError HTTP 401" in output
    assert "sk-test" not in output
    assert "AI returned no additional recommendations" not in output
