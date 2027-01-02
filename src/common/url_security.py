"""SSRF-safe HTTP URL validation and request execution."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
import ipaddress
import socket
from collections.abc import Iterator
from urllib.parse import urlsplit

import httpcore
import httpx


DEFAULT_MAX_ARTICLE_BYTES = 5 * 1024 * 1024  # 5 MiB
_PINNED_HOST_IPS: ContextVar[dict[tuple[str, int], tuple[str, ...]] | None] = ContextVar(
    "horizon_pinned_host_ips",
    default=None,
)


class UnsafeURLError(ValueError):
    """Raised when a URL may target a non-public network resource."""


class ResponseTooLargeError(ValueError):
    """Raised when an HTTP response exceeds the configured byte limit."""


def validate_http_url(url: str) -> str:
    """Validate the non-network portions of an HTTP(S) URL."""
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as exc:
        raise UnsafeURLError(f"Invalid URL: {exc}") from exc

    if parsed.scheme.lower() not in {"http", "https"}:
        raise UnsafeURLError("URL must use http or https")
    if not parsed.hostname:
        raise UnsafeURLError("URL has no hostname")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeURLError("URL must not contain embedded credentials")
    if port is not None and not 1 <= port <= 65535:
        raise UnsafeURLError("URL port is out of range")

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise UnsafeURLError("localhost destinations are not allowed")
    return url


async def _resolve_hostname(hostname: str, port: int) -> set[str]:
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            results = await asyncio.to_thread(
                socket.getaddrinfo,
                hostname,
                port,
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise UnsafeURLError(f"Could not resolve hostname: {hostname}") from exc
        return {str(result[4][0]) for result in results}
    return {str(literal)}


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _is_public_ip(ip.ipv4_mapped)
    return (
        ip.is_global
        and not ip.is_loopback
        and not ip.is_private
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _validate_resolved_addresses(hostname: str, addresses: set[str]) -> tuple[str, ...]:
    if not addresses:
        raise UnsafeURLError(f"Hostname resolved to no addresses: {hostname}")

    validated: list[str] = []
    for address in sorted(addresses):
        bare = address.split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(bare)
        except ValueError as exc:
            raise UnsafeURLError(f"Resolver returned an invalid address: {address}") from exc
        if not _is_public_ip(ip):
            raise UnsafeURLError(f"Destination resolves to a non-public address: {address}")
        validated.append(bare)
    return tuple(validated)


async def _resolve_and_validate_public_http_url(url: str) -> tuple[str, int, tuple[str, ...]]:
    validate_http_url(url)
    parsed = urlsplit(url)
    hostname = (parsed.hostname or "").rstrip(".")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    addresses = await _resolve_hostname(hostname, port)
    validated = _validate_resolved_addresses(hostname, addresses)
    return hostname.lower(), port, validated


async def validate_public_http_url(url: str) -> str:
    """Resolve a URL hostname and require every result to be globally routable."""
    await _resolve_and_validate_public_http_url(url)
    return url


class _PinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    """Connect TCP sockets directly to pre-validated IPs inside safe_request."""

    def __init__(self, inner: httpcore.AsyncNetworkBackend) -> None:
        self._inner = inner

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        pinned = _PINNED_HOST_IPS.get()
        if pinned is None:
            return await self._inner.connect_tcp(
                host=host,
                port=port,
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )

        normalized = host.rstrip(".").lower()
        addresses = pinned.get((normalized, port))
        if addresses is None:
            resolved = await _resolve_hostname(normalized, port)
            addresses = _validate_resolved_addresses(normalized, resolved)

        last_exc: Exception | None = None
        for ip in addresses:
            try:
                return await self._inner.connect_tcp(
                    host=ip,
                    port=port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout, OSError) as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        return await self._inner.connect_unix_socket(
            path=path,
            timeout=timeout,
            socket_options=socket_options,
        )

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _HttpxPinnedPoolAdapter:
    """Isolates the private httpx/httpcore hooks needed to pin resolved IPs.

    httpx and httpcore do not expose a public API to substitute a per-request
    network backend or inspect the remote peer IP of pooled keep-alive sockets
    on a caller-owned ``httpx.AsyncClient``. All version-specific private
    attribute accesses are confined to this adapter so upgrades only need to
    re-verify one place.

    Tested against:
    - ``httpx`` ``0.27.0`` and ``0.28.1`` (project constraint ``httpx>=0.27.0``)
    - ``httpcore`` ``1.0.0`` and ``1.0.9`` (project constraint ``httpcore>=1.0.0``)

    Private internals touched:
    - ``httpx.AsyncClient._transport_for_url(url)``
    - ``httpx.AsyncHTTPTransport._pool``
    - ``httpcore.AsyncConnectionPool._network_backend``
    - ``httpcore.AsyncHTTPConnection._connection._network_stream``
    """

    TESTED_VERSIONS: dict[str, str] = {
        "httpx": "0.28.1",
        "httpcore": "1.0.9",
    }

    @staticmethod
    def _direct_pool(
        client: httpx.AsyncClient,
        url: httpx.URL,
    ) -> httpcore.AsyncConnectionPool | None:
        transport_for_url = getattr(client, "_transport_for_url", None)
        if transport_for_url is None:
            return None
        transport = transport_for_url(url)
        if not isinstance(transport, httpx.AsyncHTTPTransport):
            return None
        pool = getattr(transport, "_pool", None)
        # Only wrap direct connection pools; proxy pools dial the configured
        # proxy rather than the target hostname.
        if type(pool) is not httpcore.AsyncConnectionPool:
            return None
        return pool

    @staticmethod
    def _peer_ip(conn: object) -> str | None:
        inner = getattr(conn, "_connection", None)
        stream = getattr(inner, "_network_stream", None)
        server_addr = stream.get_extra_info("server_addr") if stream is not None else None
        if isinstance(server_addr, tuple) and server_addr:
            return str(server_addr[0]).split("%", 1)[0]
        return None

    async def prepare(
        self,
        client: httpx.AsyncClient,
        url: httpx.URL,
        port: int,
        allowed_ips: tuple[str, ...],
    ) -> None:
        pool = self._direct_pool(client, url)
        if pool is None:
            return

        backend = getattr(pool, "_network_backend", None)
        if backend is None:
            raise RuntimeError(
                "Unsupported httpcore AsyncConnectionPool layout: missing _network_backend"
            )
        if not isinstance(backend, _PinnedNetworkBackend):
            pool._network_backend = _PinnedNetworkBackend(backend)

        # Evict idle keep-alive sockets for this origin if they were opened to a
        # peer address outside the validated public IP set (for example by an
        # earlier unvalidated request on a shared AsyncClient). Validated
        # keep-alive sockets and sockets for other origins stay pooled.
        origin = httpcore.Origin(
            url.scheme.encode("ascii"),
            url.raw_host,
            port,
        )
        allowed_set = set(allowed_ips)
        for conn in list(pool.connections):
            if not conn.is_idle() or not conn.can_handle_request(origin):
                continue
            if self._peer_ip(conn) not in allowed_set:
                await conn.aclose()

    @staticmethod
    @contextmanager
    def pin_scope(
        hostname: str,
        port: int,
        allowed_ips: tuple[str, ...],
    ) -> Iterator[None]:
        token = _PINNED_HOST_IPS.set({(hostname, port): allowed_ips})
        try:
            yield
        finally:
            _PINNED_HOST_IPS.reset(token)


_PINNED_POOL_ADAPTER = _HttpxPinnedPoolAdapter()


def _content_length(headers: httpx.Headers) -> int | None:
    raw_length = headers.get("content-length")
    if raw_length is None:
        return None
    try:
        return int(raw_length)
    except ValueError:
        return None


async def _read_bounded_body(response: httpx.Response, max_bytes: int) -> httpx.Response:
    content_length = _content_length(response.headers)
    if content_length is not None and content_length > max_bytes:
        raise ResponseTooLargeError(
            f"Response Content-Length {content_length} exceeds limit of {max_bytes} bytes"
        )

    buf = bytearray()
    async for chunk in response.aiter_bytes():
        if len(buf) + len(chunk) > max_bytes:
            raise ResponseTooLargeError(
                f"Response body exceeds limit of {max_bytes} bytes"
            )
        buf.extend(chunk)

    decoded = bytes(buf)
    headers = httpx.Headers(response.headers)
    headers.pop("content-encoding", None)
    if "content-length" in headers:
        headers["content-length"] = str(len(decoded))
    return httpx.Response(
        status_code=response.status_code,
        headers=headers,
        content=decoded,
        request=response.request,
        extensions=dict(response.extensions),
    )


async def safe_request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_redirects: int = 10,
    max_bytes: int | None = None,
    **kwargs,
) -> httpx.Response:
    """Make a request after validating the initial URL and each redirect hop."""
    if max_bytes is not None and max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")

    request = client.build_request(method, url, **kwargs)

    for redirect_count in range(max_redirects + 1):
        hostname, port, validated_ips = await _resolve_and_validate_public_http_url(str(request.url))
        await _PINNED_POOL_ADAPTER.prepare(client, request.url, port, validated_ips)
        # Automatic redirect following stays off; httpx exposes the fully prepared
        # redirect request (method, body and header handling, including stripping
        # credentials on cross-origin hops) as response.next_request.
        send_kwargs: dict = {"follow_redirects": False}
        if redirect_count:
            # The prepared redirect request already carries any headers it should
            # keep, so client-level auth must not be applied again to later hops.
            send_kwargs["auth"] = None
        with _PINNED_POOL_ADAPTER.pin_scope(hostname, port, validated_ips):
            if max_bytes is not None:
                response = await client.send(request, stream=True, **send_kwargs)
            else:
                response = await client.send(request, **send_kwargs)

        if max_bytes is not None:
            try:
                next_request = response.next_request
                if next_request is None:
                    return await _read_bounded_body(response, max_bytes)
            finally:
                await response.aclose()
        else:
            next_request = response.next_request
            if next_request is None:
                return response
            await response.aclose()

        if redirect_count == max_redirects:
            raise UnsafeURLError("Too many redirects")
        request = next_request

    raise UnsafeURLError("Too many redirects")
