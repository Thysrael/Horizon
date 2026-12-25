import pytest

from src.common.links import encode_digest_url, http_link


def test_http_link_returns_trimmed_raw_url():
    url = "HTTPS://example.com/Rust_(language)?a=1&b=2#section"
    assert http_link(f"  {url}\n") == url


@pytest.mark.parametrize(
    "value",
    [None, "", "/relative", "ftp://example.com", "https://", "https://example.com:bad", "https://example.com/a\nb"],
)
def test_http_link_rejects_invalid_links(value):
    assert http_link(value) is None


def test_digest_encoding_preserves_escapes_and_query_separators():
    url = "https://example.com/Rust_(language)?a=one%20two&b=2#section"
    encoded = "https://example.com/Rust_%28language%29?a=one%20two&b=2#section"
    assert encode_digest_url(url) == encoded
    assert encode_digest_url(encoded) == encoded
