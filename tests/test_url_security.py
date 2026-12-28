from __future__ import annotations

import asyncio
import gzip
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from src.common.url_security import (
    ResponseTooLargeError,
    UnsafeURLError,
    safe_request,
    validate_public_http_url,
)

_RESOLVER = "src.common.url_security._resolve_hostname"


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
        _RESOLVER,
        new=AsyncMock(return_value={"93.184.216.34", "10.0.0.2"}),
    ):
        with pytest.raises(UnsafeURLError, match="10.0.0.2"):
            _run(validate_public_http_url("https://example.com/hook"))


def test_accepts_public_ipv4_and_ipv6_dns_answers():
    with patch(
        _RESOLVER,
        new=AsyncMock(return_value={"93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"}),
    ):
        assert _run(validate_public_http_url("https://example.com/hook"))


def test_redirect_is_validated_before_second_request():
    seen_urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

    async def run():
        with patch(
            _RESOLVER,
            new=AsyncMock(side_effect=[{"93.184.216.34"}, {"127.0.0.1"}]),
        ):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                with pytest.raises(UnsafeURLError, match="non-public"):
                    await safe_request(client, "GET", "https://example.com/start")

    _run(run())
    assert seen_urls == ["https://example.com/start"]


def test_public_relative_redirect_is_followed():
    seen_urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if request.url.path == "/start":
            return httpx.Response(301, headers={"location": "/next"})
        return httpx.Response(200, content=b"done")

    async def run():
        with patch(
            _RESOLVER,
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                response = await safe_request(
                    client, "GET", "https://example.com/start"
                )
                assert response.status_code == 200
                assert response.text == "done"

    _run(run())
    assert seen_urls == [
        "https://example.com/start",
        "https://example.com/next",
    ]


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
            _RESOLVER,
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
            _RESOLVER,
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
            _RESOLVER,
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
            _RESOLVER,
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
            _RESOLVER,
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
            _RESOLVER,
            new=AsyncMock(side_effect=[{"93.184.216.34"}, {"127.0.0.1"}]),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(UnsafeURLError, match="non-public"):
                    await safe_request(
                        client, "GET", "https://example.com/to-private", max_bytes=64
                    )

        with patch(
            _RESOLVER,
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with pytest.raises(ResponseTooLargeError):
                    await safe_request(
                        client, "GET", "https://example.com/to-big", max_bytes=5
                    )

    _run(run())


def test_cross_origin_redirect_strips_sensitive_headers():
    seen_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers)
        if request.url.path == "/start":
            return httpx.Response(
                302, headers={"location": "https://other.example/next"}
            )
        return httpx.Response(200, content=b"ok")

    async def run():
        with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                response = await safe_request(
                    client,
                    "GET",
                    "https://example.com/start",
                    headers={
                        "Authorization": "Bearer secret",
                        "Cookie": "sid=1",
                        "X-Custom": "keep",
                    },
                )
                assert response.text == "ok"

    _run(run())
    assert seen_headers[0]["authorization"] == "Bearer secret"
    assert seen_headers[0]["cookie"] == "sid=1"
    assert seen_headers[1].get("authorization") is None
    assert seen_headers[1].get("cookie") is None
    assert seen_headers[1]["x-custom"] == "keep"
    assert seen_headers[1]["host"] == "other.example"


def test_cross_origin_redirect_to_other_port_strips_authorization():
    seen_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers)
        if request.url.path == "/start":
            return httpx.Response(
                301, headers={"location": "https://example.com:8443/next"}
            )
        return httpx.Response(200, content=b"ok")

    async def run():
        with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                response = await safe_request(
                    client,
                    "GET",
                    "https://example.com/start",
                    headers={
                        "Authorization": "Bearer secret",
                        "X-Custom": "keep",
                    },
                )
                assert response.text == "ok"

    _run(run())
    assert seen_headers[1].get("authorization") is None
    assert seen_headers[1]["x-custom"] == "keep"
    assert seen_headers[1]["host"] == "example.com:8443"


def test_same_origin_redirect_keeps_headers():
    seen_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers)
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "/next"})
        return httpx.Response(200, content=b"ok")

    async def run():
        with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                await safe_request(
                    client,
                    "GET",
                    "https://example.com/start",
                    headers={
                        "Authorization": "Bearer secret",
                        "X-Custom": "keep",
                    },
                )

    _run(run())
    assert seen_headers[1]["authorization"] == "Bearer secret"
    assert seen_headers[1]["x-custom"] == "keep"
    assert seen_headers[1]["host"] == "example.com"


def test_client_level_auth_is_not_reapplied_after_cross_origin_redirect():
    seen_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers)
        if request.url.path == "/start":
            return httpx.Response(
                302, headers={"location": "https://other.example/next"}
            )
        return httpx.Response(200, content=b"ok")

    async def run():
        with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler),
                auth=("user", "pass"),
            ) as client:
                await safe_request(client, "GET", "https://example.com/start")

    _run(run())
    assert seen_headers[0].get("authorization") == "Basic dXNlcjpwYXNz"
    assert seen_headers[1].get("authorization") is None


def test_http_to_https_upgrade_on_same_host_keeps_authorization():
    seen_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers)
        if request.url.scheme == "http":
            return httpx.Response(
                301, headers={"location": "https://example.com/next"}
            )
        return httpx.Response(200, content=b"ok")

    async def run():
        with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                await safe_request(
                    client,
                    "GET",
                    "http://example.com/start",
                    headers={"Authorization": "Bearer secret"},
                )

    _run(run())
    assert seen_headers[0]["authorization"] == "Bearer secret"
    assert seen_headers[1]["authorization"] == "Bearer secret"


def test_post_redirect_to_get_drops_body_and_body_headers():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = await request.aread()
        seen.append((request.method, str(request.url), request.headers, body))
        if request.url.path == "/submit":
            return httpx.Response(302, headers={"location": "/result"})
        return httpx.Response(200, content=b"ok")

    async def run():
        with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                response = await safe_request(
                    client,
                    "POST",
                    "https://example.com/submit",
                    content=b"payload",
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": "Bearer secret",
                    },
                )
                assert response.text == "ok"

    _run(run())
    first_method, _, first_headers, first_body = seen[0]
    assert first_method == "POST"
    assert first_body == b"payload"
    assert first_headers["content-length"] == "7"
    assert first_headers["content-type"] == "application/json"
    second_method, second_url, second_headers, second_body = seen[1]
    assert second_method == "GET"
    assert second_url == "https://example.com/result"
    assert second_body == b""
    assert "content-length" not in second_headers
    assert "transfer-encoding" not in second_headers
    assert second_headers["content-type"] == "application/json"
    assert second_headers["authorization"] == "Bearer secret"


@pytest.mark.parametrize("max_bytes", [None, 64])
def test_redirect_limit_is_enforced(max_bytes):
    seen_urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(302, headers={"location": "/loop"})

    async def run():
        with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as client:
                with pytest.raises(UnsafeURLError, match="Too many redirects"):
                    await safe_request(
                        client,
                        "GET",
                        "https://example.com/loop",
                        max_redirects=2,
                        max_bytes=max_bytes,
                    )

    _run(run())
    assert len(seen_urls) == 3


def test_max_bytes_redirect_strips_sensitive_headers_end_to_end():
    seen_headers = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers)
        if request.url.path == "/start":
            return httpx.Response(
                302, headers={"location": "https://other.example/next"}
            )
        return httpx.Response(200, content=b"ok")

    async def run():
        with patch(
            _RESOLVER,
            new=AsyncMock(return_value={"93.184.216.34"}),
        ):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                response = await safe_request(
                    client,
                    "GET",
                    "https://example.com/start",
                    headers={
                        "Authorization": "Bearer secret",
                        "Cookie": "sid=1",
                        "X-Custom": "keep",
                    },
                    max_bytes=10,
                )
                assert response.text == "ok"

    _run(run())
    assert seen_headers[0].get("authorization") == "Bearer secret"
    assert seen_headers[1].get("authorization") is None
    assert seen_headers[1].get("cookie") is None
    assert seen_headers[1].get("x-custom") == "keep"
    assert seen_headers[1].get("host") == "other.example"
