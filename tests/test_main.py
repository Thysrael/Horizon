import json
import os
import shlex
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from rich.console import Console

from src import main as main_module
from src.models import ContentItem, SourceType
from src.scrapers.collector import FetchReport, SourceFetchOutcome
from src.services import webhook_cli, wechat_cli
from src.storage.manager import ConfigError


@pytest.fixture
def profile_workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main_module, "load_dotenv", lambda: None)
    monkeypatch.setattr(main_module, "configure_logging", lambda *args, **kwargs: None)
    config = {
        "ai": {"provider": "openai", "model": "test", "api_key_env": "UNUSED"},
        "processing": {"profiles_dir": str(Path(__file__).resolve().parents[1] / "profiles")},
        "sources": {"rss": [
            {"name": "other", "url": "https://example.com/blog", "profile": "tech-blog"},
            {"name": "shared", "url": "https://example.com/both", "profile": ["tech-blog", "tech-news"]},
        ]},
        "email": {"enabled": True, "imap_server": "mail", "smtp_server": "mail", "email_address": "a@b.com"},
        "webhook": {"enabled": True, "url_env": "UNUSED"},
        "wechat": {"enabled": True},
    }
    (tmp_path / "input.json").write_text(json.dumps(config))

    def run(*args):
        monkeypatch.setattr("sys.argv", ["horizon", "-d", "state", "-c", "input.json", *args])
        main_module.main()

    return run


@pytest.mark.parametrize("args", [["--include-unrouted"], ["-p", "not-a-profile"]])
def test_invalid_profile_options_fail_before_collection(profile_workspace, args, monkeypatch):
    fetch = Mock()
    monkeypatch.setattr("src.scrapers.collector.SourceCollector.fetch", fetch)
    with pytest.raises(SystemExit) as exc:
        profile_workspace(*args)
    assert exc.value.code == 2
    fetch.assert_not_called()


@pytest.mark.parametrize("include_auto", [False, True])
def test_profile_run_filters_before_fetch_and_score_and_saves_locally(
    profile_workspace, include_auto, tmp_path, monkeypatch, capsys,
):
    summaries = tmp_path / "state/summaries"
    summaries.mkdir(parents=True)
    now = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
    monkeypatch.setattr("src.orchestrator.datetime", Mock(now=Mock(return_value=now)))
    today = now.date()
    full = summaries / f"horizon-{today}-en.md"
    full.write_text("full briefing")
    for channel in ("EmailManager", "WebhookNotifier", "WeChatNotifier", "save_pages_post"):
        monkeypatch.setattr(f"src.services.publisher.{channel}", lambda *a, **kw: pytest.fail("external delivery"))

    async def fetch(collector, since):
        sources = collector.config.sources
        assert sources.hackernews.enabled is include_auto
        assert [s.name for s in sources.rss] == ["shared"]
        items = [ContentItem(
            id="rss:shared", source_type=SourceType.RSS, title="Blog", url="https://example.com/blog",
            profile=sources.rss[0].profile, published_at=since,
        )]
        if include_auto:
            items.append(ContentItem(
                id="hn:news", source_type=SourceType.HACKERNEWS, title="News",
                url="https://example.com/news", published_at=since,
            ))
        return FetchReport([SourceFetchOutcome("test", "success", items)])

    responses = [
        {"profile": "tech-blog", "confidence": 1, "reason": "blog"},
        {"profile": "tech-news", "confidence": 1, "reason": "news"},
        {"score": 9, "reason": "news", "summary": "New release"},
        {"tool_requests": []},
        {"title": "New release", "blocks": [
            {"id": "summary", "title": "Summary", "content": "Released today."},
            {"id": "background", "title": "Background", "content": "First release."},
        ]},
    ]
    client = AsyncMock()
    client.complete.side_effect = map(json.dumps, responses)
    monkeypatch.setattr("src.scrapers.collector.SourceCollector.fetch", fetch)
    monkeypatch.setattr("src.orchestrator.create_ai_client", lambda config: client)
    flags = ["--include-unrouted"] if include_auto else []
    profile_workspace("-p", "tech-news", *flags)
    assert client.complete.await_count == (5 if include_auto else 1)
    assert full.read_text() == "full briefing"
    digest = (summaries / f"horizon-{today}-tech-news-en.md").read_text()
    assert ("Released today." in digest) is include_auto
    assert "https://example.com/blog" not in digest
    assert "Pages copy failed" not in capsys.readouterr().err


def test_version_matches_project_without_config_or_banner(monkeypatch, capsys, tmp_path):
    project = Path(__file__).resolve().parents[1] / "pyproject.toml"
    expected = tomllib.loads(project.read_text(encoding="utf-8"))["project"]["version"]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["horizon", "--version"])

    with pytest.raises(SystemExit) as exc_info:
        main_module.main()

    assert exc_info.value.code == 0
    output = capsys.readouterr()
    assert output.out == f"Horizon {expected}\n"
    assert output.err == ""


def test_startup_and_fallback_checks_do_not_load_unused_sdks():
    # Use a fresh interpreter: other tests import SDKs during collection.
    code = """
import sys
import src.main, src.mcp.server, src.setup.wizard
from src.ai.client import ChainedAIClient
from src.models import AIConfig

def loaded():
    return {"openai", "anthropic", "google.genai", "litellm"}.intersection(sys.modules)

chain = ChainedAIClient([
    AIConfig(provider=provider, model="test", api_key_env="TEST_SDK_KEY")
    for provider in ("deepseek", "anthropic", "gemini")
])
assert not loaded(), loaded()
chain._get_client(0)
assert chain._should_fallback(RuntimeError("rate limit"))
assert loaded() == {"openai"}, loaded()
"""
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-c", code], cwd=root, env={**os.environ, "TEST_SDK_KEY": "offline"}, check=True)


@pytest.fixture(params=[main_module, webhook_cli], ids=["main", "webhook"])
def cli(request, monkeypatch):
    module = request.param
    monkeypatch.setattr(module, "StorageManager", Mock())
    monkeypatch.setattr(module, "configure_logging", Mock())
    monkeypatch.setattr(module, "load_dotenv", lambda: None)
    monkeypatch.setattr(module, "console", Console(width=120, force_terminal=False))
    return module


@pytest.mark.parametrize(
    "args, data_dir, config_path, level",
    [
        ([], "data", None, "WARNING"),
        (
            ["--data-dir", "state", "--config", "custom.json", "--log-level", "debug"],
            "state",
            "custom.json",
            "DEBUG",
        ),
    ],
)
def test_cli_forwards_options(monkeypatch, cli, args, data_dir, config_path, level):
    cli.StorageManager.return_value.load_config.side_effect = ConfigError("invalid config")
    monkeypatch.setattr("sys.argv", ["horizon", *args])

    with pytest.raises(SystemExit):
        cli.main()

    cli.StorageManager.assert_called_once_with(data_dir=data_dir, config_path=config_path)
    cli.configure_logging.assert_called_once_with(cli.console, level=level)


def test_config_error_preserves_literal_markup(monkeypatch, capsys, cli):
    cli.StorageManager.return_value.load_config.side_effect = ConfigError("invalid [/bold red] config")
    monkeypatch.setattr("sys.argv", ["horizon"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert "Error loading configuration: invalid [/bold red] config" in capsys.readouterr().out


@pytest.mark.parametrize("module, argv", [
    (main_module, ["horizon"]),
    (webhook_cli, ["horizon-webhook", "--dry-run"]),
    (wechat_cli, ["horizon-wechat", "status"]),
])
def test_interrupted_command_exits_with_130(module, argv, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setattr(module, "configure_logging", Mock())
    monkeypatch.setattr(module, "load_dotenv", Mock())
    monkeypatch.setattr(module, "StorageManager", Mock())
    module.StorageManager.return_value.load_config.side_effect = KeyboardInterrupt

    with pytest.raises(SystemExit) as exc:
        module.main()

    assert exc.value.code == 130
    assert "Interrupted" in capsys.readouterr().err


def test_fatal_error_preserves_literal_markup(monkeypatch, capsys):
    monkeypatch.setattr(main_module, "configure_logging", Mock())
    monkeypatch.setattr(main_module, "console", Console(width=120, force_terminal=False))
    monkeypatch.setattr(main_module, "load_dotenv", Mock(side_effect=RuntimeError("bad [name]")))
    monkeypatch.setattr("sys.argv", ["horizon"])
    with pytest.raises(SystemExit) as exc:
        main_module.main()
    assert exc.value.code == 1
    assert "Fatal error: bad [name]" in capsys.readouterr().out


@pytest.mark.parametrize("has_example", [False, True])
def test_missing_custom_config_shows_literal_path_without_wizard(monkeypatch, tmp_path, capsys, has_example):
    config_path = tmp_path / "[name]" / "horizon.json"
    monkeypatch.chdir(tmp_path)
    example = Path("data/config.example.json")
    if has_example:
        example.parent.mkdir()
        example.touch()
    monkeypatch.setattr(main_module, "console", Console(width=500, force_terminal=False))
    monkeypatch.setattr(main_module, "configure_logging", Mock())
    monkeypatch.setattr(main_module, "load_dotenv", lambda: None)
    monkeypatch.setattr("sys.argv", ["horizon", "--config", str(config_path)])

    with pytest.raises(SystemExit) as exc:
        main_module.main()

    assert exc.value.code == 1
    rendered = capsys.readouterr().out
    assert f"Expected config: {config_path}" in rendered
    assert "horizon-wizard" not in rendered
    if has_example:
        assert f"mkdir -p {shlex.quote(str(config_path.parent))}" in rendered
        assert f"cp {shlex.quote(str(example))} {shlex.quote(str(config_path))}" in rendered
    else:
        assert "config.example.json" not in rendered
