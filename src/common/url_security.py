"""SSRF-safe HTTP URL validation and request execution."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx


DEFAULT_MAX_ARTICLE_BYTES = 5 * 1024 * 1024  # 5 MiB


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


async def validate_public_http_url(url: str) -> str:
    """Resolve a URL hostname and require every result to be globally routable."""
    validate_http_url(url)
    parsed = urlsplit(url)
    hostname = parsed.hostname or ""
    addresses = await _resolve_hostname(
        hostname.rstrip("."), parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    )
    if not addresses:
        raise UnsafeURLError(f"Hostname resolved to no addresses: {hostname}")

    for address in addresses:
        try:
            ip = ipaddress.ip_address(address.split("%", 1)[0])
        except ValueError as exc:
            raise UnsafeURLError(f"Resolver returned an invalid address: {address}") from exc
        if (
            not ip.is_global
            or ip.is_loopback
            or ip.is_private
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise UnsafeURLError(f"Destination resolves to a non-public address: {address}")
    return url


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
        await validate_public_http_url(str(request.url))
        # Automatic redirect following stays off; httpx exposes the fully prepared
        # redirect request (method, body and header handling, including stripping
        # credentials on cross-origin hops) as response.next_request.
        send_kwargs: dict = {"follow_redirects": False}
        if redirect_count:
            # The prepared redirect request already carries any headers it should
            # keep, so client-level auth must not be applied again to later hops.
            send_kwargs["auth"] = None
        if max_bytes is not None:
            response = await client.send(request, stream=True, **send_kwargs)
            try:
                next_request = response.next_request
                if next_request is None:
                    return await _read_bounded_body(response, max_bytes)
            finally:
                await response.aclose()
        else:
            response = await client.send(request, **send_kwargs)
            next_request = response.next_request
            if next_request is None:
                return response
            await response.aclose()

        if redirect_count == max_redirects:
            raise UnsafeURLError("Too many redirects")
        request = next_request

    raise UnsafeURLError("Too many redirects")
