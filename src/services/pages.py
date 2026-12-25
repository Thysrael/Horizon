"""Write a daily digest as a Jekyll post for GitHub Pages."""

import re
from pathlib import Path

from ..storage.manager import safe_output_path


_JEKYLL_ENDRAW_RE = re.compile(r"\{%-?\s*endraw\s*-?%\}", re.IGNORECASE)


def _escape_jekyll_liquid(content: str) -> str:
    """Wrap the body in raw tags, rendering embedded endraw tags literally."""
    if not content:
        return content
    escaped = _JEKYLL_ENDRAW_RE.sub(
        lambda match: "{% endraw %}{{ '{%' }}" + match.group(0)[2:] + "{% raw %}",
        content,
    )
    return "{% raw %}\n" + escaped + "\n{% endraw %}\n"


def save_pages_post(summary: str, date: str, lang: str) -> Path:
    posts = Path("docs/_posts")
    posts.mkdir(parents=True, exist_ok=True)
    path = safe_output_path(posts, f"{date}-summary-{lang}.md")
    front_matter = (
        "---\n"
        "layout: default\n"
        f'title: "Horizon Summary: {date} ({lang.upper()})"\n'
        f"date: {date}\n"
        f"lang: {lang}\n"
        "---\n\n"
    )

    # Jekyll already displays the title from the front matter.
    heading, newline, body = summary.partition("\n")
    if newline and heading.startswith("# "):
        summary = body.strip()
    path.write_text(front_matter + _escape_jekyll_liquid(summary), encoding="utf-8")
    return path
