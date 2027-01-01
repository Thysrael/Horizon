from __future__ import annotations

import asyncio
import gzip
from unittest.mock import AsyncMock, MagicMock, patch

import httpcore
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
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:169.254.169.254]/",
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


def test_safe_request_pins_validated_ip_and_blocks_dns_rebinding():
    connected_hosts: list[tuple[str, int]] = []
    server_hits: list[str] = []

    async def handle_internal(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        request_line = await reader.readline()
        server_hits.append(request_line.decode("ascii", errors="replace").strip())
        while (await reader.readline()) not in (b"\r\n", b""):
            pass
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 6\r\nConnection: close\r\n\r\nsecret")
        await writer.drain()
        writer.close()

    async def run():
        server = await asyncio.start_server(handle_internal, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]

        # Simulate TTL=0 DNS rebinding: first lookup returns a public IP,
        # second lookup rebinds to loopback 127.0.0.1.
        lookups = [
            [(2, 1, 6, "", ("93.184.216.34", port))],
            [(2, 1, 6, "", ("127.0.0.1", port))],
        ]
        lookup_calls = 0

        def rebinding_getaddrinfo(host, p, *args, **kwargs):
            nonlocal lookup_calls
            if host == "rebind.example":
                idx = min(lookup_calls, len(lookups) - 1)
                lookup_calls += 1
                return lookups[idx]
            raise AssertionError(f"Unexpected DNS lookup for {host!r}")

        async with server:
            transport = httpx.AsyncHTTPTransport()
            real_backend = transport._pool._network_backend

            class SpyBackend:
                async def connect_tcp(self, host, port, **kw):
                    connected_hosts.append((host, port))
                    if host == "93.184.216.34":
                        raise httpcore.ConnectError("pinned public ip reached")
                    # Unpinned hostname would trigger a second DNS lookup (rebinding).
                    target = rebinding_getaddrinfo(host, port)[0][4][0]
                    return await real_backend.connect_tcp(host=target, port=port, **kw)

                async def connect_unix_socket(self, path, **kw):
                    return await real_backend.connect_unix_socket(path=path, **kw)

                async def sleep(self, seconds):
                    await real_backend.sleep(seconds)

            transport._pool._network_backend = SpyBackend()

            with patch("src.common.url_security.socket.getaddrinfo", side_effect=rebinding_getaddrinfo):
                async with httpx.AsyncClient(transport=transport) as client:
                    with pytest.raises(httpx.ConnectError, match="pinned public ip"):
                        await safe_request(client, "GET", f"http://rebind.example:{port}/secret")

        assert lookup_calls == 1
        assert connected_hosts == [("93.184.216.34", port)]
        assert server_hits == []

    _run(run())


def test_safe_request_preserves_host_header_and_repins_redirects_without_second_dns():
    seen_requests: list[tuple[str, str]] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        req_line = (await reader.readline()).decode("ascii", errors="replace").strip()
        host_hdr = ""
        while True:
            line = await reader.readline()
            if line in (b"\r\n", b""):
                break
            if line.lower().startswith(b"host:"):
                host_hdr = line.decode("ascii", errors="replace").split(":", 1)[1].strip()
        path = req_line.split(" ")[1] if " " in req_line else ""
        seen_requests.append((host_hdr, path))
        if path == "/start":
            loc = f"http://second.example:{port}/final"
            body = f"HTTP/1.1 302 Found\r\nLocation: {loc}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
            writer.write(body.encode("ascii"))
        else:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        await writer.drain()
        writer.close()

    port = 0

    async def run():
        nonlocal port
        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]

        async with server:
            with (
                patch(_RESOLVER, new=AsyncMock(return_value={"127.0.0.1"})),
                patch("src.common.url_security._is_public_ip", return_value=True),
            ):
                async with httpx.AsyncClient() as client:
                    resp = await safe_request(client, "GET", f"http://first.example:{port}/start")
                    assert resp.status_code == 200
                    assert resp.text == "ok"

    _run(run())
    assert seen_requests == [
        (f"first.example:{port}", "/start"),
        (f"second.example:{port}", "/final"),
    ]


def test_safe_request_evicts_unvalidated_keepalive_connection_on_shared_client():
    server_paths: list[str] = []
    connected_hosts: list[str] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            while True:
                req_line = await reader.readline()
                if not req_line:
                    break
                while (await reader.readline()) not in (b"\r\n", b""):
                    pass
                path = req_line.decode("ascii", errors="replace").split(" ")[1]
                server_paths.append(path)
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: keep-alive\r\n\r\nok"
                )
                await writer.drain()
        finally:
            writer.close()

    async def run():
        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]

        async with server:
            transport = httpx.AsyncHTTPTransport()
            real_backend = transport._pool._network_backend

            class RebindPoolBackend:
                async def connect_tcp(self, host, port, **kw):
                    connected_hosts.append(host)
                    if host == "rebind.example":
                        # Initial non-safe_request connection lands on internal loopback.
                        return await real_backend.connect_tcp(host="127.0.0.1", port=port, **kw)
                    if host == "93.184.216.34":
                        raise httpcore.ConnectError("dialed pinned public IP")
                    return await real_backend.connect_tcp(host=host, port=port, **kw)

                async def connect_unix_socket(self, path, **kw):
                    return await real_backend.connect_unix_socket(path=path, **kw)

                async def sleep(self, seconds):
                    await real_backend.sleep(seconds)

            transport._pool._network_backend = RebindPoolBackend()

            async with httpx.AsyncClient(transport=transport) as client:
                # 1. Ordinary client.get leaves an idle keep-alive socket to 127.0.0.1.
                prime = await client.get(f"http://rebind.example:{port}/feed.xml")
                assert prime.status_code == 200

                # 2. safe_request must not reuse that idle 127.0.0.1 socket.
                with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34"})):
                    with pytest.raises(httpx.ConnectError, match="dialed pinned public IP"):
                        await safe_request(client, "GET", f"http://rebind.example:{port}/article")

                # 3. Ordinary non-safe_request calls on the shared client still work.
                after = await client.get(f"http://127.0.0.1:{port}/regular")
                assert after.status_code == 200

    _run(run())
    assert server_paths == ["/feed.xml", "/regular"]
    assert "93.184.216.34" in connected_hosts


def test_safe_request_falls_back_across_multiple_validated_ips():
    attempted: list[str] = []

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        await reader.readline()
        while (await reader.readline()) not in (b"\r\n", b""):
            pass
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        await writer.drain()
        writer.close()

    async def run():
        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]

        async with server:
            transport = httpx.AsyncHTTPTransport()
            real_backend = transport._pool._network_backend

            class FallbackBackend:
                async def connect_tcp(self, host, port, **kw):
                    attempted.append(host)
                    if host == "93.184.216.34":
                        raise httpcore.ConnectError("first ip unreachable")
                    if host == "93.184.216.35":
                        return await real_backend.connect_tcp(host="127.0.0.1", port=port, **kw)
                    raise AssertionError(f"Unexpected host {host!r}")

                async def connect_unix_socket(self, path, **kw):
                    return await real_backend.connect_unix_socket(path=path, **kw)

                async def sleep(self, seconds):
                    await real_backend.sleep(seconds)

            transport._pool._network_backend = FallbackBackend()

            with patch(_RESOLVER, new=AsyncMock(return_value={"93.184.216.34", "93.184.216.35"})):
                async with httpx.AsyncClient(transport=transport) as client:
                    resp = await safe_request(client, "GET", f"http://multi.example:{port}/ok")
                    assert resp.status_code == 200
                    assert resp.text == "ok"

    _run(run())
    assert attempted == ["93.184.216.34", "93.184.216.35"]
