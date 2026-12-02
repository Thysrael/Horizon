"""SSRF-safe HTTP URL validation and request execution."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx


class UnsafeURLError(ValueError):
    """Raised when a URL may target a non-public network resource."""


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


async def _resolve_hostname(hostname: str, port: int) -> list[str]:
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
        return list(dict.fromkeys(str(result[4][0]) for result in results))
    return [str(literal)]


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if (
        not ip.is_global
        or ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _is_public_ip(ip.ipv4_mapped)
    return True


def _validate_public_ip(address: str) -> str:
    raw = address.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError as exc:
        raise UnsafeURLError(f"Resolver returned an invalid address: {address}") from exc
    if not _is_public_ip(ip):
        raise UnsafeURLError(f"Destination resolves to a non-public address: {address}")
    return str(ip)


async def _resolve_public_http_url(url: str) -> list[str]:
    validate_http_url(url)
    parsed = urlsplit(url)
    hostname = parsed.hostname or ""
    addresses = await _resolve_hostname(
        hostname.rstrip("."), parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    )
    if not addresses:
        raise UnsafeURLError(f"Hostname resolved to no addresses: {hostname}")

    validated: list[str] = []
    for address in addresses:
        normalized = _validate_public_ip(address)
        if normalized not in validated:
            validated.append(normalized)
    return validated


async def validate_public_http_url(url: str) -> str:
    """Resolve a URL hostname and require every result to be globally routable."""
    await _resolve_public_http_url(url)
    return url


class _PinnedIPNetworkBackend(httpcore.AsyncNetworkBackend):
    """Connect only to pre-validated public IPs without re-resolving DNS."""

    def __init__(
        self,
        inner: httpcore.AsyncNetworkBackend,
        expected_host: str,
        allowed_ips: tuple[str, ...],
    ) -> None:
        self._inner = inner
        self._expected_host = expected_host
        self._allowed_ips = allowed_ips

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        requested_host = host.strip("[]").rstrip(".").lower()
        if requested_host != self._expected_host:
            raise UnsafeURLError(f"Unexpected connection host: {host}")

        for idx, ip in enumerate(self._allowed_ips):
            try:
                stream = await self._inner.connect_tcp(
                    host=ip,
                    port=port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout, OSError):
                if idx + 1 >= len(self._allowed_ips):
                    raise
                continue

            try:
                sock = stream.get_extra_info("socket")
                if sock is not None:
                    peer = sock.getpeername()
                    if isinstance(peer, (tuple, list)) and peer and isinstance(peer[0], str):
                        _validate_public_ip(peer[0])
            except Exception:
                await stream.aclose()
                raise
            return stream

        raise UnsafeURLError(f"No validated public IP reachable for host: {host}")

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options=None,
    ) -> httpcore.AsyncNetworkStream:
        raise UnsafeURLError("Unix domain socket connections are not allowed")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class _PinnedHTTPTransport(httpx.AsyncHTTPTransport):
    """Lightweight AsyncHTTPTransport wrapper around a single-hop pinned pool."""

    def __init__(self, pool: httpcore.AsyncConnectionPool) -> None:
        self._pool = pool


def _get_direct_http_pool(
    client: httpx.AsyncClient, url: str
) -> httpcore.AsyncConnectionPool | None:
    if not isinstance(client, httpx.AsyncClient):
        return None
    transport = client._transport_for_url(httpx.URL(url))
    if not isinstance(transport, httpx.AsyncHTTPTransport):
        return None
    pool = getattr(transport, "_pool", None)
    if type(pool) is httpcore.AsyncConnectionPool and getattr(pool, "_uds", None) is None:
        return pool
    return None


async def _send_pinned_request(
    client: httpx.AsyncClient,
    pool: httpcore.AsyncConnectionPool,
    method: str,
    url: str,
    validated_ips: list[str],
    **kwargs,
) -> httpx.Response:
    build_kwargs = {key: value for key, value in kwargs.items() if key != "auth"}
    req = client.build_request(method, url, **build_kwargs)
    expected_host = req.url.raw_host.decode("ascii").strip("[]").rstrip(".").lower()
    pinned_backend = _PinnedIPNetworkBackend(
        pool._network_backend,
        expected_host=expected_host,
        allowed_ips=tuple(validated_ips),
    )
    pinned_pool = httpcore.AsyncConnectionPool(
        ssl_context=pool._ssl_context,
        http1=pool._http1,
        http2=pool._http2,
        retries=pool._retries,
        local_address=pool._local_address,
        socket_options=pool._socket_options,
        network_backend=pinned_backend,
        max_connections=1,
        max_keepalive_connections=0,
    )
    async with _PinnedHTTPTransport(pinned_pool) as pinned_transport:
        response = await pinned_transport.handle_async_request(req)
        response.request = req
        if (
            response.status_code in {301, 302, 303, 307, 308}
            and response.headers.get("location")
        ):
            await response.aclose()
        else:
            await response.aread()
        return response


async def safe_request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_redirects: int = 10,
    **kwargs,
) -> httpx.Response:
    """Make a request after validating the initial URL and each redirect hop."""
    current_method = method.upper()
    current_url = url
    current_kwargs = kwargs

    for redirect_count in range(max_redirects + 1):
        validated_ips = await _resolve_public_http_url(current_url)
        pool = _get_direct_http_pool(client, current_url)
        if pool is not None:
            response = await _send_pinned_request(
                client,
                pool,
                current_method,
                current_url,
                validated_ips,
                **current_kwargs,
            )
        else:
            request = getattr(client, current_method.lower())
            response = await request(current_url, follow_redirects=False, **current_kwargs)
        if response.status_code not in {301, 302, 303, 307, 308}:
            return response

        location = response.headers.get("location")
        if not location:
            return response
        if redirect_count == max_redirects:
            raise UnsafeURLError("Too many redirects")

        current_url = urljoin(current_url, location)
        if response.status_code == 303 or (
            response.status_code in {301, 302} and current_method == "POST"
        ):
            current_method = "GET"
            current_kwargs = {
                key: value
                for key, value in current_kwargs.items()
                if key not in {"content", "data", "files", "json"}
            }

    raise UnsafeURLError("Too many redirects")
