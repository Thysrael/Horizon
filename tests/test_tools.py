"""Offline checks of the web_search subprocess boundary."""

import asyncio
import os
import sys
from unittest.mock import AsyncMock

import pytest

from src.processing import tools
from src.processing.tools import WebSearchTool


@pytest.fixture
def fake_ddgs(tmp_path, monkeypatch):
    """Use the installed worker and real interpreter; replace only the external backend."""
    (tmp_path / "ddgs.py").write_text("""
import sys

class DDGS:
    calls = 0

    def __init__(self, **kwargs):
        pass

    def text(self, query, max_results):
        print("unrelated backend warning", file=sys.stderr)
        if query == "retry" and not DDGS.calls:
            DDGS.calls += 1
            return [{"href": "/redirect"}]
        if query in ("fail", "retry"):
            raise RuntimeError("202 Ratelimit")
        return [
            {"title": "标题：中文测试", "href": "https://example.com/zh", "body": "正文内容"},
            {"href": "/relative"},
        ]
""", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(tmp_path), os.getenv("PYTHONPATH")])))


@pytest.mark.parametrize("encoding", ["utf-8", "gbk", "cp1252"])
def test_worker_preserves_unicode_and_ignores_stderr(fake_ddgs, monkeypatch, caplog, encoding):
    monkeypatch.setenv("PYTHONIOENCODING", encoding)
    results = asyncio.run(WebSearchTool().execute({"query": "中文"}))
    assert results == [{"title": "标题：中文测试", "url": "https://example.com/zh", "text": "正文内容"}]
    assert "web_search failed" not in caplog.text


@pytest.mark.parametrize("query", ["fail", "retry"])
def test_worker_reports_backend_errors(fake_ddgs, caplog, query):
    assert asyncio.run(WebSearchTool().execute({"query": query})) == []
    assert "202 Ratelimit" in caplog.text


@pytest.mark.parametrize("query", ["hello\x00world", "bad\ud800char"])
def test_invalid_query_does_not_escape_execute(fake_ddgs, query):
    result = asyncio.run(WebSearchTool().execute({"query": query}))
    assert isinstance(result, list)
    if "\x00" in query or os.name != "nt":
        assert result == []


@pytest.mark.parametrize("value", ["not-a-number", "inf", "nan"])
def test_invalid_timeout_uses_finite_default(monkeypatch, value):
    run = AsyncMock(return_value=[])
    monkeypatch.setattr(tools, "_run_search_subprocess", run)
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", value)
    asyncio.run(WebSearchTool().execute({"query": "fast"}))
    run.assert_awaited_once_with("fast", WebSearchTool.default_timeout_sec)


@pytest.mark.parametrize("code", ["print('broken')", "raise SystemExit(1)"])
def test_broken_worker_returns_empty(monkeypatch, caplog, code):
    monkeypatch.setattr(tools, "_worker_command", lambda *_: [sys.executable, "-c", code])
    assert asyncio.run(WebSearchTool().execute({"query": "test"})) == []
    assert "web_search" in caplog.text


@pytest.fixture
def stalled_workers(monkeypatch):
    """Keep real child handles so we can verify reaping without platform-specific PID probes."""
    spawn = asyncio.create_subprocess_exec
    children = []
    started = asyncio.Event()

    async def stall(*args, **kwargs):
        child = await spawn(sys.executable, "-c", "import time; time.sleep(60)", **kwargs)
        children.append(child)
        started.set()
        return child

    monkeypatch.setattr(asyncio, "create_subprocess_exec", stall)
    monkeypatch.setenv("HORIZON_WEB_SEARCH_KILL_GRACE", "0.1")
    return children, started


def test_repeated_timeouts_reap_children(monkeypatch, stalled_workers):
    children, _ = stalled_workers
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "0.2")

    async def run():
        for _ in range(3):
            assert await asyncio.wait_for(WebSearchTool().execute({"query": "slow"}), 10) == []
            assert children[-1].returncode is not None

    asyncio.run(run())
    assert len(children) == 3


def test_cancellation_reaps_child(stalled_workers):
    children, started = stalled_workers

    async def run():
        task = asyncio.create_task(WebSearchTool().execute({"query": "cancel me"}))
        await asyncio.wait_for(started.wait(), 5)
        assert children[0].returncode is None
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)
        assert children[0].returncode is not None

    asyncio.run(run())
