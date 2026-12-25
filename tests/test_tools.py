import asyncio
import time

from src.processing import tools as tools_module


def test_web_search_returns_empty_when_search_times_out(monkeypatch):
    class SlowSearch:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 1

        def text(self, query, max_results):
            time.sleep(0.25)
            return [{"title": "late", "href": "https://example.com", "body": "late"}]

    monkeypatch.setattr(tools_module, "DDGS", SlowSearch)
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "0.1")

    result = asyncio.run(tools_module.WebSearchTool().execute({"query": "slow query"}))

    assert result == []
