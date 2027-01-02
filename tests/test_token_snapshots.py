import asyncio

from src.ai.tokens import generation_info, get_usage_snapshot, record_usage, reset_usage


def test_generation_info_counts_child_tasks_but_not_parallel_runs(monkeypatch):
    monkeypatch.setattr("src.ai.tokens.monotonic", lambda: 156)

    async def complete(count):
        record_usage("model", count)

    async def run(count):
        reset_usage()
        await asyncio.gather(complete(count), complete(count))
        return generation_info(0)

    async def both():
        return await asyncio.gather(run(63400), run(0))

    assert asyncio.run(both()) == ["◈ 126.8k tokens · ⏱\ufe0e 2m 36s", "⏱\ufe0e 2m 36s"]


def test_usage_snapshot_stays_consistent_after_more_requests():
    reset_usage()
    try:
        record_usage("openai", 10, 2)
        old = get_usage_snapshot()
        record_usage("openai", 20, 3)
        assert old.total_tokens == 12
        assert old.per_provider["openai"].total == 12
        assert get_usage_snapshot().per_provider["openai"].total == 35
    finally:
        reset_usage()


def test_mutating_snapshot_does_not_change_usage_accounting():
    reset_usage()
    try:
        record_usage("openai", 10, 2)
        snapshot = get_usage_snapshot()
        snapshot.per_provider["openai"].input_tokens = 999
        assert get_usage_snapshot().total_input_tokens == 10
    finally:
        reset_usage()
