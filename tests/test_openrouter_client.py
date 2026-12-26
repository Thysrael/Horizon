"""Tests for the named OpenRouter AI provider."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.ai.client import (
    ChainedAIClient,
    OpenAIClient,
    _OPENROUTER_ATTRIBUTION_HEADERS,
    _create_chained_client,
    create_ai_client,
)
from src.models import (
    AIConfig,
    AIModelConfig,
    AIModelList,
    AIProvider,
    AI_PROVIDER_DEFAULTS,
)
from src.setup import wizard

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_MODEL = "openai/gpt-4o-mini"
EXTRA_BODY = {"provider": {"order": ["Together"], "allow_fallbacks": False}}


def _make_config(**overrides) -> AIConfig:
    defaults = {
        "provider": AIProvider.OPENROUTER,
        "model": OPENROUTER_MODEL,
        "api_key_env": "OPENROUTER_API_KEY",
        "temperature": 0.3,
        "max_tokens": 4096,
    }
    defaults.update(overrides)
    return AIConfig(**defaults)


def _openai_response(content='{"ok": true}'):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=None,
    )


def _complete_kwargs(client) -> dict:
    create = AsyncMock(return_value=_openai_response())
    client.client.chat.completions.create = create
    asyncio.run(client.complete(system="s", user="u"))
    return create.call_args.kwargs


class TestOpenRouterDefaults:
    def test_provider_enum_value(self):
        assert AIProvider.OPENROUTER.value == "openrouter"

    def test_provider_defaults(self):
        defaults = AI_PROVIDER_DEFAULTS[AIProvider.OPENROUTER]
        assert defaults["model"] == OPENROUTER_MODEL
        assert defaults["api_key_env"] == "OPENROUTER_API_KEY"
        assert defaults["base_url"] == OPENROUTER_BASE_URL

    def test_factory_creates_openai_client(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        client = create_ai_client(_make_config())
        assert isinstance(client, OpenAIClient)
        assert client.provider == "openrouter"
        assert client.model == OPENROUTER_MODEL
        assert str(client.client.base_url).rstrip("/") == OPENROUTER_BASE_URL

    def test_uses_default_base_url_when_config_omits_it(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        client = OpenAIClient(_make_config(base_url=None))
        assert str(client.client.base_url).rstrip("/") == OPENROUTER_BASE_URL

    def test_custom_base_url_override(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        custom = "https://openrouter.example/v1"
        client = OpenAIClient(_make_config(base_url=custom))
        assert str(client.client.base_url).rstrip("/") == custom


class TestOpenRouterHeaders:
    def test_sets_attribution_headers_on_async_openai(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        with patch("src.ai.client.AsyncOpenAI") as mock_cls:
            mock_cls.return_value = MagicMock()
            create_ai_client(_make_config())

        kwargs = mock_cls.call_args.kwargs
        assert kwargs["api_key"] == "test-key"
        assert kwargs["base_url"] == OPENROUTER_BASE_URL
        assert kwargs["default_headers"] == {
            "HTTP-Referer": "https://github.com/Thysrael/Horizon",
            "X-Title": "Horizon",
        }
        assert kwargs["default_headers"] == _OPENROUTER_ATTRIBUTION_HEADERS

    def test_headers_applied_to_sdk_client(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        client = OpenAIClient(_make_config())
        headers = {key.lower(): value for key, value in client.client.default_headers.items()}
        assert headers["http-referer"] == "https://github.com/Thysrael/Horizon"
        assert headers["x-title"] == "Horizon"

    def test_custom_base_url_keeps_attribution_headers(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        with patch("src.ai.client.AsyncOpenAI") as mock_cls:
            mock_cls.return_value = MagicMock()
            OpenAIClient(_make_config(base_url="https://proxy.example/v1"))

        kwargs = mock_cls.call_args.kwargs
        assert kwargs["base_url"] == "https://proxy.example/v1"
        assert kwargs["default_headers"]["HTTP-Referer"] == "https://github.com/Thysrael/Horizon"
        assert kwargs["default_headers"]["X-Title"] == "Horizon"

    @pytest.mark.parametrize(
        "provider, api_key_env",
        [
            (AIProvider.OPENAI, "OPENAI_API_KEY"),
            (AIProvider.DEEPSEEK, "DEEPSEEK_API_KEY"),
            (AIProvider.ATLASCLOUD, "ATLASCLOUD_API_KEY"),
            (AIProvider.ALI, "DASHSCOPE_API_KEY"),
        ],
    )
    def test_other_openai_compatible_providers_do_not_set_openrouter_headers(
        self, monkeypatch, provider, api_key_env
    ):
        monkeypatch.setenv(api_key_env, "test-key")
        with patch("src.ai.client.AsyncOpenAI") as mock_cls:
            mock_cls.return_value = MagicMock()
            create_ai_client(
                AIConfig(provider=provider, model="test-model", api_key_env=api_key_env)
            )

        assert "default_headers" not in mock_cls.call_args.kwargs


class TestOpenRouterApiKey:
    def test_missing_key_mentions_openrouter_env(self, monkeypatch):
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        with pytest.raises(ValueError) as exc:
            OpenAIClient(_make_config())

        message = str(exc.value)
        assert "Missing API key" in message
        assert "OPENROUTER_API_KEY" in message
        assert 'ai.api_key_env to "OPENROUTER_API_KEY"' in message

    def test_rejects_literal_api_key_without_leaking_it(self, monkeypatch):
        literal_key = "sk-or-v1-test1234567890"
        monkeypatch.delenv(literal_key, raising=False)
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

        with pytest.raises(ValueError) as exc:
            OpenAIClient(_make_config(api_key_env=literal_key))

        message = str(exc.value)
        assert literal_key not in message
        assert "api_key_env" in message
        assert "environment variable name" in message
        assert "OPENROUTER_API_KEY" in message


class TestOpenRouterExtraBody:
    def test_sends_extra_body(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        kwargs = _complete_kwargs(OpenAIClient(_make_config(extra_body=EXTRA_BODY)))

        assert kwargs["extra_body"] == EXTRA_BODY
        assert kwargs["response_format"] == {"type": "json_object"}
        assert kwargs["model"] == OPENROUTER_MODEL

    def test_omits_extra_body_by_default(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        kwargs = _complete_kwargs(OpenAIClient(_make_config()))

        assert "extra_body" not in kwargs


class TestOpenRouterFallbackChain:
    def test_provider_chain_uses_openrouter_defaults(self):
        config = AIConfig(
            provider=AIProvider.OPENROUTER,
            model="custom-openrouter-model",
            api_key_env="CUSTOM_OPENROUTER_KEY",
            provider_chain="openrouter,openai",
        )
        chained = _create_chained_client(config)

        assert isinstance(chained, ChainedAIClient)
        openrouter, openai = chained.configs
        assert openrouter.provider == AIProvider.OPENROUTER
        assert openrouter.model == OPENROUTER_MODEL
        assert openrouter.api_key_env == "OPENROUTER_API_KEY"
        assert openrouter.base_url is None
        assert openai.provider == AIProvider.OPENAI
        assert openai.model == AI_PROVIDER_DEFAULTS[AIProvider.OPENAI]["model"]
        assert openai.api_key_env == "OPENAI_API_KEY"
        assert openai.base_url is None

    def test_provider_chain_preserves_primary_base_url_and_extra_body(self):
        config = _make_config(
            provider_chain="openrouter,deepseek",
            base_url="https://openrouter.example/v1",
            extra_body=EXTRA_BODY,
        )
        openrouter, deepseek = _create_chained_client(config).configs

        assert openrouter.base_url == "https://openrouter.example/v1"
        assert openrouter.extra_body == EXTRA_BODY
        assert deepseek.provider == AIProvider.DEEPSEEK
        assert deepseek.base_url == AI_PROVIDER_DEFAULTS[AIProvider.DEEPSEEK]["base_url"]
        assert deepseek.extra_body is None

    def test_openrouter_as_backup_in_provider_chain(self):
        config = AIConfig(
            provider=AIProvider.OPENAI,
            model="gpt-custom",
            api_key_env="OPENAI_API_KEY",
            base_url="https://primary.example/v1",
            extra_body=EXTRA_BODY,
            provider_chain="openai,openrouter",
        )
        openai, openrouter = _create_chained_client(config).configs

        assert openai.base_url == "https://primary.example/v1"
        assert openai.extra_body == EXTRA_BODY
        assert openrouter.provider == AIProvider.OPENROUTER
        assert openrouter.model == OPENROUTER_MODEL
        assert openrouter.api_key_env == "OPENROUTER_API_KEY"
        assert openrouter.base_url == OPENROUTER_BASE_URL
        assert openrouter.extra_body is None

    def test_models_list_builds_chained_client(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
        monkeypatch.setenv("OPENAI_API_KEY", "oa-key")
        config = AIModelList(
            models=[
                AIModelConfig(
                    provider=AIProvider.OPENROUTER,
                    model=OPENROUTER_MODEL,
                    api_key_env="OPENROUTER_API_KEY",
                    extra_body=EXTRA_BODY,
                ),
                AIModelConfig(
                    provider=AIProvider.OPENAI,
                    model="gpt-5.6-sol",
                    api_key_env="OPENAI_API_KEY",
                ),
            ]
        )
        client = create_ai_client(config)

        assert isinstance(client, ChainedAIClient)
        assert [entry.provider for entry in client.configs] == [
            AIProvider.OPENROUTER,
            AIProvider.OPENAI,
        ]
        assert client.configs[0].extra_body == EXTRA_BODY
        assert client.configs[1].extra_body is None

        primary = client._get_client(0)
        assert isinstance(primary, OpenAIClient)
        assert primary.provider == "openrouter"
        headers = {key.lower(): value for key, value in primary.client.default_headers.items()}
        assert headers["http-referer"] == "https://github.com/Thysrael/Horizon"
        assert headers["x-title"] == "Horizon"

        backup = client._get_client(1)
        assert isinstance(backup, OpenAIClient)
        assert backup.provider == "openai"
        backup_headers = {
            key.lower(): value for key, value in backup.client.default_headers.items()
        }
        assert "http-referer" not in backup_headers
        assert "x-title" not in backup_headers

    def test_create_ai_client_uses_provider_chain(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
        monkeypatch.setenv("OPENAI_API_KEY", "oa-key")
        client = create_ai_client(
            _make_config(provider_chain="openrouter,openai")
        )
        assert isinstance(client, ChainedAIClient)
        assert client.configs[0].provider == AIProvider.OPENROUTER
        assert client.configs[1].provider == AIProvider.OPENAI


class TestOpenRouterWizard:
    def test_wizard_lists_openrouter_and_uses_defaults(self, monkeypatch):
        captured = []

        def answer_prompt(prompt, *args, **kwargs):
            captured.append((prompt, kwargs.get("choices"), kwargs.get("default")))
            if prompt == "AI provider":
                return "openrouter"
            if prompt == "Model name":
                return kwargs["default"]
            if "OpenRouter base URL" in prompt:
                return ""
            if prompt == "API key environment variable name":
                return kwargs["default"]
            if prompt.startswith("Output languages"):
                return "en"
            raise AssertionError(f"unexpected prompt: {prompt}")

        monkeypatch.setattr(wizard.Prompt, "ask", answer_prompt)
        monkeypatch.setattr(wizard.console, "print", lambda *args, **kwargs: None)
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

        config = wizard.configure_ai()

        provider_prompt = next(call for call in captured if call[0] == "AI provider")
        assert "openrouter" in provider_prompt[1]
        assert config == AIConfig(
            provider=AIProvider.OPENROUTER,
            model=OPENROUTER_MODEL,
            base_url=None,
            api_key_env="OPENROUTER_API_KEY",
            temperature=0.3,
            max_tokens=8192,
            languages=["en"],
        )
        assert any("OpenRouter base URL" in prompt for prompt, _, _ in captured)

    def test_ai_recommendations_require_openrouter_key(self, monkeypatch):
        config = _make_config()
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        assert wizard._ai_recommendations_available(config) is False

        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        assert wizard._ai_recommendations_available(config) is True
