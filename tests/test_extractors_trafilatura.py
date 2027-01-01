from __future__ import annotations

import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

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

    threads = []

    def decode(response):
        threads.append(threading.get_ident())
        return response.text

    def extract(html, **kwargs):
        threads.append(threading.get_ident())
        return html

    monkeypatch.setattr(module, "_decode_page", decode)
    monkeypatch.setattr(trafilatura, "extract", extract)

    async def run():
        async with _client(text="article") as client:
            with _public_dns():
                return await _extractor().extract(URL, client)

    assert asyncio.run(run()) == "article"
    decode_thread, extract_thread = threads
    assert decode_thread == extract_thread != threading.get_ident()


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


def _extract_page(content: bytes, content_type: str) -> str | None:
    async def run():
        transport = httpx.MockTransport(
            lambda _: httpx.Response(200, content=content, headers={"Content-Type": content_type})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            with _public_dns():
                return await _extractor().extract(URL, client)

    return asyncio.run(run())


def _page(declared: str, sentence: str) -> str:
    return (
        '<!DOCTYPE html><html><head><title>News</title>'
        f'<meta http-equiv="Content-Type" content="text/html; charset={declared}"></head>'
        f"<body><article><h1>News</h1>{f'<p>{sentence}</p>' * 6}</article></body></html>"
    )


@pytest.mark.parametrize(
    ("content_type", "declared", "encoding", "sentence"),
    [
        ("text/html", "gbk", "gbk", "新的开源模型周二发布，开发者可以在本地运行。"),
        # The HTTP header wins over the page, and a byte order mark over both.
        ("text/html; charset=windows-1251", "utf-8", "cp1251", "Новая открытая модель представлена во вторник."),
        ("text/html; charset=gb2312", "gb2312", "utf-8-sig", "新的开源模型周二发布，开发者可以在本地运行。"),
        # Characters outside the named charset: 镕 and 喆, 恒 and 裏, ① and 髙, 똠, ’.
        ("text/html", "gb2312", "gbk", "朱镕基和陶喆参加了周二的开源模型发布会。"),
        ("text/html", "big5", "big5hkscs", "恒生指數週二上升，這裏的開發者可以在本機執行模型。"),
        ("text/html", "Shift_JIS", "cp932", "①性能と②価格を髙島屋の担当者が火曜日に説明しました。"),
        ("text/html", "euc-kr", "cp949", "새로운 똠방각하 모델이 화요일에 공개되었습니다."),
        ("text/html", "iso-8859-1", "cp1252", "L’équipe a présenté le nouveau modèle libre mardi."),
        # Missing, unknown and impossible names still mean UTF-8. UTF-16 in the header is real.
        ("text/html", "", "utf-8", "新的开源模型周二发布，开发者可以在本地运行。"),
        ("text/html", "unicode", "utf-8", "新的开源模型周二发布，开发者可以在本地运行。"),
        ("text/html", "us-ascii", "utf-8", "新的开源模型周二发布，开发者可以在本地运行。"),
        ("text/html", "utf-16", "utf-8", "新的开源模型周二发布，开发者可以在本地运行。"),
        ("text/html; charset=utf-16le", "utf-16", "utf-16-le", "新的开源模型周二发布，开发者可以在本地运行。"),
    ],
)
def test_reads_page_in_its_own_charset(content_type, declared, encoding, sentence):
    text = _extract_page(_page(declared, sentence).encode(encoding), content_type)

    assert text is not None
    assert sentence in text


def test_damaged_utf8_page_loses_only_the_damaged_character():
    sentence = "The team’s new model — released on Tuesday — runs on a laptop."
    content = _page("utf-8", sentence).encode("utf-8").replace("’".encode("utf-8"), b"\xe2\x80", 1)

    text = _extract_page(content, "text/html")

    assert text is not None
    assert sentence in text
    assert text.count("\ufffd") == 1


def test_keeps_code_blocks_inside_figures_but_not_image_captions():
    page = _page("utf-8", "Install the new release from the package index.").replace(
        "</article>",
        "<figure><pre><code>pip install widget</code></pre></figure>"
        "<figure><img src='chart.png'><figcaption>Chart by Alice</figcaption></figure></article>",
    )

    text = _extract_page(page.encode(), "text/html; charset=utf-8")

    assert text is not None
    assert "pip install widget" in text
    assert "Chart by Alice" not in text
