from __future__ import annotations

import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import httpx

from src.extractors import TrafilaturaExtractor
from src.extractors.trafilatura import ARTICLE_HEADERS
from src.models import TrafilaturaExtractorConfig

URL = "https://example.com/article"


def _extractor() -> TrafilaturaExtractor:
    return TrafilaturaExtractor(TrafilaturaExtractorConfig())


def _client(
    text: str = "<html><body><p>Article text.</p></body></html>",
    status: int = 200,
    *,
    headers: dict[str, str] | None = None,
    captured: list[httpx.Request] | None = None,
) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if captured is not None:
            captured.append(request)
        return httpx.Response(status, text=text, headers=headers)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _public_dns():
    return patch(
        "src.common.url_security._resolve_hostname",
        new=AsyncMock(return_value={"93.184.216.34"}),
    )


def _trafilatura_mock(extracted: str) -> MagicMock:
    mod = MagicMock()
    mod.extract.return_value = extracted
    return mod


def test_returns_extracted_text():
    captured: list[httpx.Request] = []

    async def run():
        async with _client(captured=captured) as client:
            with (
                _public_dns(),
                patch.dict(sys.modules, {"trafilatura": _trafilatura_mock("Extracted article text.")}),
            ):
                return await _extractor().extract(URL, client)

    result = asyncio.run(run())
    assert result == "Extracted article text."
    assert len(captured) == 1
    assert str(captured[0].url) == URL
    for key, value in ARTICLE_HEADERS.items():
        assert captured[0].headers[key] == value


def test_returns_none_when_trafilatura_returns_empty():
    async def run():
        async with _client() as client:
            with _public_dns(), patch.dict(sys.modules, {"trafilatura": _trafilatura_mock("")}):
                return await _extractor().extract(URL, client)

    assert asyncio.run(run()) is None


def test_returns_none_on_http_error():
    async def run():
        async with _client(status=404) as client:
            with _public_dns(), patch.dict(sys.modules, {"trafilatura": _trafilatura_mock("text")}):
                return await _extractor().extract(URL, client)

    assert asyncio.run(run()) is None


def test_returns_none_when_trafilatura_raises():
    mock_traf = _trafilatura_mock("text")
    mock_traf.extract.side_effect = RuntimeError("parse error")

    async def run():
        async with _client() as client:
            with _public_dns(), patch.dict(sys.modules, {"trafilatura": mock_traf}):
                return await _extractor().extract(URL, client)

    assert asyncio.run(run()) is None


def test_returns_none_when_not_installed():
    async def run():
        async with _client() as client:
            with _public_dns(), patch.dict(sys.modules, {"trafilatura": None}):
                return await _extractor().extract(URL, client)

    assert asyncio.run(run()) is None


def test_returns_none_when_article_exceeds_max_bytes(monkeypatch):
    import src.extractors.trafilatura as module

    monkeypatch.setattr(module, "MAX_ARTICLE_BYTES", 32)
    mock_traf = _trafilatura_mock("should not be extracted")

    async def run():
        async with _client(text="A" * 64) as client:
            with _public_dns(), patch.dict(sys.modules, {"trafilatura": mock_traf}):
                return await _extractor().extract(URL, client)

    assert asyncio.run(run()) is None
    mock_traf.extract.assert_not_called()


def test_returns_none_when_article_content_length_exceeds_max_bytes(monkeypatch):
    import src.extractors.trafilatura as module

    monkeypatch.setattr(module, "MAX_ARTICLE_BYTES", 32)
    mock_traf = _trafilatura_mock("should not be extracted")

    async def run():
        async with _client(text="short", headers={"Content-Length": "1024"}) as client:
            with _public_dns(), patch.dict(sys.modules, {"trafilatura": mock_traf}):
                return await _extractor().extract(URL, client)

    assert asyncio.run(run()) is None
    mock_traf.extract.assert_not_called()


def test_extraction_does_not_block_the_event_loop(monkeypatch):
    import threading
    import src.extractors.trafilatura as module
    import trafilatura

    heartbeat = threading.Event()

    def blocking_extract(*args, **kwargs):
        # A sibling task must be able to progress while the parser is busy.
        return "responsive" if heartbeat.wait(timeout=2.0) else "blocked"

    monkeypatch.setattr(trafilatura, "extract", blocking_extract)
    monkeypatch.setattr(module, "safe_request", AsyncMock(return_value=httpx.Response(
        200, text="<html>article</html>", request=httpx.Request("GET", "https://example.com/article"),
    )))

    async def run():
        async def tick():
            await asyncio.sleep(0)
            heartbeat.set()

        task = asyncio.create_task(tick())
        extractor = TrafilaturaExtractor(TrafilaturaExtractorConfig())
        result = await extractor.extract("https://example.com/article", AsyncMock())
        await task
        return result

    assert asyncio.run(run()) == "responsive"


def test_concurrent_real_extract_returns_text(monkeypatch):
    import trafilatura
    import src.extractors.trafilatura as module

    paragraphs = "".join(
        f"<p>{'Useful background on the widget protocol. ' * 20}</p>"
        for _ in range(8)
    )
    html = (
        "<!DOCTYPE html><html><head><title>Widget notes</title></head>"
        f"<body><article><h1>Widget notes</h1>{paragraphs}</article></body></html>"
    )
    monkeypatch.setattr(
        module,
        "safe_request",
        AsyncMock(
            return_value=httpx.Response(
                200,
                text=html,
                request=httpx.Request("GET", URL),
            )
        ),
    )

    async def run():
        extractor = _extractor()
        client = AsyncMock()
        return await asyncio.gather(*[extractor.extract(URL, client) for _ in range(8)])

    results = asyncio.run(run())
    expected = trafilatura.extract(html)
    assert expected and "widget" in expected.lower()
    assert results == [expected] * 8
