"""Built-in tools available to enrichment blocks."""

import asyncio
import json
import logging
import sys
from dataclasses import dataclass
from datetime import timezone
from pathlib import Path
from typing import Any

from ..common.environment import getenv
from ..common.links import http_link
from ..models import ContentItem
from .history import HistorySearchTool

logger = logging.getLogger(__name__)

_ERROR_SENTINEL = "HORIZON_WEB_SEARCH_ERROR: "


@dataclass(frozen=True)
class ToolResult:
    request_id: str
    block_id: str
    tool: str
    results: list[dict[str, str]]


def _positive_float_env(name: str, default: float, *, minimum: float) -> float:
    try:
        value = float(getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, value) if value > 0 else minimum


def _worker_command(query: str, timeout_sec: float) -> list[str]:
    """Build the argv for one search subprocess."""
    worker_file = Path(__file__).with_name("_web_search_worker.py")
    if worker_file.is_file():
        cmd = [sys.executable, "-u", str(worker_file)]
    else:  # pragma: no cover - packaged module
        cmd = [sys.executable, "-m", "src.processing._web_search_worker"]
    cmd += [f"{max(1.0, timeout_sec):.3f}", "3", query]
    return cmd


def _first_stderr_line(stderr_text: str) -> str:
    """Return the first non-empty stderr line, truncated for logging."""
    for line in stderr_text.splitlines():
        if line.strip():
            return line.strip()[:200]
    return ""


def _sentinel_failure(stderr_text: str) -> str:
    """Extract the worker's backend-failure message, ignoring other stderr noise."""
    for line in stderr_text.splitlines():
        if line.startswith(_ERROR_SENTINEL):
            return line[len(_ERROR_SENTINEL):].strip()[:200]
    return ""


async def _reap_child(proc: asyncio.subprocess.Process) -> None:
    """Kill a still-running child process and wait until it is reaped."""
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
    try:
        await asyncio.wait_for(proc.communicate(), timeout=5.0)
    except (asyncio.TimeoutError, ProcessLookupError):
        pass


async def _run_search_subprocess(query: str, timeout_sec: float) -> list[dict[str, str]]:
    """Run a search in a short-lived child process with a hard deadline.

    ``ddgs`` (via its Rust ``primp`` client) can deadlock when initialized from
    several threads of one process, and ``asyncio.to_thread`` cannot cancel a
    thread that is already stuck. A child process can always be killed and
    reaped, so a stuck search never blocks or poisons the main process — neither
    on timeout nor when the surrounding task is cancelled.
    """
    grace = _positive_float_env("HORIZON_WEB_SEARCH_KILL_GRACE", 5.0, minimum=0.1)
    try:
        proc = await asyncio.create_subprocess_exec(
            *_worker_command(query, timeout_sec),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except (OSError, ValueError, UnicodeError) as exc:
        logger.warning("web_search failed to start worker for %r: %s", query, exc)
        return []

    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=timeout_sec + grace
        )
    except asyncio.TimeoutError:
        logger.warning("web_search timed out after %.1fs for %r", timeout_sec, query)
        await _reap_child(proc)
        return []
    except asyncio.CancelledError:
        await asyncio.shield(_reap_child(proc))
        raise

    stderr_text = (stderr or b"").decode("utf-8", "replace")
    if proc.returncode != 0:
        detail = _first_stderr_line(stderr_text)
        logger.warning(
            "web_search worker exited with %s for %r%s",
            proc.returncode,
            query,
            f": {detail}" if detail else "",
        )
        return []
    # Only the worker's sentinel line means a backend failure. Third-party
    # stderr noise (e.g. primp impersonation warnings) must not be reported.
    failure = _sentinel_failure(stderr_text)
    if failure:
        logger.warning("web_search failed for %r: %s", query, failure)
    try:
        found = json.loads((stdout or b"").decode("utf-8", "replace") or "[]")
    except ValueError:
        logger.warning("web_search returned invalid JSON for %r", query)
        return []
    if not isinstance(found, list):
        return []
    return [r for r in found if isinstance(r, dict)]


class WebSearchTool:
    name = "web_search"
    default_timeout_sec = 60.0

    @staticmethod
    def validate_arguments(arguments: dict[str, Any]) -> None:
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("web_search requires a non-empty query")

    async def execute(self, arguments: dict[str, Any]) -> list[dict[str, str]]:
        self.validate_arguments(arguments)
        timeout_sec = _positive_float_env(
            "HORIZON_WEB_SEARCH_TIMEOUT",
            self.default_timeout_sec,
            minimum=0.1,
        )
        raw = await _run_search_subprocess(arguments["query"].strip(), timeout_sec)
        return [
            {
                "title": str(r.get("title", "")),
                "url": str(r.get("href", "")),
                "text": str(r.get("body", "")),
            }
            for r in raw
            if http_link(str(r.get("href", "")))  # defensive: never trust non-absolute links
        ][:3]


class ToolRegistry:
    """Small allowlisted registry for executable profile tools."""

    def __init__(self, summaries_dir: Path | None = None):
        self._tools = {
            WebSearchTool.name: WebSearchTool(),
            HistorySearchTool.name: HistorySearchTool(summaries_dir),
        }

    @property
    def names(self) -> set[str]:
        return set(self._tools)

    def validate_arguments(self, tool: str, arguments: dict[str, Any]) -> None:
        """Raise ValueError if the tool would reject these arguments."""
        self._tools[tool].validate_arguments(arguments)

    async def execute(
        self,
        request_id: str,
        block_id: str,
        tool: str,
        arguments: dict[str, Any],
        current_item: ContentItem | None = None,
    ) -> ToolResult:
        try:
            implementation = self._tools[tool]
        except KeyError as exc:
            raise ValueError(f"Unknown enrichment tool: {tool}") from exc
        if isinstance(implementation, HistorySearchTool) and current_item is not None:
            results = await implementation.execute(
                arguments,
                before=current_item.published_at.astimezone(timezone.utc).date(),
                exclude_url=str(current_item.url),
            )
        else:
            results = await implementation.execute(arguments)
        return ToolResult(
            request_id=request_id,
            block_id=block_id,
            tool=tool,
            results=results,
        )
