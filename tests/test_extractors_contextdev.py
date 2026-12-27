import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from src.extractors import ContextDevExtractor
from src.models import ContextDevExtractorConfig

URL = "https://example.com/article"
ENDPOINT = "https://api.context.dev/v1/web/scrape"
MARKDOWN = "# Article\n\nFull text."
PAGE = {"markdown": {"success": True, "data": MARKDOWN}}


def test_fresh_markdown_request(monkeypatch, markdown_request):
    monkeypatch.setenv("MY_KEY", "custom-key")
    extractor = ContextDevExtractor(ContextDevExtractorConfig(api_key_env="MY_KEY"))
    request = markdown_request(extractor, URL, PAGE, MARKDOWN, 35)
    assert str(request.url) == ENDPOINT
    assert request.headers["Authorization"] == "Bearer custom-key"
    assert json.loads(request.content) == {
        "url": URL,
        "formats": {"markdown": True},
        "sharedParams": {"mainContentOnly": True},
        "maxAgeMs": 0,
        "timeoutOpts": {"milliseconds": 30000, "behavior": "fail"},
    }


@pytest.mark.parametrize("payload", [
    {"markdown": {"success": False, "error_code": "WEBSITE_BLOCKED", "data": "Blocked"}},
    {**PAGE, "isPartial": True},
    {"markdown": {"success": True, "data": "  "}},
    {"markdown": {"success": True, "data": 3}},
    {"markdown": {"data": "Missing status"}},
    {"markdown": None},
    [],
])
def test_failed_scrape_preserves_feed_text(monkeypatch, rss_article, payload):
    monkeypatch.setenv("CONTEXT_DEV_API_KEY", "test-key")
    assert rss_article("contextdev", ENDPOINT, payload).content == "Useful feed text"


def test_success_replaces_feed_text(monkeypatch, rss_article):
    monkeypatch.setenv("CONTEXT_DEV_API_KEY", "test-key")
    assert rss_article("contextdev", ENDPOINT, PAGE).content == MARKDOWN


def test_credentials_not_forwarded(monkeypatch, caplog):
    monkeypatch.setenv("CONTEXT_DEV_API_KEY", "test-key")
    client = AsyncMock()
    extractor = ContextDevExtractor(ContextDevExtractorConfig())
    assert asyncio.run(extractor.extract("https://user:secret@example.com/story", client)) is None
    client.post.assert_not_awaited()
    assert "secret" not in caplog.text


def test_no_blank_key_or_redirect(monkeypatch):
    calls = []

    def redirect(request):
        calls.append(str(request.url))
        return httpx.Response(307, headers={"Location": "https://example.com/redirect"})

    async def run():
        extractor = ContextDevExtractor(ContextDevExtractorConfig())
        async with httpx.AsyncClient(transport=httpx.MockTransport(redirect), follow_redirects=True) as client:
            monkeypatch.setenv("CONTEXT_DEV_API_KEY", "  ")
            assert await extractor.extract(URL, client) is None
            assert not calls
            monkeypatch.setenv("CONTEXT_DEV_API_KEY", "test-key")
            assert await extractor.extract(URL, client) is None
            assert calls == [ENDPOINT]

    asyncio.run(run())
