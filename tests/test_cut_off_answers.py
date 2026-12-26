import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from anthropic.types import Message, TextBlock
from google.genai import types
from openai.types.chat import ChatCompletion

from src.ai.client import create_ai_client
from src.models import AIConfig


def _openai_answer(cut_off):
    return ChatCompletion.model_validate({
        "id": "1", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{
            "index": 0, "finish_reason": "length" if cut_off else "stop",
            "message": {"role": "assistant", "content": '{"score": 8'},
        }],
    })


def _anthropic_answer(cut_off):
    return Message.model_construct(
        content=[TextBlock.model_construct(type="text", text='{"score": 8')],
        stop_reason="max_tokens" if cut_off else "end_turn",
    )


def _gemini_answer(cut_off):
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(parts=[types.Part(text='{"score": 8')]),
        finish_reason="MAX_TOKENS" if cut_off else "STOP",
    )])


@pytest.mark.parametrize("cut_off", [True, False])
@pytest.mark.parametrize("provider, answer, method", [
    ("openai", _openai_answer, "client.chat.completions.create"),
    ("anthropic", _anthropic_answer, "client.messages.create"),
    ("gemini", _gemini_answer, "client.aio.models.generate_content"),
    ("litellm", _openai_answer, "_litellm.acompletion"),
])
def test_answer_cut_off_by_the_token_limit_is_logged(monkeypatch, caplog, provider, answer, method, cut_off):
    monkeypatch.setenv("TEST_KEY", "test-key")
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(BadRequestError=ValueError, acompletion=None))
    client = create_ai_client(AIConfig(provider=provider, model="test-model", api_key_env="TEST_KEY", max_tokens=2048))
    *path, name = method.split(".")
    target = client
    for part in path:
        target = getattr(target, part)
    monkeypatch.setattr(target, name, AsyncMock(return_value=answer(cut_off)))

    assert asyncio.run(client.complete("system", "user")) == '{"score": 8'

    warning = "The answer of test-model was cut off by the token limit. Raise ai.max_tokens (now 2048)"
    assert (warning in caplog.text) is cut_off
