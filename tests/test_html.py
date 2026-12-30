import feedparser
import pytest

from src.common.html import feed_field, html_to_text


@pytest.mark.parametrize("html, expected", [
    ("<p>A</p>\n<p>B</p>", "A\n\nB"),
    ("<div>A</div>   <p>B</p>", "A\n\nB"),
    ("<p>A</p>\n  <pre>  x\n\n    y</pre>", "A\n\n  x\n\n    y"),
    ("<pre><code>    indented\n    second</code></pre>", "    indented\n    second"),
    ("<p>Example<br>next line</p><pre>def f():\n    return 1</pre>", "Example\nnext line\n\ndef f():\n    return 1"),
    ("<b>News</b> from AT&T", "News from AT&T"),
    ("<dl><dt>Version</dt>\n  <dd><b>2</b>.0</dd></dl>", "Version\n\n2.0"),
    ("/search?a=1&lang", "/search?a=1&lang"),
    ("<p>News</p><style>.x { color: red; }</style><p>More</p>", "News\n\nMore"),
    ("<p>News</p><script>var tracker = 1;</script><p>More</p>", "News\n\nMore"),
])
def test_html_to_text(html, expected):
    assert html_to_text(html) == expected


def test_rss_description_list_keeps_terms_and_values_separate():
    entry = feedparser.parse(
        '<rss version="2.0"><channel><item><description><![CDATA['
        '<dl><dt>Version</dt><dd>2.0</dd><dt>Status</dt><dd>Stable</dd></dl>'
        ']]></description></item></channel></rss>'
    ).entries[0]

    assert feed_field(entry, "summary") == "Version\n\n2.0\n\nStatus\n\nStable"


@pytest.mark.parametrize("media_type, expected", [
    ("html", "Read the docs"),
    ("text", "<p>Read <b>the</b> docs</p>"),
])
def test_summary_copied_from_content_keeps_its_type(media_type, expected):
    entry = feedparser.parse(
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
        f'<content type="{media_type}">&lt;p&gt;Read &lt;b&gt;the&lt;/b&gt; docs&lt;/p&gt;</content>'
        "</entry></feed>"
    ).entries[0]

    assert feed_field(entry, "summary") == expected
