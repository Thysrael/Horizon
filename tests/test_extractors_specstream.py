from __future__ import annotations

import json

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
    return {
        "data": {
            "request_id": "req_1",
            "results": [page],
            "took_ms": 900,
            "price_usd": 0.0008,
        }
    }


def test_uses_configured_env_var_and_options(monkeypatch, markdown_request):
    monkeypatch.setenv("MY_SPECSTREAM_KEY", "custom-key")
    extractor = _extractor(api_key_env="MY_SPECSTREAM_KEY")
    markdown = "# Title\n\nArticle text."
    request = markdown_request(extractor, URL, _page(text=markdown), markdown, 35)
    assert request.headers["Authorization"] == "Bearer custom-key"


@pytest.mark.parametrize("status", ["blocked", "not_found", "empty", "unsupported", "failed"])
def test_returns_none_when_page_not_read(status, markdown_request):
    markdown_request(_extractor(), URL, _page(status=status, text=""), None, 35)


@pytest.mark.parametrize(
    "payload",
    [
        _page(text=123),
        _page(text="  \n\t"),
        _page(text=None),
        {"data": {"results": []}},
        {"data": {}},
        {"error": {"code": "invalid_token", "message": "Unknown key"}},
        None,
        [],
    ],
    ids=[
        "number",
        "blank",
        "null-text",
        "no-results",
        "missing-results",
        "error-envelope",
        "null-response",
        "list-response",
    ],
)
def test_invalid_extract_preserves_rss_article(payload, rss_article):
    assert rss_article("specstream", SPECSTREAM_EXTRACT_URL, payload).content == "Useful feed text"


def test_extracted_markdown_replaces_rss_content(rss_article):
    payload = _page(text="# Article\n\nFull text.")
    assert rss_article("specstream", SPECSTREAM_EXTRACT_URL, payload).content == "# Article\n\nFull text."


def test_markdown_request_and_per_request_timeout(markdown_request):
    markdown = "# Title\n\nArticle text."
    scrape = markdown_request(_extractor(), URL, _page(text=markdown), markdown, 35)
    assert str(scrape.url) == SPECSTREAM_EXTRACT_URL
    assert scrape.headers["Authorization"] == "Bearer ss-test"
    assert json.loads(scrape.content) == {"urls": [URL], "format": "markdown"}
