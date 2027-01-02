import pytest

from src.ai.markdown_utils import clean_app_summary_markdown
from src.common.links import encode_digest_url, http_link


def test_http_link_returns_trimmed_raw_url():
    url = "HTTPS://example.com/Rust_(language)?a=1&b=2#section"
    assert http_link(f"  {url}\n") == url


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "/relative",
        "ftp://example.com",
        "https://",
        "https://example.com:bad",
        "https://example.com/a\nb",
        "https://:443/item",
        "https://:443",
        "http://:80/item",
    ],
)
def test_http_link_rejects_invalid_links(value):
    assert http_link(value) is None


@pytest.mark.parametrize(
    "value",
    [
        "https://example.com:443/item",
        "http://127.0.0.1/item",
        "https://[2001:db8::1]/item",
        "https://[2001:db8::1]:8443/item",
        "https://example.com/path?q=a%20b",
        "https://example.com/Rust_(language)?a=1&b=2#section",
        "https://例子.测试/item",
    ],
)
def test_http_link_keeps_hosts_ports_and_escaped_urls(value):
    assert http_link(value) == value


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


@pytest.mark.parametrize("url, expected", [
    ("https://example.org:bad/a", "Source"),
    ("https://:443/a", "Source"),
    ("mailto:news@example.org", "[Source](mailto:news@example.org)"),
    ("mailto:", "Source"),
    ("https://en.wikipedia.org/wiki/Python_(programming_language)", "[Source](https://en.wikipedia.org/wiki/Python_(programming_language))"),
    ("https://example.com/a(b(c)d)e", "[Source](https://example.com/a(b(c)d)e)"),
    ("https://example.com/a(b", "Source"),
    ("https://example.com/a)b", "Source"),
    ("https://example.com/a)b(c", "Source"),
    ("https://example.com/a)**bold**(b", "Source"),
    ("https://example.com/a(b)c)d(e", "Source"),
    ("mailto:a)b(c@example.com", "Source"),
])
def test_markdown_references_require_valid_http_links_or_mail_addresses(url, expected):
    details = f'<details><summary>References</summary><ul><li><a href="{url}">Source</a></li></ul></details>'
    assert clean_app_summary_markdown(details) == f"**References**\n\n- {expected}"


def test_markdown_references_prevent_link_breakout_from_inverted_parentheses():
    import markdown

    details = (
        '<details><summary>References</summary><ul>'
        '<li><a href="https://example.com/a)**bold**(b">Source</a></li>'
        '</ul></details>'
    )
    cleaned = clean_app_summary_markdown(details)
    rendered = markdown.markdown(cleaned)

    assert cleaned == "**References**\n\n- Source"
    assert "<a " not in rendered
    assert "<strong>bold</strong>" not in rendered


def test_clean_app_summary_markdown_unescapes_safe_url_entities_for_non_html_delivery():
    from src.ai.summarizer import _escape_markdown, _safe_url
    from src.services.wechat import format_markdown_for_wechat

    query_url = "https://en.wikipedia.org/w/index.php?title=Horizon&diff=2&oldid=1&copy=3&amp=1"
    apostrophe_url = "https://en.wikipedia.org/wiki/Conway's_Game_of_Life_(cellular_automaton)?oldid=1&diff=2"
    expected_apostrophe_url = encode_digest_url(apostrophe_url)
    literal_fragment_url = "https://example.com/?a=1&#x27;"
    prose_link = _escape_markdown("See [example](https://example.com/?a=1&b=2)")
    summary = (
        f"### [Changes]({_safe_url(query_url)}) ⭐️ 8.0/10\n\n"
        f"{prose_link} and R&amp;D.\n\n"
        f"rss · Wiki · Apr 24, 10:00 · [Discussion]({_safe_url(apostrophe_url)})\n\n"
        f'<details><summary>References</summary><ul><li><a href="{_safe_url(query_url)}">Diff</a></li></ul></details>'
    )

    cleaned = clean_app_summary_markdown(summary)
    assert f"### [Changes]({query_url}) ⭐️ 8.0/10" in cleaned
    assert f"[Discussion]({expected_apostrophe_url})" in cleaned
    assert f"- [Diff]({query_url})" in cleaned
    assert prose_link in cleaned
    assert "R&amp;D." in cleaned
    # Idempotent on already-plain URLs (must not turn &copy=3 into ©=3).
    assert clean_app_summary_markdown(cleaned) == cleaned
    # Single-pass unescaping must not double-unescape literal &amp;#x27; into '.
    assert (
        clean_app_summary_markdown(f"[Anchor]({_safe_url(literal_fragment_url)})")
        == f"[Anchor]({literal_fragment_url})"
    )
    # WeChat delivery shares the same link cleanup.
    wechat_text = format_markdown_for_wechat(summary)
    assert f"### [Changes]({query_url}) ⭐️ 8.0/10" in wechat_text
    assert f"[Discussion]({expected_apostrophe_url})" in wechat_text
    # HTML email path keeps Markdown link entities for the HTML renderer.
    html_ready = clean_app_summary_markdown(summary, html_entities=True)
    assert f"### [Changes]({_safe_url(query_url)}) ⭐️ 8.0/10" in html_ready
    assert f"[Discussion]({_safe_url(apostrophe_url)})" in html_ready
    # Never decode HTML tags or link delimiters in link destinations.
    untrusted = "[x](https://example.com/?a=1&lt;b&gt;&#x29;)"
    assert clean_app_summary_markdown(untrusted) == untrusted
