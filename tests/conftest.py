from __future__ import annotations

import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import url_security


@pytest.fixture(autouse=True)
def _resolve_rfc2606_example_hosts(monkeypatch):
    """Resolve RFC 2606 example domains deterministically for offline/mocked HTTP tests."""
    real_resolve = url_security._resolve_hostname

    async def fake_resolve(hostname: str, port: int) -> set[str]:
        normalized = hostname.rstrip(".").lower()
        if normalized == "example.com" or normalized.endswith(".example"):
            return {"93.184.216.34"}
        return await real_resolve(hostname, port)

    monkeypatch.setattr(url_security, "_resolve_hostname", fake_resolve)
