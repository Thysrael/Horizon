"""Subprocess entry point for one DuckDuckGo (ddgs) search.

``ddgs`` constructs its Rust ``primp`` HTTP clients (and loggers) in ways that can
deadlock when several instances are created concurrently in threads. Running one
search per child process keeps ``primp`` threads out of the parent process and
lets the caller kill a hung search at a hard deadline.
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any

from urllib.parse import urlsplit

ERROR_SENTINEL = "HORIZON_WEB_SEARCH_ERROR: "


def _is_absolute_http(value: object) -> bool:
    """Local absolute http(s) check so the worker has no intra-package imports."""
    raw = str(value).strip()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return False
    try:
        parsed = urlsplit(raw)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return False
        parsed.port
    except (TypeError, ValueError):
        return False
    return True


def _linked_results(raw: Any, limit: int) -> list[dict[str, Any]]:
    """Keep only entries with a linkable absolute http(s) URL."""
    linked = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        href = str(item.get("href", "")).strip()
        if not _is_absolute_http(href):
            continue
        linked.append({
            "title": str(item.get("title", "")),
            "href": href,
            "body": str(item.get("body", "")),
        })
        if len(linked) >= limit:
            break
    return linked


def _search(query: str, timeout_sec: float, limit: int) -> list[dict[str, Any]]:
    from ddgs import DDGS

    deadline = time.monotonic() + timeout_sec
    for _ in range(2):
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            found = DDGS(timeout=max(1, int(left))).text(query, max_results=10) or []
        except BaseException as exc:  # noqa: BLE001 - includes ddgs/primp PanicException
            # Sentinel prefix: the parent only treats this line as a backend failure.
            # Third-party stderr noise (e.g. primp impersonation warnings) is ignored.
            message = f"{type(exc).__name__}: {exc}"[:300]
            print(f"{ERROR_SENTINEL}{message}", file=sys.stderr, flush=True)
            found = []
        linked = _linked_results(found, limit)
        if linked or not found or left <= 0:
            return linked[:limit]
    return []


def main(argv: list[str]) -> int:
    timeout_sec = float(argv[0])
    limit = int(argv[1])
    query = argv[2]
    payload = _search(query, timeout_sec, limit)
    sys.stdout.write(json.dumps(payload))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
