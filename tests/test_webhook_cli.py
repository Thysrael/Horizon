from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from src.models import WebhookConfig
from src.services import webhook_cli


def _fake_config(webhook=None, languages=("en",), icon_style="emoji"):
    return SimpleNamespace(
        webhook=webhook,
        ai=SimpleNamespace(languages=list(languages)),
        display=SimpleNamespace(icon_style=icon_style),
    )


def _silence(monkeypatch):
    monkeypatch.setattr(webhook_cli, "configure_logging", lambda console, level=None: None)
    monkeypatch.setattr(webhook_cli.console, "print", lambda *args, **kwargs: None)
    monkeypatch.setattr(webhook_cli, "load_dotenv", lambda: None)


def test_data_dir_and_config_flags_are_forwarded_to_storage_manager(monkeypatch, tmp_path):
    data_dir = tmp_path / "state"
    config_path = tmp_path / "custom" / "horizon.json"
    storage_calls = []

    class RecordingStorage:
        def __init__(self, data_dir, config_path):
            storage_calls.append({"data_dir": data_dir, "config_path": config_path})

        def load_config(self):
            return _fake_config()

    _silence(monkeypatch)
    monkeypatch.setattr(webhook_cli, "StorageManager", RecordingStorage)
    monkeypatch.setattr(
        "sys.argv",
        ["horizon-webhook", "--data-dir", str(data_dir), "--config", str(config_path)],
    )

    with pytest.raises(SystemExit):
        webhook_cli.main()

    assert storage_calls == [{"data_dir": str(data_dir), "config_path": str(config_path)}]


def test_data_dir_and_config_default_to_data_directory(monkeypatch):
    storage_calls = []

    class RecordingStorage:
        def __init__(self, data_dir, config_path):
            storage_calls.append({"data_dir": data_dir, "config_path": config_path})

        def load_config(self):
            return _fake_config()

    _silence(monkeypatch)
    monkeypatch.setattr(webhook_cli, "StorageManager", RecordingStorage)
    monkeypatch.setattr("sys.argv", ["horizon-webhook"])

    with pytest.raises(SystemExit):
        webhook_cli.main()

    assert storage_calls == [{"data_dir": "data", "config_path": None}]


def test_log_level_flag_is_forwarded_to_configure_logging(monkeypatch):
    logging_calls = []

    class FixedStorage:
        def __init__(self, data_dir, config_path):
            pass

        def load_config(self):
            return _fake_config()

    monkeypatch.setattr(webhook_cli.console, "print", lambda *args, **kwargs: None)
    monkeypatch.setattr(webhook_cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(webhook_cli, "StorageManager", FixedStorage)
    monkeypatch.setattr(
        webhook_cli,
        "configure_logging",
        lambda console, level=None: logging_calls.append(level),
    )
    monkeypatch.setattr("sys.argv", ["horizon-webhook", "--log-level", "debug"])

    with pytest.raises(SystemExit):
        webhook_cli.main()

    assert logging_calls == ["DEBUG"]


def test_exits_when_webhook_not_enabled(monkeypatch):
    class FixedStorage:
        def __init__(self, data_dir, config_path):
            pass

        def load_config(self):
            return _fake_config(webhook=None)

    _silence(monkeypatch)
    monkeypatch.setattr(webhook_cli, "StorageManager", FixedStorage)
    monkeypatch.setattr("sys.argv", ["horizon-webhook"])

    with pytest.raises(SystemExit) as exc_info:
        webhook_cli.main()

    assert exc_info.value.code == 1


@pytest.fixture
def webhook_request(monkeypatch):
    _silence(monkeypatch)
    monkeypatch.setattr("sys.argv", ["horizon-webhook"])
    monkeypatch.setenv("TEST_WEBHOOK_URL", "https://example.com/webhook")
    storage = Mock()
    storage.return_value.load_config.return_value = _fake_config(
        webhook=WebhookConfig(enabled=True, url_env="TEST_WEBHOOK_URL", languages=["en"])
    )
    monkeypatch.setattr(webhook_cli, "StorageManager", storage)
    request = AsyncMock(return_value=httpx.Response(200))
    monkeypatch.setattr("src.services.webhook.safe_request", request)
    return request


@pytest.mark.parametrize(
    "failure",
    [httpx.Response(503), httpx.Response(200, json={"ok": False}), httpx.ConnectError("offline")],
)
def test_partial_failure_exits_after_all_messages(monkeypatch, webhook_request, failure):
    monkeypatch.setattr("sys.argv", ["horizon-webhook", "--delivery", "summary_and_items"])
    webhook_request.side_effect = [httpx.Response(200), failure, httpx.Response(200)]

    with pytest.raises(SystemExit) as exc_info:
        webhook_cli.main()

    assert exc_info.value.code == 1
    assert webhook_request.await_count == 3


def test_missing_url_exits_without_request(monkeypatch, webhook_request):
    monkeypatch.delenv("TEST_WEBHOOK_URL")

    with pytest.raises(SystemExit) as exc_info:
        webhook_cli.main()

    assert exc_info.value.code == 1
    webhook_request.assert_not_awaited()


@pytest.mark.parametrize(
    "args, requests", [([], 1), (["--lang", "zh"], 0), (["--dry-run"], 0)]
)
def test_success_and_intentional_skips(monkeypatch, webhook_request, args, requests):
    monkeypatch.setattr("sys.argv", ["horizon-webhook", *args])

    webhook_cli.main()

    assert webhook_request.await_count == requests


def test_lang_dry_run_and_delivery_flags_are_forwarded_to_run_test(monkeypatch):
    run_calls = []

    async def fake_run_test(webhook_config, lang, dry_run, delivery_override=None, icon_style="emoji"):
        run_calls.append(
            {
                "webhook_config": webhook_config,
                "lang": lang,
                "dry_run": dry_run,
                "delivery_override": delivery_override,
                "icon_style": icon_style,
            }
        )

    webhook_config = WebhookConfig(enabled=True)

    class FixedStorage:
        def __init__(self, data_dir, config_path):
            pass

        def load_config(self):
            return _fake_config(webhook=webhook_config, languages=["en", "zh"])

    _silence(monkeypatch)
    monkeypatch.setattr(webhook_cli, "StorageManager", FixedStorage)
    monkeypatch.setattr(webhook_cli, "_run_test", fake_run_test)
    monkeypatch.setattr(
        "sys.argv",
        ["horizon-webhook", "--lang", "zh", "--dry-run", "--delivery", "summary_and_items"],
    )

    webhook_cli.main()

    assert run_calls == [
        {
            "webhook_config": webhook_config,
            "lang": "zh",
            "dry_run": True,
            "delivery_override": "summary_and_items",
            "icon_style": "emoji",
        }
    ]


def test_lang_defaults_to_first_configured_language(monkeypatch):
    run_calls = []

    async def fake_run_test(webhook_config, lang, dry_run, delivery_override=None, icon_style="emoji"):
        run_calls.append(lang)

    class FixedStorage:
        def __init__(self, data_dir, config_path):
            pass

        def load_config(self):
            return _fake_config(webhook=WebhookConfig(enabled=True), languages=["zh", "en"])

    _silence(monkeypatch)
    monkeypatch.setattr(webhook_cli, "StorageManager", FixedStorage)
    monkeypatch.setattr(webhook_cli, "_run_test", fake_run_test)
    monkeypatch.setattr("sys.argv", ["horizon-webhook"])

    webhook_cli.main()

    assert run_calls == ["zh"]


def test_config_error_escapes_rich_markup(monkeypatch):
    import io
    from rich.console import Console
    from src.storage.manager import ConfigError

    buf = io.StringIO()

    class BrokenStorage:
        def __init__(self, data_dir, config_path):
            pass

        def load_config(self):
            raise ConfigError("invalid [/bold red] config")

    monkeypatch.setattr(webhook_cli, "configure_logging", lambda console, level=None: None)
    monkeypatch.setattr(webhook_cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(webhook_cli, "StorageManager", BrokenStorage)
    monkeypatch.setattr(webhook_cli, "console", Console(file=buf, force_terminal=False))
    monkeypatch.setattr("sys.argv", ["horizon-webhook"])

    with pytest.raises(SystemExit) as exc_info:
        webhook_cli.main()

    assert exc_info.value.code == 1
    assert "invalid [/bold red] config" in buf.getvalue()
