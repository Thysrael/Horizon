"""Link handling for display and comparison, not network request validation."""

from urllib.parse import quote, urlsplit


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
