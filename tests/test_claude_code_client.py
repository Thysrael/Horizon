import asyncio
import json
from pathlib import Path

import pytest

from src.ai import claude_code
from src.ai.client import create_ai_client
from src.ai.errors import AIProviderUnavailableError
from src.ai.tokens import get_usage_snapshot, reset_usage
from src.models import AIConfig


class FakeProcess:
    def __init__(self, stdout=b"", stderr=b"", hang=False):
        self.stdout, self.stderr, self.hang = stdout, stderr, hang
        self.returncode = None
        self.killed = False

    async def communicate(self, data):
        self.stdin = data
        if self.hang:
            await asyncio.sleep(3600)
        self.returncode = 0
        return self.stdout, self.stderr

    def kill(self):
        self.killed = True

    async def wait(self):
        self.returncode = -9


def _result(**fields):
    return json.dumps({"type": "result", "is_error": False, "result": "ok", **fields}).encode()


def _install(monkeypatch, process):
    call = {}

    async def spawn(*args, **kwargs):
        call.update(args=args, **kwargs)
        call["system"] = Path(args[args.index("--system-prompt-file") + 1]).read_text(encoding="utf-8")
        return process

    monkeypatch.setattr(claude_code.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(claude_code.asyncio, "create_subprocess_exec", spawn)
    return create_ai_client(AIConfig(provider="claude-code", model="haiku")), call


def test_complete_runs_an_isolated_cli_on_the_plan(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        monkeypatch.setenv(name, "leak")
    monkeypatch.setenv("CLAUDE_CODE_EFFORT_LEVEL", "low")
    process = FakeProcess(_result(usage={
        "input_tokens": 2, "cache_creation_input_tokens": 100,
        "cache_read_input_tokens": 5, "output_tokens": 7,
    }))
    client, call = _install(monkeypatch, process)
    reset_usage()

    assert asyncio.run(client.complete("system rules", "/context @secret.txt")) == "ok"

    assert not any(key.startswith("ANTHROPIC_") and value == "leak" for key, value in call["env"].items())
    assert call["env"]["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == "1"
    assert "CLAUDE_CODE_EFFORT_LEVEL" not in call["env"]
    assert call["args"][call["args"].index("--effort") + 1] == "high"
    assert process.stdin == b"Input:\n/context @secret.txt"
    assert call["system"] == "system rules"
    assert call["args"][call["args"].index("--tools") + 1] == ""
    assert "--strict-mcp-config" in call["args"]
    usage = get_usage_snapshot().per_provider["claude-code"]
    assert (usage.input_tokens, usage.output_tokens) == (107, 7)


@pytest.mark.parametrize(
    "stdout",
    [
        _result(is_error=True, api_error_status=429, result="Usage limit reached"),
        _result(is_error=True, api_error_status=404, result="Unknown model"),
        _result(is_error=True, api_error_status=None, result="Not logged in · Please run /login"),
        b"error: unknown option",
    ],
)
def test_failures_needing_user_action_stop_the_run(monkeypatch, stdout):
    client, _ = _install(monkeypatch, FakeProcess(stdout, stderr=b"details"))

    with pytest.raises(AIProviderUnavailableError):
        asyncio.run(client.complete("s", "u"))


@pytest.mark.parametrize(("status", "expected"), [(529, 529), (400, 400), (None, 503)])
def test_other_failures_stay_retryable(monkeypatch, status, expected):
    client, _ = _install(monkeypatch, FakeProcess(_result(is_error=True, api_error_status=status)))

    with pytest.raises(RuntimeError) as raised:
        asyncio.run(client.complete("s", "u"))

    assert not isinstance(raised.value, AIProviderUnavailableError)
    assert raised.value.status_code == expected


def test_timeout_kills_the_process(monkeypatch):
    process = FakeProcess(hang=True)
    client, _ = _install(monkeypatch, process)
    monkeypatch.setattr(claude_code, "_TIMEOUT_SEC", 0.01)

    with pytest.raises(RuntimeError, match="did not answer"):
        asyncio.run(client.complete("s", "u"))

    assert process.killed


def test_cancellation_kills_the_process(monkeypatch):
    process = FakeProcess(hang=True)
    client, _ = _install(monkeypatch, process)

    async def cancel_midway():
        task = asyncio.create_task(client.complete("s", "u"))
        await asyncio.sleep(0.01)
        task.cancel()
        await task

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cancel_midway())

    assert process.killed


def test_missing_cli_is_reported(monkeypatch):
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: None)

    with pytest.raises(AIProviderUnavailableError, match="not found"):
        create_ai_client(AIConfig(provider="claude-code", model="sonnet"))


@pytest.mark.parametrize(
    "extra", [{"base_url": "https://example.test"}, {"api_key_env": "X"}, {"extra_body": {"a": 1}}, {"model": " "}]
)
def test_config_rejects_api_options(extra):
    with pytest.raises(ValueError):
        AIConfig(**{"provider": "claude-code", "model": "sonnet", **extra})
