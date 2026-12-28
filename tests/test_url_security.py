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


def _follow_redirect(location, *, start="https://example.com/start", status=302, auth=None,
                     method="GET", **kwargs):
    """Exercise httpx redirect handling offline and return both outgoing requests."""
    requests = []

    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(status, headers={"Location": location})
        return httpx.Response(200, content=b"ok")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), auth=auth) as client:
            return await safe_request(client, method, start, **kwargs)

    with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
        assert _run(run()).text == "ok"
    first, second = requests
    return first, second


@pytest.mark.parametrize("max_bytes", [None, 10], ids=["regular", "bounded"])
@pytest.mark.parametrize("start, location, status, keep_auth", [
    ("https://example.com/start", "https://other.example/next", 302, False),
    ("https://example.com/start", "https://example.com:8443/next", 301, False),
    ("https://example.com/start", "/next", 302, True),
    ("http://example.com/start", "https://example.com/next", 301, True),
], ids=["different-host", "different-port", "same-origin", "https-upgrade"])
def test_redirect_headers(start, location, status, keep_auth, max_bytes):
    headers = {"Authorization": "Bearer secret", "Cookie": "sid=1", "X-Custom": "keep"}
    first, second = _follow_redirect(
        location, start=start, status=status, headers=headers, max_bytes=max_bytes,
    )
    assert first.headers["authorization"] == "Bearer secret"
    assert first.headers["cookie"] == "sid=1"
    assert second.headers["x-custom"] == "keep"
    expected = httpx.URL(start).join(location)
    assert second.url == expected
    assert second.headers["host"] == expected.netloc.decode("ascii")
    if keep_auth:
        assert second.headers["authorization"] == "Bearer secret"
    else:
        assert "authorization" not in second.headers
        assert "cookie" not in second.headers


def test_client_level_auth_is_not_reapplied_after_cross_origin_redirect():
    first, second = _follow_redirect("https://other.example/next", auth=("user", "pass"))
    assert first.headers["authorization"] == "Basic dXNlcjpwYXNz"
    assert "authorization" not in second.headers


def test_post_redirect_to_get_drops_body_and_body_headers():
    first, second = _follow_redirect(
        "/result", method="POST", content=b"payload",
        headers={"Content-Type": "application/json", "Authorization": "Bearer secret"},
    )
    assert first.method == "POST" and first.content == b"payload"
    assert first.headers["content-length"] == "7"
    assert first.headers["content-type"] == "application/json"
    assert second.method == "GET" and not second.content
    assert str(second.url) == "https://example.com/result"
    assert "content-length" not in second.headers
    assert "transfer-encoding" not in second.headers
    assert second.headers["content-type"] == "application/json"
    assert second.headers["authorization"] == "Bearer secret"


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
