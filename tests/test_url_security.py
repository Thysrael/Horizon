from __future__ import annotations

import asyncio
import gzip
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.url_security import UnsafeURLError, safe_request, validate_public_http_url


def _run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://10.0.0.1/",
        "http://169.254.169.254/",
        "http://0.0.0.0/",
        "http://224.0.0.1/",
        "http://192.0.2.1/",
        "http://[::1]/",
        "http://[fc00::1]/",
        "http://[fe80::1]/",
        "http://[::]/",
        "http://[ff02::1]/",
        "http://[2001:db8::1]/",
    ],
)
def test_rejects_non_public_ip_destinations(url):
    with pytest.raises(UnsafeURLError, match="non-public"):
        _run(validate_public_http_url(url))


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "https://service.localhost./hook",
        "ftp://example.com/file",
        "https://user:secret@example.com/hook",
    ],
)
def test_rejects_unsafe_url_forms(url):
    with pytest.raises(UnsafeURLError):
        _run(validate_public_http_url(url))


def test_rejects_hostname_when_any_resolved_ip_is_private():
    with patch(
        "src.url_security._resolve_hostname",
        new=AsyncMock(return_value={"93.184.216.34", "10.0.0.2"}),
    ):
        with pytest.raises(UnsafeURLError, match="10.0.0.2"):
            _run(validate_public_http_url("https://example.com/hook"))


def test_accepts_public_ipv4_and_ipv6_dns_answers():
    with patch(
        "src.url_security._resolve_hostname",
        new=AsyncMock(return_value={"93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"}),
    ):
        assert _run(validate_public_http_url("https://example.com/hook"))


def test_redirect_is_validated_before_second_request():
    redirect = MagicMock(
        status_code=302,
        headers={"location": "http://127.0.0.1/admin"},
    )
    client = MagicMock()
    client.get = AsyncMock(return_value=redirect)

    with patch(
        "src.url_security._resolve_hostname",
        new=AsyncMock(side_effect=[{"93.184.216.34"}, {"127.0.0.1"}]),
    ):
        with pytest.raises(UnsafeURLError, match="non-public"):
            _run(safe_request(client, "GET", "https://example.com/start"))

    client.get.assert_awaited_once_with(
        "https://example.com/start", follow_redirects=False
    )


def test_public_relative_redirect_is_followed():
    redirect = MagicMock(status_code=301, headers={"location": "/next"})
    success = MagicMock(status_code=200, headers={})
    client = MagicMock()
    client.get = AsyncMock(side_effect=[redirect, success])

    with patch(
        "src.url_security._resolve_hostname",
        new=AsyncMock(return_value={"93.184.216.34"}),
    ):
        result = _run(safe_request(client, "GET", "https://example.com/start"))

    assert result is success
    assert client.get.await_args_list[1].args == ("https://example.com/next",)
    assert client.get.await_args_list[1].kwargs == {"follow_redirects": False}


class _CountingByteStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks
        self.chunks_read = 0

    async def __aiter__(self):
        for chunk in self._chunks:
            self.chunks_read += 1
            yield chunk


def test_read_bounded_response_rejects_oversized_content_length_without_reading_body():
    from src.url_security import ResponseTooLargeError, read_bounded_response

    stream = _CountingByteStream([b"x" * 1024] * 10)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={"Content-Length": str(50_000)},
            stream=stream,
        )
    )

    async def run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await read_bounded_response(
                client, "GET", "https://example.com/big", max_bytes=1024
            )

    with pytest.raises(ResponseTooLargeError):
        _run(run())
    assert stream.chunks_read == 0


def test_read_bounded_response_aborts_chunked_stream_early():
    from src.url_security import ResponseTooLargeError, read_bounded_response

    stream = _CountingByteStream([b"a" * 4096 for _ in range(100)])
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=stream))

    async def run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await read_bounded_response(
                client, "GET", "https://example.com/stream", max_bytes=10_000
            )

    with pytest.raises(ResponseTooLargeError):
        _run(run())
    assert stream.chunks_read <= 4


def test_read_bounded_response_rejects_gzip_bomb():
    from src.url_security import ResponseTooLargeError, read_bounded_response

    compressed = gzip.compress(b"A" * 200_000)
    assert len(compressed) < 1000
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={
                "Content-Encoding": "gzip",
                "Content-Length": str(len(compressed)),
            },
            content=compressed,
        )
    )

    async def run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await read_bounded_response(
                client, "GET", "https://example.com/bomb", max_bytes=16_384
            )

    with pytest.raises(ResponseTooLargeError):
        _run(run())


def test_read_bounded_response_returns_decoded_gzip_within_limit():
    from src.url_security import read_bounded_response

    xml = b"<rss><channel><title>OK</title></channel></rss>"
    compressed = gzip.compress(xml)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={
                "Content-Encoding": "gzip",
                "Content-Type": "application/rss+xml",
                "Content-Length": str(len(compressed)),
            },
            content=compressed,
        )
    )

    async def run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await read_bounded_response(
                client, "GET", "https://example.com/ok.xml", max_bytes=16_384
            )

    response = _run(run())
    assert response.content == xml
    assert "content-encoding" not in response.headers
    assert response.headers["content-length"] == str(len(xml))
