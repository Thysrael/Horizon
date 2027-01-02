"""Tests for ChainedAIClient fallback logic."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from anthropic import APIConnectionError as AnthropicConnectionError
from aiohttp import ClientResponseError, ServerDisconnectedError
from anthropic import APIStatusError as AnthropicStatusError
from google.genai.errors import ServerError as GeminiServerError
from openai import APIConnectionError as OpenAIConnectionError
from openai import APIStatusError as OpenAIStatusError

from src.ai.client import ChainedAIClient, GeminiClient, _create_chained_client, _OpenAIChatClient, create_ai_client
from src.models import AIConfig, AIProvider, AI_PROVIDER_DEFAULTS, Config


class _DummyClient:
    """Mock AI client for testing."""

    def __init__(self, result=None, exc=None):
        self.result = result
        self.exc = exc
        self.calls = []

    async def complete(self, system, user, temperature=None, max_tokens=None):
        self.calls.append((system, user, temperature, max_tokens))
        if self.exc:
            raise self.exc
        return self.result


class _MockFactory:
    """Factory that returns pre-built dummy clients in order."""

    def __init__(self, *clients):
        self.clients = list(clients)
        self.calls = []
        self.idx = 0

    def __call__(self, cfg):
        self.calls.append(cfg)
        client = self.clients[self.idx]
        self.idx += 1
        return client


def _make_config(provider: AIProvider, model: str = "m", api_key_env: str = "K") -> AIConfig:
    return AIConfig(
        provider=provider,
        model=model,
        api_key_env=api_key_env,
    )


def test_explicit_models_preserve_order_and_isolate_settings(monkeypatch):
    models = [
        dict(provider="deepseek", model="deepseek-v4-flash", api_key_env="FIRST"),
        dict(provider="openai", model="gpt-5-mini", api_key_env="SECOND"),
        dict(
            provider="openai", model="qwen3.5", api_key_env="THIRD",
            base_url="https://example.com/v1", extra_body={"top_k": 10},
        ),
    ]
    config = Config.model_validate({
        "ai": {"models": models, "temperature": 0.1, "languages": ["zh"]},
        "sources": {},
    })
    restored = Config.model_validate_json(config.model_dump_json())
    attempts = []

    def factory(cfg):
        attempts.append(cfg)
        return _DummyClient(result="ok" if cfg.api_key_env == "THIRD" else "")

    monkeypatch.setattr("src.ai.client._create_single_client", factory)
    client = create_ai_client(restored.ai)
    assert not attempts
    assert asyncio.run(client.complete("sys", "usr")) == "ok"
    for cfg, expected in zip(attempts, models, strict=True):
        assert cfg.model_dump(mode="json", include=set(expected)) == expected
        assert cfg.temperature == 0.1 and cfg.languages == ["zh"]
    assert attempts[1].base_url is None and attempts[1].extra_body is None


def test_explicit_models_reject_empty_and_ambiguous_configs():
    entry = dict(provider="openai", model="custom", api_key_env="KEY")
    for ai in (
        {"models": []},
        {"models": [dict(entry, model=" ")]},
        {"models": [entry], **entry},
        {"models": [entry], "provider_chain": "openai,ollama"},
    ):
        with pytest.raises(ValueError):
            Config.model_validate({"ai": ai, "sources": {}})


def test_success_on_first_provider():
    """When first provider succeeds, no fallback occurs."""
    cfg1 = _make_config(AIProvider.OPENAI)
    cfg2 = _make_config(AIProvider.OLLAMA)
    client1 = _DummyClient(result="ok")
    client2 = _DummyClient(result="also ok")

    chained = ChainedAIClient([cfg1, cfg2], clients=[client1, client2])
    result = asyncio.run(chained.complete("sys", "usr"))

    assert result == "ok"
    assert len(client1.calls) == 1
    assert len(client2.calls) == 0


def test_fallback_on_empty_chat_choices():
    primary = _make_config(AIProvider.OPENAI)
    backup = _make_config(AIProvider.OLLAMA)
    sdk = AsyncMock()
    sdk.chat.completions.create.return_value = SimpleNamespace(choices=[])
    fallback = _DummyClient(result="fallback ok")
    chained = ChainedAIClient(
        [primary, backup], clients=[_OpenAIChatClient(primary, sdk), fallback]
    )

    assert asyncio.run(chained.complete("sys", "usr")) == "fallback ok"
    sdk.chat.completions.create.assert_awaited_once()
    assert fallback.calls == [("sys", "usr", None, None)]


@pytest.mark.parametrize(
    "result, error, backup_provider",
    [
        pytest.param("   ", None, AIProvider.OLLAMA, id="blank"),
        pytest.param(None, Exception("429 rate limit exceeded"), AIProvider.OLLAMA, id="rate-limit"),
        pytest.param(None, Exception("403 quota exceeded"), AIProvider.GEMINI, id="quota"),
    ],
)
def test_fallback_on_unavailable_provider(result, error, backup_provider):
    primary = _DummyClient(result=result, exc=error)
    backup = _DummyClient(result="fallback ok")
    configs = [_make_config(AIProvider.OPENAI), _make_config(backup_provider)]
    chained = ChainedAIClient(configs, clients=[primary, backup])

    assert asyncio.run(chained.complete("sys", "usr")) == "fallback ok"
    assert primary.calls == backup.calls == [("sys", "usr", None, None)]


def _connection_errors():
    request = httpx.Request("POST", "https://example.com/v1/chat/completions")
    return [
        OpenAIConnectionError(request=request),
        AnthropicConnectionError(request=request),
        httpx.ConnectError("connection refused", request=request),
        ServerDisconnectedError(),
    ]


@pytest.mark.parametrize("base_url, expected", [
    (" https://proxy.example/gemini ", "https://proxy.example/gemini"), (" ", None), (None, None),
])
def test_gemini_uses_the_configured_base_url(monkeypatch, base_url, expected):
    monkeypatch.setenv("K", "key")
    with patch("google.genai.Client") as sdk:
        GeminiClient(AIConfig(provider="gemini", model="m", api_key_env="K", base_url=base_url))
    assert sdk.call_args.kwargs["http_options"].base_url == expected


def test_gemini_request_has_a_time_limit(monkeypatch):
    monkeypatch.setenv("K", "key")
    monkeypatch.setattr("src.ai.client._GEMINI_TIMEOUT_SECONDS", 0.01)
    client = GeminiClient(_make_config(AIProvider.GEMINI))
    monkeypatch.setattr(client.client.aio.models, "generate_content", lambda **kwargs: asyncio.sleep(5))

    with pytest.raises(httpx.ReadTimeout, match="Gemini did not answer within 0.01 seconds"):
        asyncio.run(client.complete("sys", "usr"))
    chained = ChainedAIClient([client.config] * 2, clients=[client, _DummyClient(result="fallback ok")])
    assert asyncio.run(chained.complete("sys", "usr")) == "fallback ok"


def _status_error(error_type, status, message):
    request = httpx.Request("POST", "https://example.com/v1")
    return error_type(message, response=httpx.Response(status, request=request), body=None)


@pytest.mark.parametrize(
    "error",
    [
        *_connection_errors(),
        # DeepSeek's answer when the account has no balance left.
        _status_error(OpenAIStatusError, 402, "Insufficient Balance"),
        _status_error(OpenAIStatusError, 500, "Internal Server Error"),
        _status_error(OpenAIStatusError, 504, "Gateway Timeout"),
        _status_error(AnthropicStatusError, 529, "Overloaded"),
        GeminiServerError(500, {"error": {"code": 500, "status": "INTERNAL"}}),
    ],
    ids=["openai-connect", "anthropic-connect", "httpx-connect", "aiohttp-disconnect",
         "openai-402", "openai-500", "openai-504", "anthropic-529", "gemini-500"],
)
def test_fallback_on_transport_billing_and_server_errors(error):
    configs = [_make_config(AIProvider.DEEPSEEK), _make_config(AIProvider.OPENAI)]
    primary = _DummyClient(exc=error)
    backup = _DummyClient(result="fallback ok")

    chained = ChainedAIClient(configs, clients=[primary, backup])

    assert asyncio.run(chained.complete("sys", "usr")) == "fallback ok"
    assert primary.calls == backup.calls == [("sys", "usr", None, None)]


@pytest.mark.parametrize(
    "status, message",
    [
        (400, "Bad request"),
        # The status decides, although "exceeded" in the text means quota elsewhere.
        (400, "context_length_exceeded: maximum context length is 65536 tokens"),
        (404, "Model not found"),
        (422, "Invalid parameters"),
        (600, "Not an HTTP status"),
    ],
)
def test_no_fallback_on_request_errors(status, message):
    configs = [_make_config(AIProvider.DEEPSEEK), _make_config(AIProvider.OPENAI)]
    primary = _DummyClient(exc=_status_error(OpenAIStatusError, status, message))
    backup = _DummyClient(result="fallback ok")

    chained = ChainedAIClient(configs, clients=[primary, backup])

    with pytest.raises(OpenAIStatusError):
        asyncio.run(chained.complete("sys", "usr"))
    assert backup.calls == []


def test_all_providers_fail():
    """When all providers fail, raise RuntimeError."""
    cfg1 = _make_config(AIProvider.OPENAI)
    cfg2 = _make_config(AIProvider.OLLAMA)
    client1 = _DummyClient(exc=Exception("429 rate limit"))
    client2 = _DummyClient(exc=Exception("503 service unavailable"))

    chained = ChainedAIClient([cfg1, cfg2], clients=[client1, client2])
    with pytest.raises(RuntimeError, match="All providers failed"):
        asyncio.run(chained.complete("sys", "usr"))


def test_fallback_diagnostics_omit_provider_error_bodies(caplog):
    marker_primary = "fake_marker_0"
    marker_backup = "fake_marker_1"
    primary = _DummyClient(exc=_status_error(OpenAIStatusError, 429, f"rate limited {marker_primary}"))
    backup = _DummyClient(result="fallback ok")
    chained = ChainedAIClient(
        [_make_config(AIProvider.OPENAI), _make_config(AIProvider.OLLAMA)],
        clients=[primary, backup],
    )

    with caplog.at_level("WARNING", logger="src.ai.client"):
        assert asyncio.run(chained.complete("sys", "usr")) == "fallback ok"

    assert primary.calls == backup.calls == [("sys", "usr", None, None)]
    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert "openai" in log_text and "ollama" in log_text
    assert "429" in log_text
    assert marker_primary not in log_text
    assert marker_backup not in log_text


def test_exhausted_chain_omits_provider_error_bodies(caplog):
    marker_primary = "fake_marker_0"
    marker_backup = "fake_marker_1"
    primary = _DummyClient(exc=_status_error(OpenAIStatusError, 429, f"rate limited {marker_primary}"))
    backup = _DummyClient(exc=_status_error(OpenAIStatusError, 429, f"rate limited {marker_backup}"))
    chained = ChainedAIClient(
        [_make_config(AIProvider.OPENAI), _make_config(AIProvider.OLLAMA)],
        clients=[primary, backup],
    )

    with caplog.at_level("WARNING", logger="src.ai.client"):
        with pytest.raises(RuntimeError, match="All providers failed") as caught:
            asyncio.run(chained.complete("sys", "usr"))

    message = str(caught.value)
    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert primary.calls == backup.calls == [("sys", "usr", None, None)]
    assert "429" in message
    assert marker_primary not in message and marker_backup not in message
    assert marker_primary not in log_text and marker_backup not in log_text
    assert caught.value.__cause__ is None


def test_non_retryable_error_keeps_typed_exception():
    primary = _DummyClient(exc=_status_error(OpenAIStatusError, 400, "bad request fake_marker_400"))
    backup = _DummyClient(result="fallback ok")
    chained = ChainedAIClient(
        [_make_config(AIProvider.OPENAI), _make_config(AIProvider.OLLAMA)],
        clients=[primary, backup],
    )

    with pytest.raises(OpenAIStatusError, match="fake_marker_400"):
        asyncio.run(chained.complete("sys", "usr"))
    assert backup.calls == []


def test_cancellation_during_primary_does_not_call_backup():
    started = asyncio.Event()

    class SlowPrimary(_DummyClient):
        async def complete(self, system, user, temperature=None, max_tokens=None):
            self.calls.append((system, user, temperature, max_tokens))
            started.set()
            await asyncio.sleep(1)
            return "primary"

    primary = SlowPrimary()
    backup = _DummyClient(result="fallback ok")
    chained = ChainedAIClient(
        [_make_config(AIProvider.OPENAI), _make_config(AIProvider.OLLAMA)],
        clients=[primary, backup],
    )

    async def run():
        task = asyncio.create_task(chained.complete("sys", "usr"))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert len(primary.calls) == 1
    assert backup.calls == []


def test_cancellation_during_fallback_stops_the_backup():
    backup_started = asyncio.Event()

    class SlowBackup(_DummyClient):
        async def complete(self, system, user, temperature=None, max_tokens=None):
            self.calls.append((system, user, temperature, max_tokens))
            backup_started.set()
            await asyncio.sleep(1)
            return "fallback ok"

    primary = _DummyClient(exc=_status_error(OpenAIStatusError, 429, "rate limited"))
    backup = SlowBackup()
    chained = ChainedAIClient(
        [_make_config(AIProvider.OPENAI), _make_config(AIProvider.OLLAMA)],
        clients=[primary, backup],
    )

    async def run():
        task = asyncio.create_task(chained.complete("sys", "usr"))
        await backup_started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert len(primary.calls) == 1
    assert len(backup.calls) == 1


def test_no_fallback_on_unexpected_error():
    """Non-retryable errors should not trigger fallback."""
    cfg1 = _make_config(AIProvider.OPENAI)
    cfg2 = _make_config(AIProvider.OLLAMA)
    client1 = _DummyClient(exc=ValueError("Invalid JSON schema"))
    client2 = _DummyClient(result="fallback ok")

    chained = ChainedAIClient([cfg1, cfg2], clients=[client1, client2])
    with pytest.raises(ValueError, match="Invalid JSON schema"):
        asyncio.run(chained.complete("sys", "usr"))

    assert len(client2.calls) == 0


def test_should_fallback_detects_retryable_errors():
    """_should_fallback correctly identifies retryable errors."""
    bad_request = ClientResponseError(None, (), status=400, message="invalid input")
    assert not ChainedAIClient._should_fallback(bad_request)
    assert ChainedAIClient._should_fallback(Exception("429 rate limit")) is True
    assert ChainedAIClient._should_fallback(Exception("401 unauthorized")) is True
    assert ChainedAIClient._should_fallback(Exception("403 forbidden")) is True
    assert ChainedAIClient._should_fallback(Exception("quota exceeded")) is True
    assert ChainedAIClient._should_fallback(Exception("502 bad gateway")) is True
    assert ChainedAIClient._should_fallback(Exception("503 service unavailable")) is True
    assert ChainedAIClient._should_fallback(Exception("Empty response from provider")) is True
    assert ChainedAIClient._should_fallback(Exception("some random error")) is False
    assert ChainedAIClient._should_fallback(Exception("Unexpected column 14290")) is False
    assert ChainedAIClient._should_fallback(Exception("unsupported model v1401")) is False


def test_embedded_status_digits_do_not_trigger_provider_fallback():
    cfg1 = _make_config(AIProvider.OPENAI)
    cfg2 = _make_config(AIProvider.OLLAMA)
    client1 = _DummyClient(exc=Exception("Unexpected column 14290"))
    client2 = _DummyClient(result="fallback ok")
    chained = ChainedAIClient([cfg1, cfg2], clients=[client1, client2])
    with pytest.raises(Exception, match="Unexpected column 14290"):
        asyncio.run(chained.complete("sys", "usr"))
    assert client2.calls == []


def test_lazy_initialization():
    """Downstream clients are not instantiated when the first provider succeeds."""
    cfg1 = _make_config(AIProvider.OPENAI)
    cfg2 = _make_config(AIProvider.OLLAMA)
    client1 = _DummyClient(result="ok")
    client2 = _DummyClient(result="also ok")

    factory = _MockFactory(client1, client2)
    chained = ChainedAIClient([cfg1, cfg2], client_factory=factory)
    result = asyncio.run(chained.complete("sys", "usr"))

    assert result == "ok"
    assert len(factory.calls) == 1
    assert factory.calls[0].provider == AIProvider.OPENAI


def test_create_chained_client_parses_chain():
    """_create_chained_client correctly parses provider chain string."""
    config = AIConfig(
        provider=AIProvider.OPENAI,
        model="m1",
        api_key_env="K1",
        provider_chain="openai,ollama",
    )
    chained = _create_chained_client(config)
    assert len(chained.configs) == 2
    assert chained.configs[0].provider == AIProvider.OPENAI
    assert chained.configs[1].provider == AIProvider.OLLAMA
    assert chained.configs[1].model == "llama3.1"
    assert chained.configs[1].api_key_env == ""


def test_create_chained_client_uses_provider_defaults_without_leaking_base_url():
    """Every heterogeneous entry gets its own connection defaults."""
    # ChatGPT requires a model selected from its account-specific catalog.
    providers = [provider for provider in AIProvider if provider != AIProvider.OPENAI_CHATGPT]
    config = AIConfig(
        provider=AIProvider.OPENAI,
        provider_chain=",".join(provider.value for provider in providers),
        model="custom-primary-model",
        api_key_env="CUSTOM_PRIMARY_API_KEY",
        base_url="https://primary.example/v1",
        temperature=0.17,
        max_tokens=1234,
        throttle_sec=0.75,
        analysis_concurrency=3,
        enrichment_concurrency=5,
        languages=["en", "zh-CN"],
    )

    chained = _create_chained_client(config)

    assert [entry.provider for entry in chained.configs] == providers
    for entry in chained.configs:
        defaults = AI_PROVIDER_DEFAULTS[entry.provider]
        assert entry.model == defaults["model"]
        assert entry.api_key_env == defaults["api_key_env"]
        expected_base_url = (
            config.base_url
            if entry.provider == config.provider
            else defaults["base_url"]
        )
        assert entry.base_url == expected_base_url
        assert entry.temperature == config.temperature
        assert entry.max_tokens == config.max_tokens
        assert entry.throttle_sec == config.throttle_sec
        assert entry.analysis_concurrency == config.analysis_concurrency
        assert entry.enrichment_concurrency == config.enrichment_concurrency
        assert entry.languages == config.languages


def test_create_chained_client_preserves_custom_azure_and_common_settings():
    config = AIConfig(
        provider=AIProvider.AZURE,
        provider_chain="azure,openai",
        model="custom-deployment",
        api_key_env="CUSTOM_AZURE_API_KEY",
        base_url="https://unused-azure-base.example",
        azure_endpoint_env="CUSTOM_AZURE_ENDPOINT",
        api_version="2025-01-01-preview",
        temperature=0.42,
        max_tokens=2048,
        throttle_sec=1.25,
        analysis_concurrency=4,
        enrichment_concurrency=6,
        languages=["ja", "en-US"],
    )

    azure, openai = _create_chained_client(config).configs

    assert azure.azure_endpoint_env == "CUSTOM_AZURE_ENDPOINT"
    assert azure.api_version == "2025-01-01-preview"
    assert openai.azure_endpoint_env is None
    assert openai.api_version is None
    for entry in (azure, openai):
        assert entry.temperature == 0.42
        assert entry.max_tokens == 2048
        assert entry.throttle_sec == 1.25
        assert entry.analysis_concurrency == 4
        assert entry.enrichment_concurrency == 6
        assert entry.languages == ["ja", "en-US"]


def test_create_chained_client_applies_azure_connection_defaults():
    config = AIConfig(
        provider=AIProvider.OPENAI,
        provider_chain="openai,azure",
        model="m1",
        api_key_env="K1",
    )

    azure = _create_chained_client(config).configs[1]

    assert azure.azure_endpoint_env == "AZURE_OPENAI_ENDPOINT"
    assert azure.api_version == "2024-10-21"


def test_create_chained_client_rejects_unknown_provider():
    """_create_chained_client rejects unknown providers in chain."""
    config = AIConfig(
        provider=AIProvider.OPENAI,
        model="m1",
        api_key_env="K1",
        provider_chain="openai,unknownprovider",
    )
    with pytest.raises(ValueError, match="Unsupported AI provider in chain"):
        _create_chained_client(config)


def test_pipeline_preserves_batch_settings_with_provider_chain(tmp_path, monkeypatch):
    from pathlib import Path
    from src.ai.enricher import ContentEnricher
    from src.models import Config, ContentItem, SourceType
    from src.orchestrator import HorizonOrchestrator
    from src.processing import ProfileRegistry
    from src.storage.manager import StorageManager

    config = Config.model_validate({
        "ai": {
            "provider": "openai", "model": "test", "api_key_env": "UNUSED_KEY",
            "provider_chain": "openai,ollama", "analysis_concurrency": 3,
            "enrichment_concurrency": 2, "throttle_sec": 1.25,
        },
        "sources": {},
    })
    profiles = ProfileRegistry.load(Path(__file__).resolve().parents[1] / "profiles", "tech-news")
    orchestrator = HorizonOrchestrator(config, StorageManager(str(tmp_path)), profiles=profiles)
    items = [ContentItem(
        id=f"rss:test:{i}", source_type=SourceType.RSS, title=f"Story {i}", profile="tech-news",
        url=f"https://example.com/{i}", published_at=datetime.now(timezone.utc),
    ) for i in range(5)]
    active = {"analysis": 0, "enrichment": 0}
    peak = dict(active)
    delays = []
    sleep = asyncio.sleep

    async def record_sleep(delay):
        if delay:
            delays.append(delay)
        await sleep(0)

    async def process(stage, client):
        assert isinstance(client, ChainedAIClient)
        active[stage] += 1
        peak[stage] = max(peak[stage], active[stage])
        await sleep(0)
        active[stage] -= 1

    async def analyze(self, **kwargs):
        await process("analysis", self)
        return '{"score": 8, "reason": "test", "summary": "test"}'

    async def enrich(self, item):
        await process("enrichment", self.client)

    monkeypatch.setattr(asyncio, "sleep", record_sleep)
    monkeypatch.setattr(ChainedAIClient, "complete", analyze)
    monkeypatch.setattr(ContentEnricher, "_enrich_item", enrich)
    asyncio.run(orchestrator.analyze_items(items))
    enriched = asyncio.run(orchestrator.enrich_items(items))

    assert peak == {"analysis": 3, "enrichment": 2}
    assert delays == [1.25] * 4
    assert enriched.succeeded_count == 5
