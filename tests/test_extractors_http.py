"""Shared failure behavior of the HTTP content extractors."""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

from src.extractors import ContextDevExtractor, FirecrawlExtractor, OutcrawlExtractor, SpecStreamExtractor
from src.models import (
    ContextDevExtractorConfig,
    FirecrawlExtractorConfig,
    OutcrawlExtractorConfig,
    SpecStreamExtractorConfig,
)

URL = "https://example.com/article"


@pytest.fixture(
    params=[
        (FirecrawlExtractor, FirecrawlExtractorConfig, "FIRECRAWL_API_KEY", 401),
        (OutcrawlExtractor, OutcrawlExtractorConfig, "OUTCRAWL_API_KEY", 402),
        (SpecStreamExtractor, SpecStreamExtractorConfig, "SPECSTREAM_API_KEY", 402),
        (ContextDevExtractor, ContextDevExtractorConfig, "CONTEXT_DEV_API_KEY", 429),
    ],
    ids=["firecrawl", "outcrawl", "specstream", "contextdev"],
)
def provider(request):
    extractor, config, key, status = request.param
    return extractor(config()), key, status


def test_missing_key_skips_request(monkeypatch, provider):
    extractor, key, _ = provider
    monkeypatch.delenv(key, raising=False)
    client = AsyncMock()
    assert asyncio.run(extractor.extract(URL, client)) is None
    client.post.assert_not_awaited()


@pytest.mark.parametrize("failure", ["http", "timeout"])
def test_request_failure_returns_none(monkeypatch, provider, failure):
    extractor, key, status = provider
    monkeypatch.setenv(key, "test-key")
    client = AsyncMock()
    if failure == "timeout":
        client.post.side_effect = httpx.ReadTimeout("timed out")
    else:
        client.post.return_value = httpx.Response(status, request=httpx.Request("POST", URL))
    assert asyncio.run(extractor.extract(URL, client)) is None
    client.post.assert_awaited_once()
