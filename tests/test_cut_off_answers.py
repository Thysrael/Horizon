import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.genai import types

from src.ai.client import create_ai_client
from src.models import AIConfig


@pytest.mark.parametrize("cut_off", [True, False])
@pytest.mark.parametrize("provider", ["openai", "anthropic", "gemini", "litellm"])
def test_token_limit_warning(monkeypatch, caplog, provider, cut_off):
    monkeypatch.setenv("TEST_KEY", "test-key")
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(BadRequestError=ValueError, acompletion=None))
    client = create_ai_client(AIConfig(provider=provider, model="test-model", api_key_env="TEST_KEY", max_tokens=2048))
    text = '{"score": 8' if cut_off else '{"score": 8}'
    if provider == "anthropic":
        answer = SimpleNamespace(content=[SimpleNamespace(type="text", text=text)],
                                 stop_reason="max_tokens" if cut_off else "end_turn")
        monkeypatch.setattr(client.client.messages, "create", AsyncMock(return_value=answer))
    elif provider == "gemini":
        reason = types.FinishReason.MAX_TOKENS if cut_off else types.FinishReason.STOP
        answer = SimpleNamespace(text=text, candidates=[SimpleNamespace(finish_reason=reason)])
        monkeypatch.setattr(client.client.aio.models, "generate_content", AsyncMock(return_value=answer))
    else:
        choice = SimpleNamespace(finish_reason="length" if cut_off else "stop", message=SimpleNamespace(content=text))
        monkeypatch.setattr(client, "_do_request", AsyncMock(return_value=SimpleNamespace(choices=[choice])))

    assert asyncio.run(client.complete("system", "user")) == text
    assert ("ai.max_tokens" in caplog.text) is cut_off
