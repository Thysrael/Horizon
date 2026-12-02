"""SSRF-safe HTTP URL validation and request execution."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx


DEFAULT_MAX_FEED_BYTES = 10 * 1024 * 1024  # 10 MiB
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


def _check_content_length(headers: object, max_bytes: int) -> None:
    get = getattr(headers, "get", None)
    if not callable(get):
        return
    raw_length = get("content-length")
    if isinstance(raw_length, (str, bytes, int)) and not isinstance(raw_length, bool):
        try:
            content_length = int(raw_length)
        except ValueError:
            return
        if content_length > max_bytes:
            raise ResponseTooLargeError(
                f"Response Content-Length {content_length} exceeds limit of {max_bytes} bytes"
            )


async def read_bounded_response(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    max_bytes: int,
    follow_redirects: bool = False,
    **kwargs,
) -> httpx.Response:
    """Execute a request and read at most ``max_bytes`` of decoded response body."""
    if max_bytes <= 0:
        raise ValueError("max_bytes must be a positive integer")

    if isinstance(client, httpx.AsyncClient):
        async with client.stream(
            method, url, follow_redirects=follow_redirects, **kwargs
        ) as response:
            if (
                not follow_redirects
                and response.status_code in {301, 302, 303, 307, 308}
                and response.headers.get("location")
            ):
                return httpx.Response(
                    status_code=response.status_code,
                    headers=httpx.Headers(response.headers),
                    request=response.request,
                    extensions=dict(response.extensions),
                )
            _check_content_length(response.headers, max_bytes)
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

    request = getattr(client, method.lower())
    response = await request(url, follow_redirects=follow_redirects, **kwargs)
    is_redirect = (
        not follow_redirects
        and getattr(response, "status_code", None) in {301, 302, 303, 307, 308}
        and bool(getattr(response.headers, "get", lambda *_: None)("location"))
    )
    if not is_redirect:
        _check_content_length(response.headers, max_bytes)
        raw_content = getattr(response, "content", None)
        if isinstance(raw_content, (bytes, bytearray)):
            size = len(raw_content)
        else:
            raw_text = getattr(response, "text", None)
            size = len(raw_text.encode("utf-8")) if isinstance(raw_text, str) else 0
        if size > max_bytes:
            raise ResponseTooLargeError(f"Response body exceeds limit of {max_bytes} bytes")
    return response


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
    current_method = method.upper()
    current_url = url
    current_kwargs = kwargs

    for redirect_count in range(max_redirects + 1):
        await validate_public_http_url(current_url)
        if max_bytes is not None:
            response = await read_bounded_response(
                client,
                current_method,
                current_url,
                max_bytes=max_bytes,
                follow_redirects=False,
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
