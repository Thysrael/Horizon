"""Link handling for display and comparison, not network request validation."""

from urllib.parse import quote, urlsplit

from pydantic import HttpUrl


def filter_domain(value: object) -> str | None:
    """Extract a comparison host from a URL or a bare domain, never for requests."""
    if not isinstance(value, str) or not (text := value.strip()):
        return None
    try:
        parsed = urlsplit(text if "://" in text else f"//{text.lstrip('/')}")
        parsed.port  # Reject malformed ports in configured domains.
        host = parsed.hostname or ""
        if not host.isascii():
            if "\\" in host:  # HttpUrl would silently treat this as a path separator.
                return None
            # Use the original spelling for IDNA, since parsed.hostname already
            # lowercased it (e.g. Greek final sigma) differently from HttpUrl.
            host = parsed.netloc.rsplit("@", 1)[-1].partition(":")[0]
            host = HttpUrl.build(scheme="https", host=host).host or ""
    except ValueError:
        return None
    return host.strip(".").removeprefix("www.").strip(".") or None


def http_link(value: object) -> str | None:
    """Return a trimmed absolute HTTP(S) link without encoding or HTML escaping."""
    raw = str(value).strip()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return None
    try:
        parsed = urlsplit(raw)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return None
        parsed.port  # Accessing the property validates the port.
    except (TypeError, ValueError):
        return None
    return raw


def encode_digest_url(url: str) -> str:
    """Encode Markdown delimiters such as parentheses, preserving existing escapes.

    Square brackets are kept only in the host, where IPv6 addresses need them.
    """
    encoded = quote(url, safe=":/?#[]@!$&'*,;=~%+")
    try:
        host = urlsplit(encoded).netloc
    except ValueError:
        return encoded
    before, separator, after = encoded.partition(f"//{host}")
    return before + separator + after.replace("[", "%5B").replace("]", "%5D")
