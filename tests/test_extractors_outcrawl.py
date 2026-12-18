from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from src.extractors import OutcrawlExtractor
from src.extractors.outcrawl import OUTCRAWL_SCRAPE_URL
from src.models import OutcrawlExtractorConfig

URL = "https://example.com/article"


@pytest.fixture(autouse=True)
def _api_key(monkeypatch):
    monkeypatch.setenv("OUTCRAWL_API_KEY", "oc-test")


def _extractor(**kwargs) -> OutcrawlExtractor:
    return OutcrawlExtractor(OutcrawlExtractorConfig(**kwargs))


def _client(payload=None, status: int = 200) -> AsyncMock:
    response = MagicMock()
    response.json.return_value = payload if payload is not None else {
        "url": URL,
        "statusCode": 200,
        "markdown": "# Title\n\nArticle text.",
        "metadata": {"title": "Title"},
    }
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
        OUTCRAWL_SCRAPE_URL,
        headers={"Authorization": "Bearer oc-test"},
        json={
            "url": URL,
            "formats": ["markdown"],
            "onlyMainContent": True,
        },
        timeout=65.0,
    )


def test_uses_configured_env_var_and_options(monkeypatch):
    monkeypatch.setenv("MY_OUTCRAWL_KEY", "oc-other")
    client = _client()
    asyncio.run(_extractor(api_key_env="MY_OUTCRAWL_KEY", only_main_content=False).extract(URL, client))
    _, kwargs = client.post.call_args
    assert kwargs["headers"] == {"Authorization": "Bearer oc-other"}
    assert kwargs["json"]["onlyMainContent"] is False


def test_returns_none_without_api_key(monkeypatch):
    monkeypatch.delenv("OUTCRAWL_API_KEY")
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


def test_returns_none_on_empty_markdown():
    client = _client({"url": URL, "markdown": ""})
    result = asyncio.run(_extractor().extract(URL, client))
    assert result is None


@pytest.mark.parametrize("payload", [
    {"markdown": 123},
    {"markdown": ["not text"]},
    {"markdown": {"text": "not a string"}},
    {"markdown": "  \n\t"},
    {"markdown": None},
    {"url": URL},
    None,
    [],
], ids=[
    "number", "list", "object", "blank", "null-markdown", "missing-markdown",
    "null-response", "list-response",
])
def test_invalid_scrape_preserves_rss_article(payload, rss_article):
    assert rss_article("outcrawl", OUTCRAWL_SCRAPE_URL, payload).content == "Useful feed text"


def test_extracted_markdown_replaces_rss_content(rss_article):
    payload = {"url": URL, "markdown": "# Article\n\nFull text."}
    assert rss_article("outcrawl", OUTCRAWL_SCRAPE_URL, payload).content == "# Article\n\nFull text."


def test_scrape_timeout_override_does_not_change_shared_client():
    requests = []
    markdown = "  # Article\n\nFull text.\n"

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"url": URL, "markdown": markdown})

    async def run():
        async with httpx.AsyncClient(timeout=30, transport=httpx.MockTransport(handler)) as client:
            assert await _extractor().extract(URL, client) == markdown
            await client.get(URL)

    asyncio.run(run())
    scrape, other = requests
    assert scrape.extensions["timeout"]["read"] == 65
    assert other.extensions["timeout"]["read"] == 30
