import pytest

from src.ai.markdown_utils import clean_app_summary_markdown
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


@pytest.mark.parametrize(
    ("url", "encoded"),
    [
        ("https://example.com/list?filter[status]=open&ids[]=1", "https://example.com/list?filter%5Bstatus%5D=open&ids%5B%5D=1"),
        ("https://example.com/a[1]#b[2]", "https://example.com/a%5B1%5D#b%5B2%5D"),
        ("http://[2001:db8::1]:8080/a[1]", "http://[2001:db8::1]:8080/a%5B1%5D"),
    ],
)
def test_digest_encoding_keeps_brackets_only_in_the_host(url, encoded):
    assert encode_digest_url(url) == encoded
    assert encode_digest_url(encoded) == encoded


def test_reference_link_with_brackets_survives_markdown_cleanup():
    url = encode_digest_url("https://example.com/list?ids[]=1")
    details = f'<details><summary>References</summary>\n<ul>\n<li><a href="{url}">Issues</a></li>\n</ul>\n</details>'
    assert "- [Issues](https://example.com/list?ids%5B%5D=1)" in clean_app_summary_markdown(details)
