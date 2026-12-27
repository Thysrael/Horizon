import pytest

from src.common.html import html_to_text


@pytest.mark.parametrize("html, expected", [
    ("<p>A</p>\n<p>B</p>", "A\n\nB"),
    ("<div>A</div>   <p>B</p>", "A\n\nB"),
    ("<p>A</p>\n  <pre>  x\n\n    y</pre>", "A\n\n  x\n\n    y"),
    ("<pre><code>    indented\n    second</code></pre>", "    indented\n    second"),
    ("<p>Example<br>next line</p><pre>def f():\n    return 1</pre>", "Example\nnext line\n\ndef f():\n    return 1"),
    ("<b>News</b> from AT&T", "News from AT&T"),
    ("/search?a=1&lang", "/search?a=1&lang"),
])
def test_html_to_text(html, expected):
    assert html_to_text(html) == expected
