"""Built-in tools available to enrichment blocks."""

import asyncio
import os
from dataclasses import dataclass
from datetime import timezone
import logging
from pathlib import Path
from typing import Any

from ddgs import DDGS

from ..models import ContentItem
from .history import HistorySearchTool

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ToolResult:
    request_id: str
    block_id: str
    tool: str
    results: list[dict[str, str]]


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
        query = arguments["query"]
        try:
            timeout_sec = max(0.1, float(os.getenv("HORIZON_WEB_SEARCH_TIMEOUT", self.default_timeout_sec)))
        except ValueError:
            timeout_sec = self.default_timeout_sec
        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(
                    DDGS(timeout=max(1, int(timeout_sec))).text,
                    query.strip(),
                    max_results=3,
                ),
                timeout=timeout_sec,
            )
        except asyncio.TimeoutError:
            logger.warning("web_search timed out after %.1fs for %r", timeout_sec, query)
            return []
        except Exception as exc:
            logger.warning("web_search failed for %r: %s", query, exc)
            return []
        return [
            {
                "title": str(result.get("title", "")),
                "url": str(result.get("href", "")),
                "text": str(result.get("body", "")),
            }
            for result in (raw or [])
            if result.get("href")
        ]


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
