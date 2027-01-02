"""Utilities for normalizing app-generated Markdown."""

import html
import re
from functools import partial
from urllib.parse import urlsplit

from ..common.links import http_link


_DETAILS_RE = re.compile(
    r"<details>\s*<summary>(.*?)</summary>\s*(.*?)\s*</details>",
    re.IGNORECASE | re.DOTALL,
)
_ANCHOR_LINK_RE = re.compile(
    r"^\s*<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>\s*$",
    re.IGNORECASE | re.DOTALL,
)
_LI_RE = re.compile(r"<li>\s*(.*?)\s*</li>", re.IGNORECASE | re.DOTALL)
_ANCHOR_ID_RE = re.compile(
    r"<a\s+[^>]*id=[\"'][^\"']+[\"'][^>]*>\s*</a>", re.IGNORECASE
)
# An entry of the summarizer's item list, such as "1. [Title](#item-news-1) ⭐️ 8.0/10".
_ITEM_LIST_LINK_RE = re.compile(r"^(\d+\. )\[(.+)\]\(#item-[\w-]+\)(?= \u2b50)", re.MULTILINE)
_LINK_URL_RE = re.compile(r"(?<=\]\()https?://[^\s)]+", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MARKDOWN_SPECIAL_RE = re.compile(r"([\\`*_{}\[\]<>()#+!|])")
# A backslash escape of punctuation, as the summarizer (or a model) writes it.
MARKDOWN_BACKSLASH_RE = re.compile(r"\\([\\`*_{}\[\]()<>#!|+.-])")
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_UNSAFE_MARKDOWN_URL_CHAR_RE = re.compile(r"[\s<>\[\]\\]")


def _strip_html_tags(value: str) -> str:
    """Remove simple HTML tags and decode HTML entities."""
    return html.unescape(_HTML_TAG_RE.sub("", value)).strip()


def _escape_markdown_text(value: str, *, html_entities: bool = False) -> str:
    """Escape user-controlled text before embedding it in generated Markdown.

    With html_entities, <, > and & are written as entities.
    """
    clean_value = re.sub(r"\s+", " ", value).strip()
    if html_entities:
        clean_value = html.escape(clean_value, quote=False)
    return _MARKDOWN_SPECIAL_RE.sub(r"\\\1", clean_value)


def _has_balanced_parentheses(value: str) -> bool:
    """Return True when every '(' and ')' is properly nested."""
    depth = 0
    for char in value:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _is_safe_markdown_link_url(value: str) -> bool:
    """Return True when a URL can be emitted as an active Markdown link."""
    if _CONTROL_CHAR_RE.search(value):
        return False
    if _UNSAFE_MARKDOWN_URL_CHAR_RE.search(value):
        return False
    if not _has_balanced_parentheses(value):
        return False

    if value.lower().startswith("mailto:"):
        try:
            return bool(urlsplit(value).path)
        except ValueError:
            return False
    return http_link(value) is not None


def _convert_details_to_markdown(value: str, *, html_entities: bool = False) -> str:
    """Convert HTML details blocks into plain Markdown sections."""

    escape = partial(_escape_markdown_text, html_entities=html_entities)

    def _replace(match: re.Match) -> str:
        title = escape(_strip_html_tags(match.group(1)) or "References")
        body = match.group(2)
        items: list[str] = []

        for item in _LI_RE.findall(body):
            link_match = _ANCHOR_LINK_RE.match(item)
            if link_match:
                href, label = link_match.groups()
                clean_label = _strip_html_tags(label)
                escaped_label = escape(clean_label)
                clean_href = html.unescape(href).strip()
                if escaped_label and clean_href and _is_safe_markdown_link_url(clean_href):
                    items.append(f"- [{escaped_label}]({clean_href})")
                elif escaped_label:
                    items.append(f"- {escaped_label}")
                continue

            clean_item = escape(_strip_html_tags(item))
            if clean_item:
                items.append(f"- {clean_item}")

        if not items:
            fallback = escape(_strip_html_tags(body))
            return f"**{title}**\n\n{fallback}" if fallback else f"**{title}**"

        return f"**{title}**\n\n" + "\n".join(items)

    return _DETAILS_RE.sub(_replace, value)


def _unescape_link_url(match: re.Match[str]) -> str:
    """Decode only the entities _safe_url() introduces on an already-encoded URL."""
    # Unescape &#x27; before &amp; so literal &amp;#x27; does not double-unescape.
    return match.group(0).replace("&#x27;", "'").replace("&amp;", "&")


def clean_app_summary_markdown(value: str, *, html_entities: bool = False) -> str:
    """Flatten app-generated HTML snippets embedded in summary Markdown.

    Unknown raw HTML is intentionally left in place so callers can choose their
    own safety boundary. Email, for example, escapes after this cleanup step.
    html_entities is for renderers that show the backslash of \\<, such as
    Python-Markdown, and decode HTML entities in Markdown link destinations.
    """
    value = _ANCHOR_ID_RE.sub("", value)
    # Without the anchors, the item list would link nowhere: keep only the titles.
    value = _ITEM_LIST_LINK_RE.sub(r"\1\2", value)
    if not html_entities:
        # Non-HTML renderers (webhooks, Feishu cards, WeChat, plain-text email)
        # do not decode HTML entities inside Markdown link destinations.
        value = _LINK_URL_RE.sub(_unescape_link_url, value)
    return _convert_details_to_markdown(value, html_entities=html_entities)
