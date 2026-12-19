"""Tests for the LiteLLM client (direct provider calls and LiteLLM proxy)."""

from __future__ import annotations

import asyncio
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.ai.client import LiteLLMClient, create_ai_client
from src.ai.tokens import get_usage_snapshot, reset_usage
from src.models import AIConfig, AIProvider, AI_PROVIDER_DEFAULTS
from src.setup import wizard


class _FakeBadRequestError(Exception):
    pass


def _response(content="{}", prompt_tokens=12, completion_tokens=5):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


@pytest.fixture
def fake_litellm(monkeypatch):
    module = types.ModuleType("litellm")
    module.acompletion = AsyncMock(return_value=_response('{"score": 7}'))
    module.BadRequestError = _FakeBadRequestError
    monkeypatch.setitem(sys.modules, "litellm", module)
    return module


def _make_config(**overrides) -> AIConfig:
    values = {
        "provider": AIProvider.LITELLM,
        "model": "anthropic/claude-sonnet-4-5",
        "api_key_env": "LITELLM_API_KEY",
        "temperature": 0.3,
        "max_tokens": 4096,
    }
    values.update(overrides)
    return AIConfig(**values)


def _complete(client, **kwargs):
    return asyncio.run(client.complete("system prompt", "user prompt", **kwargs))


def test_provider_defaults():
    defaults = AI_PROVIDER_DEFAULTS[AIProvider.LITELLM]
    assert AIProvider.LITELLM.value == "litellm"
    assert defaults["api_key_env"] == "LITELLM_API_KEY"
    assert defaults["base_url"] is None
    assert defaults["model"]


def test_factory_creates_litellm_client(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    assert isinstance(create_ai_client(_make_config()), LiteLLMClient)


def test_direct_call_sends_native_model_with_json_mode_and_drop_params(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")

    result = _complete(create_ai_client(_make_config()))

    assert result == '{"score": 7}'
    fake_litellm.acompletion.assert_awaited_once_with(
        model="anthropic/claude-sonnet-4-5",
        messages=[
            {"role": "system", "content": "system prompt"},
            {"role": "user", "content": "user prompt"},
        ],
        max_tokens=4096,
        response_format={"type": "json_object"},
        drop_params=True,
        temperature=0.3,
        api_key="sk-test",
    )


def test_call_overrides_temperature_and_max_tokens(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")

    _complete(create_ai_client(_make_config()), temperature=0.0, max_tokens=256)

    kwargs = fake_litellm.acompletion.await_args.kwargs
    assert kwargs["temperature"] == 0.0
    assert kwargs["max_tokens"] == 256


@pytest.mark.parametrize("api_key_env", ["", "LITELLM_API_KEY"])
def test_key_is_optional_and_left_to_provider_env_vars(fake_litellm, monkeypatch, api_key_env):
    monkeypatch.delenv("LITELLM_API_KEY", raising=False)

    _complete(create_ai_client(_make_config(api_key_env=api_key_env)))

    assert "api_key" not in fake_litellm.acompletion.await_args.kwargs


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("gemini-2.5-flash", "litellm_proxy/gemini-2.5-flash"),
        ("litellm_proxy/gpt-4.1-mini", "litellm_proxy/gpt-4.1-mini"),
    ],
)
def test_proxy_base_url_routes_proxy_model_names(fake_litellm, monkeypatch, model, expected):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-virtual")
    config = _make_config(model=model, base_url=" http://localhost:4000/ ")

    _complete(create_ai_client(config))

    kwargs = fake_litellm.acompletion.await_args.kwargs
    assert kwargs["model"] == expected
    assert kwargs["api_base"] == "http://localhost:4000"
    assert kwargs["api_key"] == "sk-virtual"


def test_extra_body_options_reach_litellm(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    config = _make_config(extra_body={"reasoning_effort": "low", "max_completion_tokens": 900})

    _complete(create_ai_client(config))

    kwargs = fake_litellm.acompletion.await_args.kwargs
    assert kwargs["reasoning_effort"] == "low"
    assert kwargs["max_tokens"] == 900
    assert "max_completion_tokens" not in kwargs


def test_rejected_temperature_is_learned_once(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    fake_litellm.acompletion.side_effect = [
        _FakeBadRequestError("temperature is not supported with this model"),
        _response("first"),
        _response("second"),
    ]
    client = create_ai_client(_make_config())

    assert _complete(client) == "first"
    assert _complete(client) == "second"

    calls = fake_litellm.acompletion.await_args_list
    assert "temperature" in calls[0].kwargs
    assert "temperature" not in calls[1].kwargs
    assert "temperature" not in calls[2].kwargs


def test_other_bad_requests_are_raised(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    fake_litellm.acompletion.side_effect = _FakeBadRequestError("model not found")

    with pytest.raises(_FakeBadRequestError, match="model not found"):
        _complete(create_ai_client(_make_config()))
    assert fake_litellm.acompletion.await_count == 1


def test_empty_choices_return_empty_text(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    fake_litellm.acompletion.return_value = SimpleNamespace(choices=[])

    assert _complete(create_ai_client(_make_config())) == ""


def test_usage_is_recorded_and_empty_content_is_empty_string(fake_litellm, monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    fake_litellm.acompletion.return_value = _response(None, prompt_tokens=30, completion_tokens=0)
    reset_usage()

    assert _complete(create_ai_client(_make_config())) == ""

    usage = get_usage_snapshot().per_provider["litellm"]
    assert (usage.input_tokens, usage.output_tokens) == (30, 0)
    reset_usage()


def test_missing_package_explains_how_to_install(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", None)

    with pytest.raises(ValueError, match="uv sync --extra litellm"):
        create_ai_client(_make_config())


def test_wizard_allows_litellm_without_api_key(monkeypatch):
    monkeypatch.delenv("LITELLM_API_KEY", raising=False)
    assert wizard._ai_recommendations_available(_make_config(api_key_env="")) is True
    assert wizard._ai_recommendations_available(_make_config()) is False

    monkeypatch.setenv("LITELLM_API_KEY", "sk-test")
    assert wizard._ai_recommendations_available(_make_config()) is True


def test_wizard_asks_for_litellm_proxy_url(monkeypatch):
    answers = iter(["litellm", "anthropic/claude-sonnet-4-5", "", "", "en"])
    prompts = []

    def answer_prompt(prompt, *args, **kwargs):
        prompts.append(prompt)
        return next(answers)

    monkeypatch.setattr(wizard.Prompt, "ask", answer_prompt)
    monkeypatch.setattr(wizard.console, "print", lambda *args, **kwargs: None)

    config = wizard.configure_ai()

    assert config.provider == AIProvider.LITELLM
    assert config.base_url is None
    assert config.api_key_env == ""
    assert any("LiteLLM proxy URL" in prompt for prompt in prompts)


@pytest.mark.parametrize(("api_key_env", "missing"), [("", []), ("LITELLM_API_KEY", ["LITELLM_API_KEY"])])
def test_mcp_preflight_only_requires_a_configured_key(tmp_path, monkeypatch, api_key_env, missing):
    from src.mcp.service import HorizonPipelineService

    monkeypatch.delenv("LITELLM_API_KEY", raising=False)
    monkeypatch.setattr("src.mcp.service.load_environment", lambda _: None)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({
        "ai": {"provider": "litellm", "model": "anthropic/claude-sonnet-4-5", "api_key_env": api_key_env},
        "sources": {},
    }))
    service = HorizonPipelineService(runs_root=tmp_path / "runs")

    result = asyncio.run(service.validate_config(
        horizon_path=str(Path(__file__).resolve().parents[1]),
        config_path=str(config_path),
    ))

    assert result["missing_env"] == missing
