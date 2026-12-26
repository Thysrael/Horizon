"""Bluesky public AppView scraper implementation."""

from __future__ import annotations

import asyncio
import logging
import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, List, Optional
from urllib.parse import urljoin

import httpx

from .base import BaseScraper, FetchResult
from .. import __version__
from ..models import (
    BlueskyConfig,
    BlueskyKeywordConfig,
    BlueskyUserConfig,
    ContentItem,
    ProfileRoute,
    SourceType,
)

logger = logging.getLogger(__name__)

AUTHOR_FEED_XRPC = "xrpc/app.bsky.feed.getAuthorFeed"
SEARCH_POSTS_XRPC = "xrpc/app.bsky.feed.searchPosts"
POST_URL_BASE = "https://bsky.app"
DEFAULT_API_BASE = "https://public.api.bsky.app"
SEARCH_API_BASE = "https://api.bsky.app"
USER_AGENT = (
    f"Mozilla/5.0 (compatible; Horizon/{__version__}; +https://github.com/thysrael/horizon)"
)
MAX_PAGE_LIMIT = 100
MAX_RETRY_AFTER_SEC = 60


def _retry_after_seconds(value: Optional[str], now: Optional[datetime] = None) -> int:
    """Parse Retry-After delta-seconds or HTTP-date, defaulting to five seconds.

    Waits are capped at ``MAX_RETRY_AFTER_SEC`` so a huge or far-future
    Retry-After cannot stall a run.
    """
    if not value:
        return 5
    try:
        delay = max(0, int(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            current = now or datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            delay = max(0, math.ceil((retry_at - current).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            delay = 5
    return min(delay, MAX_RETRY_AFTER_SEC)


class BlueskyScraper(BaseScraper):
    """Scraper for public Bluesky posts via the ATProto AppView API."""

    SOURCE_TYPE = SourceType.BLUESKY

    def __init__(self, config: BlueskyConfig, http_client: httpx.AsyncClient):
        super().__init__(config.model_dump(), http_client)
        self.bluesky_config = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.bluesky_config.enabled:
            return result

        tasks = []
        for user_cfg in self.bluesky_config.users:
            if user_cfg.enabled and user_cfg.handle:
                tasks.append(
                    result.collect(user_cfg.handle, self._fetch_user(user_cfg, since))
                )
        for keyword_cfg in self.bluesky_config.keywords:
            query = keyword_cfg.query.strip()
            if keyword_cfg.enabled and query:
                tasks.append(
                    result.collect(
                        f"search:{query}", self._fetch_keyword(keyword_cfg, since)
                    )
                )

        if tasks:
            await asyncio.gather(*tasks)
        result.items = self._dedupe_items(result.items)
        return result

    async def _fetch_user(
        self, cfg: BlueskyUserConfig, since: datetime
    ) -> List[ContentItem]:
        params: dict[str, Any] = {
            "actor": cfg.handle,
            "limit": self._page_limit(cfg.fetch_limit),
            "filter": (
                "posts_no_replies" if cfg.exclude_replies else "posts_with_replies"
            ),
        }
        payload = await self._get_json(AUTHOR_FEED_XRPC, params, api_base=self._api_base())
        entries = payload.get("feed")
        if not isinstance(entries, list):
            raise ValueError("Bluesky returned an invalid author feed")
        return self._parse_entries(
            entries,
            since,
            fetch_limit=cfg.fetch_limit,
            min_likes=cfg.min_likes,
            exclude_replies=cfg.exclude_replies,
            exclude_reposts=cfg.exclude_reposts,
            profile=self._item_profile(cfg.profile),
        )

    async def _fetch_keyword(
        self, cfg: BlueskyKeywordConfig, since: datetime
    ) -> List[ContentItem]:
        params: dict[str, Any] = {
            "q": cfg.query.strip(),
            "limit": self._page_limit(cfg.fetch_limit),
            "sort": cfg.sort,
            "since": self._atproto_datetime(since),
        }
        if cfg.lang:
            params["lang"] = cfg.lang
        payload = await self._get_json(
            SEARCH_POSTS_XRPC, params, api_base=self._search_api_base()
        )
        posts = payload.get("posts")
        if not isinstance(posts, list):
            raise ValueError("Bluesky returned an invalid search result")
        return self._parse_entries(
            posts,
            since,
            fetch_limit=cfg.fetch_limit,
            min_likes=cfg.min_likes,
            exclude_replies=False,
            exclude_reposts=False,
            profile=self._item_profile(cfg.profile),
            query=cfg.query.strip(),
        )

    def _parse_entries(
        self,
        entries: list,
        since: datetime,
        *,
        fetch_limit: int,
        min_likes: int,
        exclude_replies: bool,
        exclude_reposts: bool,
        profile: ProfileRoute,
        query: Optional[str] = None,
    ) -> List[ContentItem]:
        since_utc = self._ensure_utc(since)
        items: List[ContentItem] = []
        for entry in entries:
            if len(items) >= max(fetch_limit, 0):
                break
            item = self._parse_entry(
                entry,
                since_utc,
                min_likes=min_likes,
                exclude_replies=exclude_replies,
                exclude_reposts=exclude_reposts,
                profile=profile,
                query=query,
            )
            if item:
                items.append(item)
        return items

    def _parse_entry(
        self,
        entry: Any,
        since: datetime,
        *,
        min_likes: int,
        exclude_replies: bool,
        exclude_reposts: bool,
        profile: ProfileRoute,
        query: Optional[str],
    ) -> Optional[ContentItem]:
        post, reason = self._unwrap_post(entry)
        if post is None:
            return None
        if exclude_reposts and self._is_repost(reason):
            return None

        record = post.get("record") if isinstance(post.get("record"), dict) else {}
        if exclude_replies and self._is_reply(record):
            return None

        uri = str(post.get("uri") or "").strip()
        rkey = self._rkey_from_uri(uri)
        if not uri or not rkey:
            return None

        published_at = self._parse_datetime(record.get("createdAt") or post.get("indexedAt"))
        if published_at is None or published_at < since:
            return None

        likes = self._as_int(post.get("likeCount"))
        if likes < min_likes:
            return None

        author = post.get("author") if isinstance(post.get("author"), dict) else {}
        handle = str(author.get("handle") or "").strip().lstrip("@")
        display_name = str(author.get("displayName") or "").strip() or None
        if not handle:
            handle = str(author.get("did") or "unknown").strip() or "unknown"

        text = str(record.get("text") or "").strip()
        embed = post.get("embed") if isinstance(post.get("embed"), dict) else record.get("embed")
        external = self._external_embed(embed)
        quoted = self._quoted_text(embed)
        external_title = (external.get("title") or "").strip() if external else ""
        title = self._make_title(text, fallback=external_title or quoted)
        if not title:
            return None

        content = self._build_content(text, external, quoted)
        url = f"{POST_URL_BASE}/profile/{handle}/post/{rkey}"
        metadata = {
            "handle": handle,
            "display_name": display_name,
            "likes": likes,
            "reposts": self._as_int(post.get("repostCount")),
            "replies": self._as_int(post.get("replyCount")),
            "external_url": (external.get("uri") or "").strip() or None if external else None,
        }
        if query:
            metadata["query"] = query

        try:
            return ContentItem(
                id=self._generate_id(SourceType.BLUESKY.value, "post", uri.removeprefix("at://")),
                source_type=self.SOURCE_TYPE,
                title=title,
                url=url,
                content=content,
                author=display_name or handle,
                published_at=published_at,
                profile=profile,
                metadata={key: value for key, value in metadata.items() if value is not None},
            )
        except Exception as exc:
            logger.warning("Skipping invalid Bluesky post %s: %s", uri, exc)
            return None

    async def _get_json(
        self, xrpc_path: str, params: dict[str, Any], *, api_base: str
    ) -> dict[str, Any]:
        url = urljoin(api_base.rstrip("/") + "/", xrpc_path)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        response = await self.client.get(
            url, params=params, headers=headers, follow_redirects=True
        )
        if response.status_code == 429:
            retry_after = _retry_after_seconds(response.headers.get("Retry-After"))
            logger.warning("Bluesky rate limited, retrying after %ds", retry_after)
            await asyncio.sleep(retry_after)
            response = await self.client.get(
                url, params=params, headers=headers, follow_redirects=True
            )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Bluesky returned an invalid response")
        return payload

    def _api_base(self) -> str:
        return (self.bluesky_config.api_base or DEFAULT_API_BASE).strip().rstrip("/")

    def _search_api_base(self) -> str:
        """Use api.bsky.app for search when the default public AppView is configured.

        Unauthenticated ``searchPosts`` on ``public.api.bsky.app`` is rejected
        with HTTP 403; ``api.bsky.app`` serves the same method without a session.
        A custom ``api_base`` is used for both author feeds and searches.
        """
        if self._api_base() == DEFAULT_API_BASE:
            return SEARCH_API_BASE
        return self._api_base()

    def _item_profile(self, profile: ProfileRoute) -> ProfileRoute:
        return profile if profile is not None else self.bluesky_config.profile

    @staticmethod
    def _page_limit(fetch_limit: int) -> int:
        return max(1, min(int(fetch_limit or 1), MAX_PAGE_LIMIT))

    @staticmethod
    def _dedupe_items(items: List[ContentItem]) -> List[ContentItem]:
        seen: set[str] = set()
        unique: List[ContentItem] = []
        for item in items:
            key = item.id
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        return unique

    @staticmethod
    def _unwrap_post(entry: Any) -> tuple[Optional[dict], Any]:
        if not isinstance(entry, dict):
            return None, None
        nested = entry.get("post")
        if isinstance(nested, dict) and (nested.get("uri") or nested.get("record")):
            return nested, entry.get("reason")
        return entry, entry.get("reason")

    @staticmethod
    def _is_repost(reason: Any) -> bool:
        if not isinstance(reason, dict):
            return False
        type_name = str(reason.get("$type") or "")
        return type_name.endswith("reasonRepost") or "reasonRepost" in type_name

    @staticmethod
    def _is_reply(record: dict) -> bool:
        return record.get("reply") is not None

    @staticmethod
    def _rkey_from_uri(uri: str) -> Optional[str]:
        if not uri:
            return None
        rkey = uri.rstrip("/").rsplit("/", 1)[-1].strip()
        return rkey or None

    @staticmethod
    def _external_embed(embed: Any) -> Optional[dict]:
        if not isinstance(embed, dict):
            return None
        media = embed.get("media")
        if isinstance(media, dict):
            nested = BlueskyScraper._external_embed(media)
            if nested:
                return nested
        external = embed.get("external")
        return external if isinstance(external, dict) else None

    @staticmethod
    def _quoted_text(embed: Any) -> Optional[str]:
        if not isinstance(embed, dict):
            return None
        record = embed.get("record")
        if not isinstance(record, dict):
            return None
        view = record.get("record") if isinstance(record.get("record"), dict) else record
        value = view.get("value") if isinstance(view, dict) else None
        if not isinstance(value, dict):
            value = view.get("record") if isinstance(view, dict) else None
        if isinstance(value, dict):
            text = str(value.get("text") or "").strip()
            return text or None
        return None

    @staticmethod
    def _build_content(
        text: str, external: Optional[dict], quoted: Optional[str]
    ) -> Optional[str]:
        parts: List[str] = []
        if text:
            parts.append(text)
        if external:
            embed_parts = [
                str(external.get("title") or "").strip(),
                str(external.get("description") or "").strip(),
                str(external.get("uri") or "").strip(),
            ]
            embed_text = "\n".join(part for part in embed_parts if part)
            if embed_text:
                parts.append(embed_text)
        if quoted:
            parts.append(quoted)
        return "\n\n".join(parts) or None

    @staticmethod
    def _make_title(text: str, fallback: str = "") -> str:
        body = (text or "").strip()
        if not body:
            first_fallback = (fallback or "").strip().split("\n", 1)[0].strip()
            return first_fallback
        first_line = body.split("\n", 1)[0].strip()
        if len(first_line) <= 80:
            return first_line
        match = re.search(r"[.!?。！？]", first_line[:80])
        if match:
            return first_line[: match.end()]
        return first_line[:80]

    @staticmethod
    def _as_int(value: Any, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _parse_datetime(value: Any) -> Optional[datetime]:
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return BlueskyScraper._ensure_utc(parsed)

    @staticmethod
    def _atproto_datetime(moment: datetime) -> str:
        utc = BlueskyScraper._ensure_utc(moment)
        return utc.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    @staticmethod
    def _ensure_utc(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            return moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc)
