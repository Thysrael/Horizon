"""web_search runs in an isolated child process that timeouts and cancellation clean up."""
import asyncio
import os
import sys
from pathlib import Path

import pytest

from src.processing import tools as tools_module
from src.processing.tools import WebSearchTool, _run_search_subprocess


def _child_is_running(pid: int) -> bool:
    if os.name == "posix":
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
    # Windows fallback
    import ctypes

    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        exit_code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
        return bool(ok) and exit_code.value == 259  # STILL_ACTIVE
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _stalled_command(pid_file: Path):
    """Return a _worker_command override that spawns an unkillable-by-SIGTERM sleeper."""
    code = (
        "import os, pathlib, signal, sys, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()), encoding='utf-8')\n"
        "time.sleep(60)\n"
    )
    return lambda query, timeout_sec: [sys.executable, "-c", code]


def test_web_search_returns_empty_after_child_timeout_and_kills_child(monkeypatch, tmp_path):
    pid_file = tmp_path / "slow.pid"
    monkeypatch.setattr(tools_module, "_worker_command", _stalled_command(pid_file))
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "0.2")
    monkeypatch.setenv("HORIZON_WEB_SEARCH_KILL_GRACE", "0.1")

    async def run():
        t0 = asyncio.get_running_loop().time()
        result = await tools_module.WebSearchTool().execute({"query": "slow query"})
        elapsed = asyncio.get_running_loop().time() - t0
        return result, elapsed

    result, elapsed = asyncio.run(run())
    assert result == []
    assert elapsed < 10.0  # Well before the child's 60s sleep
    assert pid_file.exists(), "worker child never started"
    assert not _child_is_running(int(pid_file.read_text(encoding="utf-8").strip()))


def test_web_search_invalid_timeout_env_uses_default(monkeypatch):
    seen_timeouts = []

    async def fake_run(query, timeout_sec):
        seen_timeouts.append(timeout_sec)
        return [{"title": "ok", "href": "https://example.com", "body": "ok"}]

    monkeypatch.setattr(tools_module, "_run_search_subprocess", fake_run)
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "not-a-number")

    result = asyncio.run(tools_module.WebSearchTool().execute({"query": "fast"}))

    assert seen_timeouts == [int(tools_module.WebSearchTool.default_timeout_sec)]
    assert result == [{"title": "ok", "url": "https://example.com", "text": "ok"}]


def _install_fake_ddgs(tmp_path: Path, mode: str) -> Path:
    """Create a stub ddgs package directory for real child-process tests."""
    pkg = tmp_path / mode
    pkg.mkdir()
    if mode in ("ok", "noise"):
        noise = (
            "        import sys\n"
            "        print(\"Impersonate 'safari_16' does not exist, using 'random'\", file=sys.stderr, flush=True)\n"
            if mode == "noise"
            else ""
        )
        body = (
            "class DDGS:\n"
            "    def __init__(self, **kwargs):\n"
            f"{noise}"
            "        pass\n"
            "    def text(self, query, max_results):\n"
            "        return [{'title': '标题：中文测试', 'href': 'https://example.com/zh', 'body': '正文内容'},"
            " {'title': 'rel', 'href': '/relative', 'body': 'skip'}]\n"
        )
    else:
        body = (
            "class DDGS:\n"
            "    def __init__(self, **kwargs): pass\n"
            "    def text(self, query, max_results):\n"
            "        raise RuntimeError('202 Ratelimit')\n"
        )
    (pkg / "ddgs.py").write_text(body, encoding="utf-8")
    return pkg


def _prepend_pythonpath(monkeypatch, directory: Path) -> None:
    old = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{directory}{os.pathsep}{old}" if old else str(directory))


def test_web_search_real_worker_and_builder_returns_non_ascii(monkeypatch, tmp_path) -> None:
    """Real _worker_command + real worker script: non-ASCII results come back intact."""
    _prepend_pythonpath(monkeypatch, _install_fake_ddgs(tmp_path, "ok"))

    result = asyncio.run(WebSearchTool().execute({"query": "中文"}))
    assert result == [{"title": "标题：中文测试", "url": "https://example.com/zh", "text": "正文内容"}]


def test_web_search_real_worker_logs_backend_error_and_returns_empty(monkeypatch, tmp_path, caplog) -> None:
    """When ddgs raises inside the real worker, parent logs a short warning and returns []."""
    import logging
    _prepend_pythonpath(monkeypatch, _install_fake_ddgs(tmp_path, "fail"))
    monkeypatch.setenv("PYTHONIOENCODING", "gbk")

    with caplog.at_level(logging.WARNING, logger="src.processing.tools"):
        result = asyncio.run(WebSearchTool().execute({"query": "test"}))
    assert result == []
    assert any("202 Ratelimit" in rec.getMessage() for rec in caplog.records), (
        [rec.getMessage() for rec in caplog.records]
    )


def test_web_search_benign_stderr_noise_is_not_reported_as_failure(monkeypatch, tmp_path, caplog) -> None:
    """primp writes impersonation warnings to stderr on every run; a successful
    search must return results and must NOT log a web_search failure."""
    import logging
    _prepend_pythonpath(monkeypatch, _install_fake_ddgs(tmp_path, "noise"))

    with caplog.at_level(logging.WARNING, logger="src.processing.tools"):
        result = asyncio.run(WebSearchTool().execute({"query": "hello"}))
    assert [r["url"] for r in result] == ["https://example.com/zh"]
    assert not any("web_search failed" in rec.getMessage() for rec in caplog.records), (
        [rec.getMessage() for rec in caplog.records]
    )


def test_web_search_survives_non_utf8_stdout(monkeypatch, tmp_path) -> None:
    """With PYTHONIOENCODING=gbk/cp1252 in the child, non-ASCII titles still decode cleanly."""
    _prepend_pythonpath(monkeypatch, _install_fake_ddgs(tmp_path, "ok"))
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")

    result = asyncio.run(WebSearchTool().execute({"query": "q"}))
    assert result[0]["title"] == "标题：中文测试"


@pytest.mark.parametrize("bad_query", ["hello\x00world", "bad\ud800char"])
def test_web_search_handles_invalid_subprocess_query(monkeypatch, tmp_path, bad_query) -> None:
    """Null bytes or lone surrogates in a model query must not escape execute().

    The real ``_worker_command`` is used so the invalid argv reaches
    ``create_subprocess_exec``; a stub ``ddgs`` on PYTHONPATH keeps the test
    offline in case a platform accepts the argv and really starts the worker.

    POSIX ``execve`` rejects both characters; Windows ``CreateProcessW`` only
    rejects embedded null bytes, so a lone surrogate may still produce results
    there. The contract is therefore "never raises", not "always empty".
    """
    _prepend_pythonpath(monkeypatch, _install_fake_ddgs(tmp_path, "ok"))
    result = asyncio.run(WebSearchTool().execute({"query": bad_query}))
    assert isinstance(result, list)
    if "\x00" in bad_query or os.name != "nt":
        assert result == []


def test_repeated_timeouts_kill_children_and_reap_them(monkeypatch, tmp_path) -> None:
    """Repeated stalls must not accumulate running child processes."""
    monkeypatch.setenv("HORIZON_WEB_SEARCH_KILL_GRACE", "0.1")
    pids_file = tmp_path / "pids.txt"
    code = (
        "import os, signal, sys, time\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"open({str(pids_file)!r}, 'a', encoding='utf-8').write(str(os.getpid()) + '\\n')\n"
        "time.sleep(60)\n"
    )
    monkeypatch.setattr(
        tools_module, "_worker_command", lambda q, t: [sys.executable, "-c", code]
    )

    async def run():
        results = []
        for i in range(3):
            results.append(await _run_search_subprocess(f"query {i}", 0.2))
        return results

    results = asyncio.run(run())
    assert results == [[], [], []]

    pids = [int(x) for x in pids_file.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(pids) == 3
    for pid in pids:
        assert not _child_is_running(pid), f"child {pid} was not reaped after timeout"


def test_cancellation_kills_child_and_leaves_no_orphan(monkeypatch, tmp_path) -> None:
    pid_file = tmp_path / "cancelled.pid"
    monkeypatch.setattr(tools_module, "_worker_command", _stalled_command(pid_file))
    monkeypatch.setenv("HORIZON_WEB_SEARCH_KILL_GRACE", "0.1")
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "60")

    async def run():
        task = asyncio.create_task(WebSearchTool().execute({"query": "cancel me"}))
        for _ in range(100):
            if pid_file.exists() and pid_file.read_text(encoding="utf-8").strip():
                break
            await asyncio.sleep(0.02)
        assert pid_file.exists(), "child never started"
        pid = int(pid_file.read_text(encoding="utf-8").strip())
        assert _child_is_running(pid)

        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=10.0)
        return pid

    pid = asyncio.run(run())
    assert not _child_is_running(pid), f"cancelled child {pid} still running"
