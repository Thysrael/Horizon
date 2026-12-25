"""Link handling for display and comparison, not network request validation."""

from urllib.parse import quote, urlsplit


def http_link(value: object) -> str | None:
    """Return a trimmed absolute HTTP(S) link without encoding or HTML escaping."""
    raw = str(value).strip()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return None
    try:
        parsed = urlsplit(raw)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            return None
        parsed.port  # Accessing the property validates the port.
    except (TypeError, ValueError):
        return None
    return raw


def encode_digest_url(url: str) -> str:
    """Encode Markdown delimiters such as parentheses, preserving existing escapes."""
    return quote(url, safe=":/?#[]@!$&'*,;=~%+")
