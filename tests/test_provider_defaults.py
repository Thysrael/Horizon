"""Offline regression checks for provider defaults."""

from src.models import AI_PROVIDER_DEFAULTS, AIProvider


def test_gemini_default_avoids_retired_1_5_and_2_0_families():
    # https://ai.google.dev/gemini-api/docs/deprecations
    model = AI_PROVIDER_DEFAULTS[AIProvider.GEMINI]["model"]
    assert model.startswith("gemini-")
    assert not model.startswith(("gemini-1.5-", "gemini-2.0-"))
