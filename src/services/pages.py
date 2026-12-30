"""Write a daily digest as a Jekyll post for GitHub Pages."""

import html
import re
from pathlib import Path

from ..ai.localization import is_rtl
from ..storage.manager import safe_output_path


_JEKYLL_ENDRAW_RE = re.compile(r"\{%-?\s*endraw\s*-?%\}", re.IGNORECASE)


def style_metadata_line(role: str, text: str) -> str:
    """Attach a kramdown block class without changing inline Markdown or RTL text."""
    return f"{text}\n{{: .{role}-line}}"


def _escape_jekyll_liquid(content: str) -> str:
    """Wrap the body in raw tags, rendering embedded endraw tags literally."""
    if not content:
        return content
    escaped = _JEKYLL_ENDRAW_RE.sub(
        lambda match: "{% endraw %}{{ '{%' }}" + match.group(0)[2:] + "{% raw %}",
        content,
    )
    return "{% raw %}\n" + escaped + "\n{% endraw %}\n"


def _pages_post_body(content: str, language: str) -> str:
    """The body of a GitHub Pages post, laid out right to left when the language needs it."""
    body = _escape_jekyll_liquid(content)
    if not is_rtl(language):
        return body
    # markdown="1" makes kramdown keep parsing Markdown inside the block.
    return f'<div dir="rtl" lang="{html.escape(language)}" markdown="1">\n\n{body}\n</div>\n'


def save_pages_post(summary: str, date: str, lang: str) -> Path:
    posts = Path("docs/_posts")
    posts.mkdir(parents=True, exist_ok=True)
    path = safe_output_path(posts, f"{date}-summary-{lang}.md")
    front_matter = (
        "---\n"
        "layout: default\n"
        f'title: "Horizon Summary: {date} ({lang.upper()})"\n'
        f"date: {date}\n"
        f'lang: "{lang}"\n'  # The quotes stop YAML from reading Norwegian "no" as false.
        "---\n\n"
    )

    # Jekyll already displays the title from the front matter.
    heading, newline, body = summary.partition("\n")
    if newline and heading.startswith("# "):
        summary = body.strip()
    path.write_text(front_matter + _pages_post_body(summary, lang), encoding="utf-8")
    return path
