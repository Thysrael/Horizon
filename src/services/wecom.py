"""WeCom (企业微信) group robot message helpers."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from ..ai.localization import get_labels
from ..ai.summarizer import DailySummarizer
from ..models import ContentItem

# https://developer.work.weixin.qq.com/document/path/99110
WECOM_MARKDOWN_BYTE_LIMIT = 4096
# Keep the card compact and leave room for the digest link or attachment.
WECOM_CARD_MAX_HEADLINES = 3

DEFAULT_MARKDOWN_BODY: dict[str, Any] = {
    "msgtype": "markdown",
    "markdown": {"content": "#{message_title}\n\n#{summary}"},
}


@dataclass(frozen=True)
class DigestCard:
    """The preview and the actual message differ only in the uploaded media ID."""

    title: str
    desc: str
    headlines: list[dict[str, str]]
    digest_label: str
    read_digest_text: str
    published_url: str | None
    filename: str | None

    def render(self, media_id: str = "<uploaded media_id>") -> str | None:
        action_url = self.published_url or (self.headlines[0]["url"] if self.headlines else None)
        if not action_url:
            return None
        rows = [
            {"keyname": f"#{index}", "value": headline["title"], "type": 0}
            for index, headline in enumerate(self.headlines, start=1)
        ]
        if self.published_url:
            rows.append({
                "keyname": self.digest_label, "value": self.read_digest_text,
                "type": 1, "url": self.published_url,
            })
        else:
            rows.append({
                "keyname": self.digest_label, "value": self.filename,
                "type": 2, "media_id": media_id,
            })
        card = {
            "card_type": "text_notice",
            "main_title": {"title": self.title, "desc": self.desc},
            "horizontal_content_list": rows,
            "card_action": {"type": 1, "url": action_url},
        }
        return json.dumps({"msgtype": "template_card", "template_card": card}, ensure_ascii=False)

    def upload_options(self, summary: str, headers: dict[str, str]) -> dict[str, Any]:
        """Keep proxy headers but let HTTPX set the multipart content type and boundary."""
        return {
            "headers": {k: v for k, v in headers.items() if k.lower() != "content-type"},
            "files": {"media": (self.filename, summary.encode("utf-8"), "text/markdown; charset=utf-8")},
        }


def build_digest_card(
    variables: dict[str, Any],
    items: list[ContentItem],
    summarizer: DailySummarizer,
    published_template: str | None,
) -> DigestCard:
    lang = variables["language"]
    labels = get_labels(lang)
    published = published_digest_url(published_template, variables)
    headlines = [
        {"title": entry.title, "url": url}
        for group in summarizer.build_view(items, lang).groups
        for entry in group.items
        if (url := safe_headline_url(entry.item.url))
    ]
    return DigestCard(
        title=variables["message_title"],
        desc=labels["overview_selected"].format(
            selected=variables["important_items"], total=variables["all_items"],
        ),
        headlines=headlines[:WECOM_CARD_MAX_HEADLINES],
        digest_label=labels["card_digest_label"],
        read_digest_text=labels["card_read_text"],
        published_url=published,
        filename=None if published else digest_filename(variables),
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


def needs_card(body: str | None) -> bool:
    """Check the final Markdown content, leaving custom non-Markdown bodies alone."""
    if not body:
        return False
    try:
        payload = json.loads(body)
    except ValueError:
        return False
    if not isinstance(payload, dict) or payload.get("msgtype") != "markdown":
        return False
    markdown = payload.get("markdown")
    content = markdown.get("content") if isinstance(markdown, dict) else None
    return isinstance(content, str) and len(content.encode("utf-8")) > WECOM_MARKDOWN_BYTE_LIMIT


def uploaded_media_id(body: str) -> str | None:
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("errcode") not in (0, None):
        return None
    media_id = data.get("media_id")
    return media_id if isinstance(media_id, str) and media_id.strip() else None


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
