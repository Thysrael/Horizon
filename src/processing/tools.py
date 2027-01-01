"""Built-in tools available to enrichment blocks."""

import asyncio
import json
import logging
import math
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

@dataclass(frozen=True)
class ToolResult:
    request_id: str
    block_id: str
    tool: str
    results: list[dict[str, str]]


def _timeout_env(name: str, default: float) -> float:
    try:
        value = float(getenv(name, str(default)))
    except ValueError:
        return default
    return max(0.1, value) if math.isfinite(value) else default


def _worker_command(query: str, timeout_sec: float) -> list[str]:
    return [sys.executable, "-m", "src.processing._web_search_worker", str(timeout_sec), query]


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
    """Keep stuck DDGS threads out of the main process, including during shutdown."""
    grace = _timeout_env("HORIZON_WEB_SEARCH_KILL_GRACE", 5.0)
    try:
        proc = await asyncio.create_subprocess_exec(
            *_worker_command(query, timeout_sec),
            # Resolve the module from this installation, not the caller's workspace.
            cwd=Path(__file__).resolve().parents[2],
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except (OSError, ValueError) as exc:
        logger.warning("web_search failed to start worker for %r: %s", query, exc)
        return []

    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=timeout_sec + grace
        )
    except asyncio.TimeoutError:
        logger.warning("web_search timed out after %.1fs for %r", timeout_sec + grace, query)
        return []
    finally:
        if proc.returncode is None:
            await asyncio.shield(_reap_child(proc))

    if proc.returncode != 0:
        detail = stderr.decode("utf-8", "replace").strip()[-200:]
        logger.warning("web_search worker exited with %s for %r: %s", proc.returncode, query, detail)
        return []
    try:
        found = json.loads(stdout)
    except ValueError:
        logger.warning("web_search returned invalid JSON for %r", query)
        return []
    if not isinstance(found, list):
        detail = found.get("error") if isinstance(found, dict) else None
        logger.warning("web_search failed for %r: %.200s", query, detail or "invalid worker response")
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
        timeout_sec = _timeout_env("HORIZON_WEB_SEARCH_TIMEOUT", self.default_timeout_sec)
        raw = await _run_search_subprocess(arguments["query"].strip(), timeout_sec)
        return [
            {
                "title": str(r.get("title", "")),
                "url": link,
                "text": str(r.get("body", "")),
            }
            for r in raw
            if (link := http_link(r.get("href")))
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
