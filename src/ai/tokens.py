"""Lightweight token usage tracker shared across AI clients.

This module keeps a simple in-memory counter of tokens used during a single
Horizon run, so the orchestrator can print a summary at the end.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from time import monotonic
from typing import Dict


@dataclass
class ProviderUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class TokenUsageSnapshot:
    total_input_tokens: int
    total_output_tokens: int
    per_provider: Dict[str, ProviderUsage] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        return self.total_input_tokens + self.total_output_tokens


# Child tasks share their run's counters; concurrent pipelines start with separate ones.
_provider_usage: ContextVar[dict[str, ProviderUsage]] = ContextVar("provider_usage")


def _counters() -> dict[str, ProviderUsage]:
    counters = _provider_usage.get(None)
    if counters is None:
        counters = {}
        _provider_usage.set(counters)
    return counters


def record_usage(provider: str, input_tokens: int = 0, output_tokens: int = 0) -> None:
    """Accumulate token usage for a given provider.

    Args:
        provider: Provider identifier, e.g. "openai", "anthropic".
        input_tokens: Prompt / input tokens used.
        output_tokens: Completion / output tokens used.
    """
    if input_tokens <= 0 and output_tokens <= 0:
        return

    usage = _counters().setdefault(provider, ProviderUsage())
    usage.input_tokens += max(0, input_tokens)
    usage.output_tokens += max(0, output_tokens)


def get_usage_snapshot() -> TokenUsageSnapshot:
    """Return a snapshot of accumulated token usage."""
    counters = _counters()
    total_in = sum(u.input_tokens for u in counters.values())
    total_out = sum(u.output_tokens for u in counters.values())
    return TokenUsageSnapshot(
        total_input_tokens=total_in,
        total_output_tokens=total_out,
        per_provider={provider: replace(usage) for provider, usage in counters.items()},
    )


def reset_usage() -> None:
    """Start a new run before spawning any concurrent AI tasks."""
    _provider_usage.set({})


def generation_info(started: float) -> str:
    """Capture one line for all languages before delivery starts."""
    minutes, seconds = divmod(round(monotonic() - started), 60)
    elapsed = f"{minutes}m {seconds}s" if minutes else f"{seconds}s"
    duration = f"⏱\ufe0e {elapsed}"  # Request a monochrome text glyph.
    tokens = get_usage_snapshot().total_tokens
    if not tokens:
        return duration
    count = f"{tokens / 1000:.1f}k" if tokens >= 1000 else str(tokens)
    return f"◈ {count} tokens · {duration}"
