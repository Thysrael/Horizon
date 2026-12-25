"""WeCom (企业微信) group robot message helpers."""

from __future__ import annotations

import json
from typing import Any, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# https://developer.work.weixin.qq.com/document/path/99110
WECOM_MARKDOWN_BYTE_LIMIT = 4096

DEFAULT_MARKDOWN_BODY: dict[str, Any] = {
    "msgtype": "markdown",
    "markdown": {"content": "#{message_title}\n\n#{summary}"},
}


def markdown_payload(content: str) -> dict[str, Any]:
    return {"msgtype": "markdown", "markdown": {"content": content}}


def file_payload(media_id: str) -> dict[str, Any]:
    return {"msgtype": "file", "file": {"media_id": media_id}}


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
