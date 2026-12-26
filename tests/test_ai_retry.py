import asyncio
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from anthropic import BadRequestError as AnthropicBadRequestError
from google.genai.errors import ClientError as GeminiClientError
from openai import APIStatusError

from src.ai.client import ChainedAIClient
from src.ai.enricher import ContentEnricher
from src.ai.errors import AIProviderUnavailableError, should_retry
from src.models import AIConfig


def _status_error(status, message="failed", error_type=APIStatusError):
    request = httpx.Request("POST", "https://example.com/v1")
    return error_type(message, response=httpx.Response(status, request=request), body=None)


def _gemini_error(message):
    return GeminiClientError(400, {"error": {"code": 400, "message": message}})


@pytest.mark.parametrize("error, retry", [
    (_status_error(401, "Incorrect API key provided"), False),
    (_status_error(402, "Insufficient Balance"), False),
    (_status_error(403, "No access to this model"), False),
    (_status_error(404, "Model not found"), False),
    (_status_error(429, "{'code': 'insufficient_quota'}"), False),
    (_status_error(400, "Your credit balance is too low", AnthropicBadRequestError), False),
    (_gemini_error("API key not valid. Please pass a valid API key."), False),
    (_gemini_error("API key expired. Please renew the API key."), False),
    (AIProviderUnavailableError("ChatGPT is not connected."), False),
    (asyncio.CancelledError(), False),
    (_status_error(400, "Failed to generate JSON"), True),
    (_status_error(429, "Too many requests"), True),
    (_status_error(503, "Overloaded"), True),
    (ValueError("classifier did not return an object"), True),
])
def test_only_temporary_errors_are_retried(error, retry):
    assert should_retry(error) is retry


_WRONG_KEY = _status_error(401, "Incorrect API key provided")
_WRONG_GEMINI_KEY = _gemini_error("API key not valid.")
_NO_KEY = ValueError("Missing API key environment variable configured by ai.api_key_env.")
_NO_MODEL = _status_error(404, "Model not found")
_NO_QUOTA = _status_error(429, "{'code': 'insufficient_quota'}")
_OVERLOADED = _status_error(503, "Overloaded")


@pytest.mark.parametrize("errors, retry", [
    ((_WRONG_KEY, _WRONG_KEY), False),
    ((_WRONG_KEY, _NO_QUOTA), False),
    ((_WRONG_KEY, _WRONG_GEMINI_KEY), False),
    ((_WRONG_KEY, _NO_KEY), False),
    ((_WRONG_KEY, _NO_MODEL), False),
    ((_WRONG_KEY, _OVERLOADED), True),
    ((_OVERLOADED, _WRONG_KEY), True),
    ((_OVERLOADED, _NO_QUOTA), True),
    ((_OVERLOADED, _WRONG_GEMINI_KEY), True),
    ((_OVERLOADED, _NO_KEY), True),
    ((_OVERLOADED, _NO_MODEL), True),
    ((_OVERLOADED, _OVERLOADED), True),
    ((_OVERLOADED, AIProviderUnavailableError("ChatGPT is not connected.")), False),
])
def test_failed_chain_is_retried_only_if_a_provider_can_recover(errors, retry):
    configs = [AIConfig(provider="openai", model="m", api_key_env="K") for _ in errors]
    clients = [SimpleNamespace(complete=AsyncMock(side_effect=error)) for error in errors]

    with pytest.raises(Exception, match=re.escape(str(errors[-1]))) as error:
        asyncio.run(ChainedAIClient(configs, clients=clients).complete("system", "user"))

    assert should_retry(error.value) is retry


@pytest.mark.parametrize("status, calls", [(401, 1), (503, 3)])
def test_enrichment_does_not_retry_a_wrong_api_key(monkeypatch, status, calls):
    monkeypatch.setattr(ContentEnricher._complete.retry, "sleep", AsyncMock())
    complete = AsyncMock(side_effect=_status_error(status))

    with pytest.raises(APIStatusError):
        asyncio.run(ContentEnricher._complete(SimpleNamespace(client=SimpleNamespace(complete=complete))))

    assert complete.await_count == calls
