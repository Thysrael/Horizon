from __future__ import annotations

import asyncio
import gzip
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.url_security import (
    ResponseTooLargeError,
    UnsafeURLError,
    safe_request,
    validate_public_http_url,
)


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


def test_max_bytes_rejects_non_positive_values():
    client = MagicMock()
    for bad in (0, -1):
        with pytest.raises(ValueError, match="positive"):
            _run(safe_request(client, "GET", "https://example.com/article", max_bytes=bad))


def test_max_bytes_allows_exact_boundary_and_rejects_oversize():
    async def run():
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/exact":
                return httpx.Response(200, content=b"12345", headers={"Content-Length": "5"})
            return httpx.Response(200, content=b"123456", headers={"Content-Length": "6"})

        with patch(
            "src.url_security._resolve_hostname",
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ok = await safe_request(
                    client, "GET", "https://example.com/exact", max_bytes=5
                )
                assert ok.content == b"12345"
                assert ok.text == "12345"
                with pytest.raises(ResponseTooLargeError):
                    await safe_request(
                        client, "GET", "https://example.com/over", max_bytes=5
                    )

    _run(run())


def test_max_bytes_fast_rejects_oversize_content_length_without_reading_stream():
    chunks_yielded = 0

    class CountingStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            nonlocal chunks_yielded
            chunks_yielded += 1
            yield b"payload"

    async def run():
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Length": "9999"},
                stream=CountingStream(),
            )

        with patch(
            "src.url_security._resolve_hostname",
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(ResponseTooLargeError, match="Content-Length"):
                    await safe_request(
                        client, "GET", "https://example.com/big", max_bytes=16
                    )

    _run(run())
    assert chunks_yielded == 0


def test_max_bytes_aborts_chunked_stream_early():
    chunks_yielded = 0

    class InfiniteLikeStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            nonlocal chunks_yielded
            for _ in range(10):
                chunks_yielded += 1
                yield b"abcd"

    async def run():
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, stream=InfiniteLikeStream())

        with patch(
            "src.url_security._resolve_hostname",
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(ResponseTooLargeError):
                    await safe_request(
                        client, "GET", "https://example.com/chunked", max_bytes=6
                    )

    _run(run())
    assert chunks_yielded == 2


def test_max_bytes_enforces_decompressed_gzip_size_and_preserves_small_gzip():
    small_body = b"<html><body>Hello Horizon</body></html>"
    small_gz = gzip.compress(small_body)
    big_gz = gzip.compress(b"A" * 512)

    async def run():
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/small":
                return httpx.Response(
                    200,
                    headers={
                        "Content-Encoding": "gzip",
                        "Content-Length": str(len(small_gz)),
                    },
                    content=small_gz,
                )
            return httpx.Response(
                200,
                headers={
                    "Content-Encoding": "gzip",
                    "Content-Length": str(len(big_gz)),
                },
                content=big_gz,
            )

        with patch(
            "src.url_security._resolve_hostname",
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                ok = await safe_request(
                    client, "GET", "https://example.com/small", max_bytes=64
                )
                assert ok.text == small_body.decode("utf-8")
                with pytest.raises(ResponseTooLargeError):
                    await safe_request(
                        client, "GET", "https://example.com/bomb", max_bytes=64
                    )

    _run(run())


def test_max_bytes_ignores_non_integer_content_length_and_bounds_stream():
    async def run():
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Length": "not-a-number"},
                content=b"1234567890",
            )

        with patch(
            "src.url_security._resolve_hostname",
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(ResponseTooLargeError):
                    await safe_request(
                        client, "GET", "https://example.com/bad-cl", max_bytes=5
                    )

    _run(run())


def test_max_bytes_validates_redirects_and_caps_final_response():
    async def run():
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/to-private":
                return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})
            if request.url.path == "/to-big":
                return httpx.Response(301, headers={"location": "/final-big"})
            return httpx.Response(200, content=b"1234567890")

        with patch(
            "src.url_security._resolve_hostname",
            new=AsyncMock(side_effect=[{"93.184.216.34"}, {"127.0.0.1"}]),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(UnsafeURLError, match="non-public"):
                    await safe_request(
                        client, "GET", "https://example.com/to-private", max_bytes=64
                    )

        with patch(
            "src.url_security._resolve_hostname",
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(ResponseTooLargeError):
                    await safe_request(
                        client, "GET", "https://example.com/to-big", max_bytes=5
                    )

    _run(run())
