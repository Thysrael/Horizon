"""Shared operations for social feeds; each scraper owns its API and post format."""

import asyncio
import re
from collections.abc import Awaitable
from datetime import datetime
from typing import Any

from ..models import ContentItem, profile_route_key
from .base import FetchResult

FeedRequest = tuple[str, Awaitable[list[ContentItem]]]


async def collect_feeds(targets: list[FeedRequest]) -> FetchResult:
    """Fetch concurrently, keeping the first configured match per post and profile."""
    result = FetchResult()
    pages = await asyncio.gather(*(request for _, request in targets), return_exceptions=True)
    unique = {}
    for (name, _), page in zip(targets, pages, strict=True):
        if isinstance(page, Exception):
            result.fail(name, page)
            continue
        if isinstance(page, BaseException):
            raise page
        result.successful += 1
        for item in page:
            unique.setdefault((item.id, profile_route_key(item.profile)), item)
    result.items = list(unique.values())
    return result


def repost_metadata(original: datetime | None, reposted: datetime | None) -> dict[str, str]:
    """Keep the two timestamps independent; never invent a missing date."""
    dates = {}
    if original is not None:
        dates["original_published_at"] = original.isoformat()
    if reposted is not None:
        dates["reposted_at"] = reposted.isoformat()
    return dates


def post_title(text: str, fallback: str = "", *, cjk_only: bool = False) -> str:
    """Shorten long first lines without splitting version numbers or handles."""
    line = (text.strip() or fallback.strip()).partition("\n")[0].strip()
    if len(line) <= 80:
        return line
    # A period does not end the title in an ellipsis, in dotted initials such as
    # "U.S.", or after a first fragment as short as "Dr.".
    end = r"(?:[!?]|(?<=.{5})(?<!\.)(?<!\.\w)\.)(?![\w.!?])"
    pattern = r"[。！？]" if cjk_only else rf"{end}|[。！？]"
    match = re.search(pattern, line)
    return line[:match.end()] if match and match.end() <= 80 else line[:80]


def tweet_title(username: str, text: str) -> str:
    preview = text[:50].replace("\n", " ").strip()
    return f"@{username}: {preview}" + ("..." if len(text) > 50 else "")


def card_text(card: dict, url: str) -> str:
    parts = (str(card.get("title") or "").strip(), str(card.get("description") or "").strip(), url)
    return "\n".join(filter(None, parts))


def join_field(entries: Any, key: str) -> str:
    """Join one text field of an API list, such as poll options or image descriptions."""
    if not isinstance(entries, list):
        return ""
    values = (str(entry.get(key) or "").strip() for entry in entries if isinstance(entry, dict))
    return "\n".join(filter(None, values))


def quoted_post(author: str, text: str) -> str:
    """Label the text of a quoted post, so that it does not read as the author's own words."""
    if not text:
        return ""
    return f"Quoted post by @{author}:\n{text}" if author else f"Quoted post:\n{text}"


def add_media_description(content: str, description: str) -> str:
    """Append image or video descriptions, labeled when the post has other text."""
    if content and description:
        return f"{content}\n\nMedia description:\n{description}"
    return content or description


def count_or_zero(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0
