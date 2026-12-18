from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from src.extractors import SpecStreamExtractor
from src.extractors.specstream import SPECSTREAM_EXTRACT_URL
from src.models import SpecStreamExtractorConfig

URL = "https://example.com/article"


@pytest.fixture(autouse=True)
def _api_key(monkeypatch):
    monkeypatch.setenv("SPECSTREAM_API_KEY", "ss-test")


def _extractor(**kwargs) -> SpecStreamExtractor:
    return SpecStreamExtractor(SpecStreamExtractorConfig(**kwargs))


def _page(**fields) -> dict:
    page = {
        "url": URL,
        "status": "ok",
        "title": "Title",
        "text": "# Title\n\nArticle text.",
        "published": "2026-10-29",
    }
    page.update(fields)
    return {"data": {"request_id": "req_1", "results": [page], "took_ms": 900, "price_usd": 0.0008}}


def _client(payload=None, status: int = 200) -> AsyncMock:
    response = MagicMock()
    response.json.return_value = payload if payload is not None else _page()
    response.raise_for_status.return_value = None
    if status >= 400:
        response.raise_for_status.side_effect = httpx.HTTPStatusError(
            message=str(status), request=MagicMock(), response=MagicMock()
        )
    client = AsyncMock()
    client.post.return_value = response
    return client


def test_returns_markdown():
    client = _client()
    result = asyncio.run(_extractor().extract(URL, client))
    assert result == "# Title\n\nArticle text."
    client.post.assert_awaited_once_with(
        SPECSTREAM_EXTRACT_URL,
        headers={"Authorization": "Bearer ss-test"},
        json={"urls": [URL], "format": "markdown"},
        timeout=35.0,
    )


def test_uses_configured_env_var(monkeypatch):
    monkeypatch.setenv("MY_SPECSTREAM_KEY", "ss-other")
    client = _client()
    asyncio.run(_extractor(api_key_env="MY_SPECSTREAM_KEY").extract(URL, client))
    _, kwargs = client.post.call_args
    assert kwargs["headers"] == {"Authorization": "Bearer ss-other"}


def test_returns_none_without_api_key(monkeypatch):
    monkeypatch.delenv("SPECSTREAM_API_KEY")
    client = _client()
    result = asyncio.run(_extractor().extract(URL, client))
    assert result is None
    client.post.assert_not_awaited()


def test_returns_none_on_http_error():
    client = _client(status=402)
    result = asyncio.run(_extractor().extract(URL, client))
    assert result is None


def test_returns_none_on_timeout():
    client = AsyncMock()
    client.post.side_effect = httpx.ReadTimeout("timed out")
    result = asyncio.run(_extractor().extract(URL, client))
    assert result is None


@pytest.mark.parametrize("status", ["blocked", "not_found", "empty", "unsupported", "failed"])
def test_returns_none_when_page_not_read(status):
    client = _client(_page(status=status, text=""))
    result = asyncio.run(_extractor().extract(URL, client))
    assert result is None


@pytest.mark.parametrize("payload", [
    _page(text=123),
    _page(text="  \n\t"),
    _page(text=None),
    {"data": {"results": []}},
    {"data": {}},
    {"error": {"code": "invalid_token", "message": "Unknown key"}},
    None,
    [],
], ids=[
    "number", "blank", "null-text", "no-results", "missing-results", "error-envelope",
    "null-response", "list-response",
])
def test_invalid_extract_preserves_rss_article(payload, rss_article):
    assert rss_article("specstream", SPECSTREAM_EXTRACT_URL, payload).content == "Useful feed text"


def test_extracted_markdown_replaces_rss_content(rss_article):
    payload = _page(text="# Article\n\nFull text.")
    assert rss_article("specstream", SPECSTREAM_EXTRACT_URL, payload).content == "# Article\n\nFull text."


def test_extract_timeout_override_does_not_change_shared_client():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=_page())

    async def run():
        async with httpx.AsyncClient(timeout=30, transport=httpx.MockTransport(handler)) as client:
            assert await _extractor().extract(URL, client) == "# Title\n\nArticle text."
            await client.get(URL)

    asyncio.run(run())
    extract, other = requests
    assert json.loads(extract.content) == {"urls": [URL], "format": "markdown"}
    assert extract.extensions["timeout"]["read"] == 35
    assert other.extensions["timeout"]["read"] == 30
