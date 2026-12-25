import asyncio
import threading

from src.processing import tools as tools_module


def test_web_search_returns_empty_before_slow_worker_finishes(monkeypatch):
    worker_started = threading.Event()
    release_worker = threading.Event()
    worker_finished = threading.Event()

    class SlowSearch:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 1

        def text(self, query, max_results):
            worker_started.set()
            release_worker.wait(timeout=5.0)
            worker_finished.set()
            return [{"title": "late", "href": "https://example.com", "body": "late"}]

    monkeypatch.setattr(tools_module, "DDGS", SlowSearch)
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "0.1")

    async def run():
        try:
            result = await tools_module.WebSearchTool().execute({"query": "slow query"})
            assert result == []
            assert worker_started.is_set()
            assert not worker_finished.is_set()
        finally:
            release_worker.set()

    asyncio.run(run())
    assert worker_finished.is_set()


def test_web_search_invalid_timeout_env_uses_default(monkeypatch):
    seen_timeouts = []

    class FastSearch:
        def __init__(self, **kwargs):
            seen_timeouts.append(kwargs["timeout"])

        def text(self, query, max_results):
            return [{"title": "ok", "href": "https://example.com", "body": "ok"}]

    monkeypatch.setattr(tools_module, "DDGS", FastSearch)
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "not-a-number")

    result = asyncio.run(tools_module.WebSearchTool().execute({"query": "fast"}))

    assert seen_timeouts == [int(tools_module.WebSearchTool.default_timeout_sec)]
    assert result == [{"title": "ok", "url": "https://example.com", "text": "ok"}]
