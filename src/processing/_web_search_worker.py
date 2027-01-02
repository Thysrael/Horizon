"""Subprocess entry point for one DuckDuckGo (ddgs) search.

``ddgs`` constructs its Rust ``primp`` HTTP clients (and loggers) in ways that can
deadlock when several instances are created concurrently in threads. Running one
search per child process keeps ``primp`` threads out of the parent process and
lets the caller kill a hung search at a hard deadline.
"""

from __future__ import annotations

import json
import sys
from time import monotonic

from ..common.links import http_link


def _search(query: str, timeout_sec: float) -> list[dict[str, str]]:
    """Retry once within the same budget if a backend returns only relative links."""
    from ddgs import DDGS

    deadline, left = monotonic() + timeout_sec, timeout_sec
    for _ in range(2):
        found = DDGS(timeout=max(1, int(left))).text(query, max_results=10) or []
        linked = [
            {"title": str(item.get("title", "")), "href": href, "body": str(item.get("body", ""))}
            for item in found
            if isinstance(item, dict) and (href := http_link(item.get("href")))
        ]
        left = deadline - monotonic()
        if linked or not found or left <= 0:
            return linked[:3]
    return []


if __name__ == "__main__":
    try:
        payload = _search(sys.argv[2], float(sys.argv[1]))
    except BaseException as exc:  # primp can raise PanicException outside Exception.
        # Keep errors separate from third-party warnings on stderr.
        payload = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    sys.stdout.buffer.write(json.dumps(payload).encode("ascii"))
