from __future__ import annotations

import asyncio
import ipaddress
import socket
from unittest.mock import AsyncMock, MagicMock, patch

import httpcore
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


class _FakeHTTPStream(httpcore.AsyncNetworkStream):
    def __init__(self, raw_response: bytes, *, mock_socket: object | None = None) -> None:
        self._buf = raw_response
        self.written = bytearray()
        self.tls_hostname: str | None = None
        self.closed = False
        self._mock_socket = mock_socket

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        chunk = self._buf[:max_bytes]
        self._buf = self._buf[max_bytes:]
        return chunk

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.written.extend(buffer)

    async def aclose(self) -> None:
        self.closed = True

    async def start_tls(
        self,
        ssl_context,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore.AsyncNetworkStream:
        self.tls_hostname = server_hostname
        return self

    def get_extra_info(self, info: str):
        if info == "socket":
            return self._mock_socket
        return None


class _SpyNetworkBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, responder) -> None:
        self._responder = responder
        self.calls: list[tuple[str, int]] = []
        self.streams: list[_FakeHTTPStream] = []

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        self.calls.append((host, port))
        outcome = await self._responder(host, port)
        if isinstance(outcome, _FakeHTTPStream):
            self.streams.append(outcome)
        return outcome

    async def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options=None
    ) -> httpcore.AsyncNetworkStream:
        raise RuntimeError("unix sockets disallowed")

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


def _http_response_bytes(status: str, body: bytes, headers: dict[str, str] | None = None) -> bytes:
    all_headers = {"Content-Length": str(len(body)), "Connection": "close"}
    if headers:
        all_headers.update(headers)
    header_lines = "".join(f"{k}: {v}\r\n" for k, v in all_headers.items())
    return f"HTTP/1.1 {status}\r\n{header_lines}\r\n".encode("ascii") + body


def test_dns_rebinding_connects_only_to_validated_public_ip_not_rebound_private_ip(monkeypatch):
    async def run():
        internal_hits = 0

        async def handle_internal(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
            nonlocal internal_hits
            internal_hits += 1
            await reader.read(4096)
            body = b"INTERNAL-SECRET"
            writer.write(_http_response_bytes("200 OK", body))
            await writer.drain()
            writer.close()
            await writer.wait_closed()

        server = await asyncio.start_server(handle_internal, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]

        dns_calls = 0

        def fake_getaddrinfo(host, svc_port, *args, **kwargs):
            nonlocal dns_calls
            dns_calls += 1
            ip = "93.184.216.34" if dns_calls == 1 else "127.0.0.1"
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port))]

        monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
        real_backend = httpcore._backends.auto.AutoBackend()

        async def responder(host: str, connect_port: int):
            if host == "93.184.216.34":
                return _FakeHTTPStream(_http_response_bytes("200 OK", b"public-ok"))
            # Simulate HTTP client resolving a hostname right before TCP connect
            target_ip = fake_getaddrinfo(host, connect_port)[0][4][0]
            return await real_backend.connect_tcp(target_ip, connect_port)

        spy = _SpyNetworkBackend(responder)
        try:
            async with httpx.AsyncClient(trust_env=False) as client:
                client._transport._pool._network_backend = spy
                resp = await safe_request(client, "GET", f"http://rebind.example:{port}/secret")
            assert internal_hits == 0
            assert dns_calls == 1
            assert spy.calls == [("93.184.216.34", port)]
            assert resp.text == "public-ok"
            assert f"Host: rebind.example:{port}\r\n".encode("ascii") in spy.streams[0].written
        finally:
            server.close()
            await server.wait_closed()

    _run(run())


def test_dns_rebinding_across_redirect_hops_ipv4_and_ipv6(monkeypatch):
    dns_answers = {
        "hop1.example": iter([["93.184.216.34"], ["127.0.0.1"]]),
        "hop2.example": iter([["2606:2800:220:1:248:1893:25c8:1946"], ["::1"]]),
    }

    def fake_getaddrinfo(host, port, *args, **kwargs):
        ip = next(dns_answers[host.rstrip(".").lower()])
        ip_val = ip[0]
        family = socket.AF_INET6 if ":" in ip_val else socket.AF_INET
        sockaddr = (ip_val, port, 0, 0) if family == socket.AF_INET6 else (ip_val, port)
        return [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    async def responder(host: str, port: int):
        if host == "93.184.216.34":
            return _FakeHTTPStream(
                _http_response_bytes("302 Found", b"", {"Location": "http://hop2.example/final"})
            )
        if host == "2606:2800:220:1:248:1893:25c8:1946":
            return _FakeHTTPStream(_http_response_bytes("200 OK", b"hop2-ok"))
        raise AssertionError(f"Unexpected unpinned connect to {host}")

    async def run():
        spy = _SpyNetworkBackend(responder)
        async with httpx.AsyncClient(trust_env=False) as client:
            client._transport._pool._network_backend = spy
            resp = await safe_request(client, "GET", "https://hop1.example/start")
        assert resp.text == "hop2-ok"
        assert spy.calls == [
            ("93.184.216.34", 443),
            ("2606:2800:220:1:248:1893:25c8:1946", 80),
        ]
        assert b"Host: hop2.example\r\n" in spy.streams[1].written

    _run(run())


def test_https_pinned_connection_preserves_original_sni_hostname(monkeypatch):
    monkeypatch.setattr(
        "src.url_security._resolve_hostname",
        AsyncMock(return_value=["93.184.216.34"]),
    )

    async def responder(host: str, port: int):
        return _FakeHTTPStream(_http_response_bytes("200 OK", b"tls-ok"))

    async def run():
        spy = _SpyNetworkBackend(responder)
        async with httpx.AsyncClient(trust_env=False) as client:
            client._transport._pool._network_backend = spy
            resp = await safe_request(client, "GET", "https://secure.example/article")
        assert resp.text == "tls-ok"
        assert str(resp.url) == "https://secure.example/article"
        assert spy.calls == [("93.184.216.34", 443)]
        assert spy.streams[0].tls_hostname == "secure.example"
        assert b"Host: secure.example\r\n" in spy.streams[0].written

    _run(run())


def test_pinned_connection_falls_back_across_validated_public_ips(monkeypatch):
    resolve = AsyncMock(return_value=["93.184.216.34", "93.184.216.35"])
    monkeypatch.setattr("src.url_security._resolve_hostname", resolve)

    async def responder(host: str, port: int):
        if host == "93.184.216.34":
            raise httpcore.ConnectError("first IP unreachable")
        return _FakeHTTPStream(_http_response_bytes("200 OK", b"fallback-ok"))

    async def run():
        spy = _SpyNetworkBackend(responder)
        async with httpx.AsyncClient(trust_env=False) as client:
            client._transport._pool._network_backend = spy
            resp = await safe_request(client, "GET", "http://dual.example/data")
        assert resp.text == "fallback-ok"
        assert spy.calls == [("93.184.216.34", 80), ("93.184.216.35", 80)]
        assert resolve.await_count == 1

    _run(run())


def test_pinned_connection_rejects_private_peername_and_ipv4_mapped_ipv6(monkeypatch):
    with pytest.raises(UnsafeURLError, match="non-public"):
        _run(validate_public_http_url("http://[::ffff:127.0.0.1]/"))

    monkeypatch.setattr(
        "src.url_security._resolve_hostname",
        AsyncMock(return_value=["93.184.216.34"]),
    )
    mock_sock = MagicMock()
    mock_sock.getpeername.return_value = ("127.0.0.1", 80)
    stream = _FakeHTTPStream(_http_response_bytes("200 OK", b"secret"), mock_socket=mock_sock)

    async def responder(host: str, port: int):
        return stream

    async def run():
        spy = _SpyNetworkBackend(responder)
        async with httpx.AsyncClient(trust_env=False) as client:
            client._transport._pool._network_backend = spy
            with pytest.raises(UnsafeURLError, match="non-public"):
                await safe_request(client, "GET", "http://sneaky.example/data")
        assert stream.closed

    _run(run())
