from __future__ import annotations

import json

import pytest

from src.extractors import FirecrawlExtractor
from src.extractors.firecrawl import FIRECRAWL_SCRAPE_URL
from src.models import FirecrawlExtractorConfig

URL = "https://example.com/article"


@pytest.fixture(autouse=True)
def _api_key(monkeypatch):
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-test")


def _extractor(**kwargs) -> FirecrawlExtractor:
    return FirecrawlExtractor(FirecrawlExtractorConfig(**kwargs))


def test_uses_configured_env_var_and_options(monkeypatch, markdown_request):
    monkeypatch.setenv("MY_FIRECRAWL_KEY", "custom-key")
    extractor = _extractor(api_key_env="MY_FIRECRAWL_KEY", only_main_content=False)
    markdown = "# Title\n\nArticle text."
    request = markdown_request(
        extractor, URL, {"success": True, "data": {"markdown": markdown}}, markdown, 65
    )
    assert request.headers["Authorization"] == "Bearer custom-key"
    assert json.loads(request.content)["onlyMainContent"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"success": True, "data": {"markdown": ""}},
        {"success": False, "error": "boom"},
    ],
)
def test_empty_or_failed_scrape_returns_none(payload, markdown_request):
    markdown_request(_extractor(), URL, payload, None, 65)


@pytest.mark.parametrize(
    "payload",
    [
        {"success": True, "data": {"markdown": 123}},
        {"success": True, "data": {"markdown": ["not text"]}},
        {"success": True, "data": {"markdown": {"text": "not a string"}}},
        {"success": True, "data": {"markdown": "  \n\t"}},
        {"success": False, "data": {"markdown": "Error page"}},
        {"data": {"markdown": "Missing success flag"}},
        {"success": "false", "data": {"markdown": "Invalid success flag"}},
        {"success": True, "data": None},
        {"success": True, "data": {}},
        None,
        [],
    ],
    ids=[
        "number",
        "list",
        "object",
        "blank",
        "unsuccessful",
        "missing-success",
        "invalid-success",
        "null-data",
        "missing-markdown",
        "null-response",
        "list-response",
    ],
)
def test_invalid_scrape_preserves_rss_article(payload, rss_article):
    assert rss_article("firecrawl", FIRECRAWL_SCRAPE_URL, payload).content == "Useful feed text"


def test_extracted_markdown_replaces_rss_content(rss_article):
    payload = {"success": True, "data": {"markdown": "# Article\n\nFull text."}}
    assert rss_article("firecrawl", FIRECRAWL_SCRAPE_URL, payload).content == "# Article\n\nFull text."


def test_markdown_request_and_per_request_timeout(markdown_request):
    markdown = "  # Article\n\nFull text.\n"
    scrape = markdown_request(
        _extractor(), URL, {"success": True, "data": {"markdown": markdown}}, markdown, 65
    )
    assert str(scrape.url) == FIRECRAWL_SCRAPE_URL
    assert scrape.headers["Authorization"] == "Bearer fc-test"
    assert json.loads(scrape.content) == {
        "url": URL,
        "formats": ["markdown"],
        "onlyMainContent": True,
        "integration": "_horizon",
        "timeout": 60_000,
    }
