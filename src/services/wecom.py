"""WeCom (企业微信) group robot message helpers."""

from __future__ import annotations

import json
import re
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# https://developer.work.weixin.qq.com/document/path/99110
WECOM_MARKDOWN_BYTE_LIMIT = 4096
# template_card horizontal_content_list holds up to 6 rows.
WECOM_CARD_MAX_ROWS = 6
# Leave room for the digest link/attachment row and optional group rows.
WECOM_CARD_MAX_HEADLINES = 3

DEFAULT_MARKDOWN_BODY: dict[str, Any] = {
    "msgtype": "markdown",
    "markdown": {"content": "#{message_title}\n\n#{summary}"},
}


def template_card_payload(card: dict[str, Any]) -> dict[str, Any]:
    return {"msgtype": "template_card", "template_card": card}


def build_digest_card(
    *,
    title: str,
    desc: str,
    headlines: list[dict[str, str]],
    digest_label: str,
    read_digest_text: str,
    published_url: Optional[str] = None,
    attachment_name: Optional[str] = None,
    attachment_media_id: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Build one ``text_notice`` card for a digest that does not fit in a markdown message.

    ``headlines`` entries need ``title`` and ``url``. With ``published_url`` the
    card opens the hosted digest and no attachment is needed; otherwise the
    uploaded markdown file is listed with ``type: 2`` and ``media_id``.

    WeCom requires ``card_action`` on ``text_notice`` cards and rejects an empty
    URL (errcode 42028). Without a hosted digest the card action falls back to
    the first headline's URL, so the card stays tappable.
    """
    rows = [
        {"keyname": f"#{index}", "value": headline["title"], "type": 0}
        for index, headline in enumerate(
            headlines[:WECOM_CARD_MAX_HEADLINES], start=1
        )
    ]
    if published_url:
        rows.append(
            {
                "keyname": digest_label,
                "value": read_digest_text,
                "type": 1,
                "url": published_url,
            }
        )
        action_url = published_url
    elif attachment_name and attachment_media_id:
        rows.append(
            {
                "keyname": digest_label,
                "value": attachment_name,
                "type": 2,
                "media_id": attachment_media_id,
            }
        )
        action_url = headlines[0]["url"] if headlines else None
    else:
        return None
    if not action_url:
        return None
    return template_card_payload(
        {
            "card_type": "text_notice",
            "main_title": {"title": title, "desc": desc},
            "horizontal_content_list": rows[:WECOM_CARD_MAX_ROWS],
            "card_action": {"type": 1, "url": action_url},
        }
    )


def upload_media_url(webhook_url: str, media_type: str = "file") -> Optional[str]:
    """Derive the upload_media endpoint from a group robot webhook URL."""
    parts = urlsplit(webhook_url)
    if not parts.scheme or not parts.netloc or "/webhook/send" not in parts.path:
        return None
    path = parts.path.replace("/webhook/send", "/webhook/upload_media", 1)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "type"]
    query.append(("type", media_type))
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query), ""))


def markdown_content(payload: Any) -> Optional[str]:
    """Return the content string from a rendered WeCom markdown payload."""
    if not isinstance(payload, dict) or payload.get("msgtype") != "markdown":
        return None
    markdown = payload.get("markdown")
    if isinstance(markdown, dict) and isinstance(markdown.get("content"), str):
        return markdown["content"]
    return None


def markdown_content_from_body(body: str) -> Optional[str]:
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        return None
    return markdown_content(payload)


def markdown_byte_length(content: str) -> int:
    return len(content.encode("utf-8"))


def exceeds_markdown_limit(content: str) -> bool:
    return markdown_byte_length(content) > WECOM_MARKDOWN_BYTE_LIMIT


def digest_filename(variables: dict[str, Any]) -> str:
    date = str(variables.get("date") or "").strip() or "digest"
    language = str(variables.get("language") or "").strip()
    suffix = f"-{language}" if language else ""
    return f"Horizon-{date}{suffix}.md"


def published_digest_url(template: Optional[str], variables: dict[str, Any]) -> Optional[str]:
    """Render a published digest URL template.

    Besides the message variables (``#{date}``, ``#{language}``) the template
    can use ``#{year}``, ``#{month}`` and ``#{day}`` split from ``date``, which
    matches Jekyll's default post URL layout (``/YYYY/MM/DD/summary-zh.html``).
    """
    if not template or not template.strip():
        return None
    placeholders = dict(variables)
    date = str(variables.get("date") or "").strip()
    parts = date.split("-")
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        placeholders.setdefault("year", parts[0])
        placeholders.setdefault("month", parts[1])
        placeholders.setdefault("day", parts[2])
    rendered = _render_placeholders(template.strip(), placeholders)
    if "#{" in rendered or not rendered.startswith(("http://", "https://")):
        return None
    return rendered


def safe_headline_url(value: object) -> Optional[str]:
    """Return the item URL for a card headline when it is a public http(s) link."""
    raw = str(value or "").strip()
    if not raw:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return None
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return raw


def _render_placeholders(template: str, variables: dict[str, Any]) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        value = variables.get(key)
        return str(value) if value is not None else match.group(0)

    return re.sub(r"#\{(\w+)\}", replace, template)
