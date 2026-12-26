from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from rich.console import Console

from src.models import WebhookConfig
from src.services import webhook_cli


def _fake_config(webhook=None, languages=("en",), icon_style="emoji"):
    return SimpleNamespace(
        webhook=webhook,
        ai=SimpleNamespace(languages=list(languages)),
        display=SimpleNamespace(icon_style=icon_style),
    )


@pytest.fixture
def storage(monkeypatch):
    monkeypatch.setattr(webhook_cli, "configure_logging", Mock())
    monkeypatch.setattr(webhook_cli.console, "print", Mock())
    monkeypatch.setattr(webhook_cli, "load_dotenv", lambda: None)
    monkeypatch.setattr("sys.argv", ["horizon-webhook"])
    manager = Mock()
    monkeypatch.setattr(webhook_cli, "StorageManager", manager)
    return manager.return_value


def test_exits_when_webhook_not_enabled(storage):
    storage.load_config.return_value = _fake_config()
    with pytest.raises(SystemExit) as exc:
        webhook_cli.main()
    assert exc.value.code == 1


@pytest.fixture
def webhook_request(monkeypatch, storage):
    monkeypatch.setenv("TEST_WEBHOOK_URL", "https://example.com/webhook")
    storage.load_config.return_value = _fake_config(
        webhook=WebhookConfig(enabled=True, url_env="TEST_WEBHOOK_URL", languages=["en"])
    )
    request = AsyncMock(return_value=httpx.Response(200))
    monkeypatch.setattr("src.services.webhook.safe_request", request)
    return request


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(503),
        httpx.Response(200, json={"ok": False}),
        httpx.ConnectError("offline"),
    ],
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


@pytest.mark.parametrize("args, requests", [([], 1), (["--lang", "zh"], 0), (["--dry-run"], 0)])
def test_success_and_intentional_skips(monkeypatch, webhook_request, args, requests):
    monkeypatch.setattr("sys.argv", ["horizon-webhook", *args])

    webhook_cli.main()

    assert webhook_request.await_count == requests


@pytest.mark.parametrize(
    "args, lang, dry_run, delivery",
    [
        ([], "zh", False, None),
        (
            ["--lang", "en", "--dry-run", "--delivery", "summary_and_items"],
            "en",
            True,
            "summary_and_items",
        ),
    ],
)
def test_run_options(monkeypatch, storage, args, lang, dry_run, delivery):
    webhook = WebhookConfig(enabled=True)
    storage.load_config.return_value = _fake_config(webhook, languages=["zh", "en"])
    run = AsyncMock()
    monkeypatch.setattr(webhook_cli, "_run_test", run)
    monkeypatch.setattr("sys.argv", ["horizon-webhook", *args])

    webhook_cli.main()

    run.assert_awaited_once_with(webhook, lang, dry_run, delivery, "emoji")


def test_preview_preserves_literal_markup(monkeypatch):
    console = Console(record=True, width=160)
    monkeypatch.setattr(webhook_cli, "console", console)
    notifier = Mock()
    notifier.build_preview.return_value = {
        "url": "https://example.com/[hook]",
        "headers": {"Content-Type": "application/json", "X-Test": "[/header]"},
        "body": '{"text":"[/payload]"}',
        "wecom_attachment_upload": {"filename": "[file].md", "url": "https://example.com/upload"},
    }
    webhook_cli._preview_message(notifier, "[/title]", "[link](url) [/app]", {}, "blue")
    output = console.export_text()
    for literal in ("[/title]", "[link](url) [/app]", "[hook]", "[file].md", "[/payload]", "[/header]"):
        assert literal in output


def test_brackets_in_an_unexpected_error_are_printed_as_text(monkeypatch, storage):
    console = Console(record=True, width=200)
    storage.load_config.return_value = _fake_config(WebhookConfig(enabled=True))
    monkeypatch.setattr(webhook_cli, "_run_test", AsyncMock(side_effect=ValueError("bad [/url] value")))
    monkeypatch.setattr(webhook_cli, "console", console)
    monkeypatch.setattr("sys.argv", ["horizon-webhook"])

    with pytest.raises(SystemExit) as exc_info:
        webhook_cli.main()

    assert exc_info.value.code == 1
    assert "Error: bad [/url] value" in console.export_text()
