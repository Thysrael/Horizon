"""Offline regression checks for provider defaults."""

import json
from pathlib import Path

from src.models import AI_PROVIDER_DEFAULTS, AIProvider


def test_openai_example_matches_supported_default():
    # https://developers.openai.com/api/docs/deprecations
    model = AI_PROVIDER_DEFAULTS[AIProvider.OPENAI]["model"]
    assert model != "gpt-4"
    example = Path(__file__).resolve().parents[1] / "data/config.example.json"
    ai = json.loads(example.read_text(encoding="utf-8"))["ai"]
    assert ai["provider"] == "openai"
    assert ai["model"] == model


def test_gemini_default_avoids_retired_1_5_and_2_0_families():
    # https://ai.google.dev/gemini-api/docs/deprecations
    model = AI_PROVIDER_DEFAULTS[AIProvider.GEMINI]["model"]
    assert model.startswith("gemini-")
    assert not model.startswith(("gemini-1.5-", "gemini-2.0-"))


def test_openrouter_defaults():
    defaults = AI_PROVIDER_DEFAULTS[AIProvider.OPENROUTER]
    assert AIProvider.OPENROUTER.value == "openrouter"
    assert defaults["model"] == "openai/gpt-4o-mini"
    assert defaults["api_key_env"] == "OPENROUTER_API_KEY"
    assert defaults["base_url"] == "https://openrouter.ai/api/v1"
