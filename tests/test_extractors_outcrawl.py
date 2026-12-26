from __future__ import annotations

import json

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


def test_uses_configured_env_var_and_options(monkeypatch, markdown_request):
    monkeypatch.setenv("MY_OUTCRAWL_KEY", "custom-key")
    extractor = _extractor(api_key_env="MY_OUTCRAWL_KEY", only_main_content=False)
    markdown = "# Title\n\nArticle text."
    request = markdown_request(extractor, URL, {"url": URL, "markdown": markdown}, markdown, 65)
    assert request.headers["Authorization"] == "Bearer custom-key"
    assert json.loads(request.content)["onlyMainContent"] is False


def test_returns_none_on_empty_markdown(markdown_request):
    markdown_request(_extractor(), URL, {"url": URL, "markdown": ""}, None, 65)


@pytest.mark.parametrize(
    "payload",
    [
        {"markdown": 123},
        {"markdown": ["not text"]},
        {"markdown": {"text": "not a string"}},
        {"markdown": "  \n\t"},
        {"markdown": None},
        {"url": URL},
        None,
        [],
    ],
    ids=[
        "number",
        "list",
        "object",
        "blank",
        "null-markdown",
        "missing-markdown",
        "null-response",
        "list-response",
    ],
)
def test_invalid_scrape_preserves_rss_article(payload, rss_article):
    assert rss_article("outcrawl", OUTCRAWL_SCRAPE_URL, payload).content == "Useful feed text"


def test_extracted_markdown_replaces_rss_content(rss_article):
    payload = {"url": URL, "markdown": "# Article\n\nFull text."}
    assert rss_article("outcrawl", OUTCRAWL_SCRAPE_URL, payload).content == "# Article\n\nFull text."


def test_markdown_request_and_per_request_timeout(markdown_request):
    markdown = "  # Article\n\nFull text.\n"
    scrape = markdown_request(_extractor(), URL, {"url": URL, "markdown": markdown}, markdown, 65)
    assert str(scrape.url) == OUTCRAWL_SCRAPE_URL
    assert scrape.headers["Authorization"] == "Bearer oc-test"
    assert json.loads(scrape.content) == {
        "url": URL,
        "formats": ["markdown"],
        "onlyMainContent": True,
    }
