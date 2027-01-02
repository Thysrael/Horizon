"""Bluesky public AppView scraper implementation."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any
from urllib.parse import urljoin

import httpx
from pydantic import ValidationError

from .. import __version__
from ..common.datetime import ensure_utc, parse_timestamp
from ..common.links import http_link
from ..models import (
    BlueskyConfig,
    BlueskyKeywordConfig,
    BlueskyUserConfig,
    ContentItem,
    SourceType,
)
from .base import BaseScraper, FetchResult
from .social import (
    FeedRequest,
    add_media_description,
    card_text,
    collect_feeds,
    count_or_zero,
    join_field,
    post_title,
    quoted_post,
    repost_metadata,
)

logger = logging.getLogger(__name__)

AUTHOR_FEED_XRPC = "xrpc/app.bsky.feed.getAuthorFeed"
SEARCH_POSTS_XRPC = "xrpc/app.bsky.feed.searchPosts"
POST_URL_BASE = "https://bsky.app"
DEFAULT_API_BASE = "https://public.api.bsky.app"
SEARCH_API_BASE = "https://api.bsky.app"
USER_AGENT = f"Mozilla/5.0 (compatible; Horizon/{__version__}; +https://github.com/thysrael/horizon)"
MAX_PAGE_LIMIT = 100


Target = BlueskyUserConfig | BlueskyKeywordConfig


class BlueskyScraper(BaseScraper):
    """Scraper for public Bluesky posts via the ATProto AppView API."""

    SOURCE_TYPE = SourceType.BLUESKY

    def __init__(self, config: BlueskyConfig, http_client: httpx.AsyncClient):
        super().__init__(config.model_dump(), http_client)
        self.bluesky_config = config

    async def fetch(self, since: datetime) -> FetchResult:
        if not self.bluesky_config.enabled:
            return FetchResult()

        since = ensure_utc(since)
        targets: list[FeedRequest] = [
            (user.handle, self._fetch_target(user, since))
            for user in self.bluesky_config.users if user.enabled and user.handle
        ]
        targets.extend(
            (f"search:{keyword.query.strip()}", self._fetch_target(keyword, since))
            for keyword in self.bluesky_config.keywords if keyword.enabled and keyword.query.strip()
        )
        return await collect_feeds(targets)

    async def _fetch_target(self, cfg: Target, since: datetime) -> list[ContentItem]:
        if cfg.fetch_limit <= 0:
            return []
        base = self.bluesky_config.api_base.strip().rstrip("/") or DEFAULT_API_BASE
        params: dict[str, Any] = {}
        if isinstance(cfg, BlueskyUserConfig):
            method, field = AUTHOR_FEED_XRPC, "feed"
            params["actor"] = cfg.handle
            params["filter"] = "posts_no_replies" if cfg.exclude_replies else "posts_with_replies"
        else:
            # The public AppView rejects anonymous searches, but not author feeds.
            if base == DEFAULT_API_BASE:
                base = SEARCH_API_BASE
            method, field = SEARCH_POSTS_XRPC, "posts"
            params.update(
                q=cfg.query.strip(),
                sort=cfg.sort,
                since=since.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            )
            if cfg.lang:
                params["lang"] = cfg.lang

        items: list[ContentItem] = []
        inspected = 0
        while inspected < cfg.fetch_limit:
            params["limit"] = min(cfg.fetch_limit - inspected, MAX_PAGE_LIMIT)
            try:
                payload = await self._get_json(method, params, api_base=base)
            except httpx.HTTPError as exc:
                if "cursor" not in params:
                    raise
                # Keep the pages already read.
                logger.warning("Bluesky paging stopped after %d posts: %s", inspected, exc)
                break
            entries = payload.get(field)
            if not isinstance(entries, list):
                raise TypeError(f"Bluesky returned invalid {field}")
            # Short pages can still have a cursor. Count posts before local filtering.
            inspected += len(entries)
            for entry in entries:
                item = self._parse_entry(entry, since, cfg)
                if item:
                    items.append(item)
                    if len(items) >= cfg.fetch_limit:
                        return items

            cursor = payload.get("cursor")
            if cfg.fetch_limit <= MAX_PAGE_LIMIT or not entries or not cursor or cursor == params.get("cursor"):
                break
            # Author feeds run from new to old, so nothing further is in the window.
            if isinstance(cfg, BlueskyUserConfig) and self._before(entries[-1], since):
                break
            params["cursor"] = cursor
        return items

    @staticmethod
    def _before(entry: Any, since: datetime) -> bool:
        """Whether an author feed entry was posted, or reposted, before the window."""
        if not isinstance(entry, dict):
            return False
        reason = entry.get("reason") if isinstance(entry.get("reason"), dict) else {}
        post = entry.get("post") if isinstance(entry.get("post"), dict) else {}
        placed_at = parse_timestamp(reason.get("indexedAt") or post.get("indexedAt"))
        return placed_at is not None and placed_at < since

    def _parse_entry(self, entry: Any, since: datetime, cfg: Target) -> ContentItem | None:
        if not isinstance(entry, dict):
            return None
        post = entry.get("post", entry)
        if not isinstance(post, dict):
            return None
        record = post.get("record") if isinstance(post.get("record"), dict) else {}
        reason = entry.get("reason")
        is_repost = isinstance(reason, dict) and "reasonRepost" in str(reason.get("$type"))
        if isinstance(cfg, BlueskyUserConfig):
            if cfg.exclude_reposts and is_repost:
                return None
            if cfg.exclude_replies and record.get("reply") is not None:
                return None

        uri = str(post.get("uri") or "").strip()
        rkey = uri.rstrip("/").rsplit("/", 1)[-1].strip()
        if not rkey:
            return None

        # An older post reposted within the window is new to this feed.
        reposted_at = parse_timestamp(reason.get("indexedAt")) if is_repost else None
        created_at = record.get("createdAt")
        published_at = reposted_at or parse_timestamp(created_at or post.get("indexedAt"))
        if published_at is None or published_at < since:
            return None

        likes = count_or_zero(post.get("likeCount"))
        if likes < cfg.min_likes:
            return None

        author = post.get("author") if isinstance(post.get("author"), dict) else {}
        handle = str(author.get("handle") or "").strip().lstrip("@")
        display_name = str(author.get("displayName") or "").strip() or None
        # AppView uses handle.invalid when the author's handle no longer resolves.
        if not handle or handle.lower() == "handle.invalid":
            handle = str(author.get("did") or "unknown").strip() or "unknown"

        raw_text = str(record.get("text") or "").strip()
        embed = post.get("embed") if isinstance(post.get("embed"), dict) else record.get("embed")
        external = self._external_embed(embed) or {}
        card_url = str(external.get("uri") or "").strip()
        text = self._append_missing_links(raw_text, record.get("facets"), card_url)
        quote_author, quoted = self._quote(embed)
        alt_text = self._alt_text(embed)
        external_title = str(external.get("title") or "").strip()
        title = post_title(raw_text, fallback=external_title or quoted) or post_title(alt_text)
        if not title:
            return None

        parts = (text, card_text(external, card_url), quoted_post(quote_author, quoted))
        content = "\n\n".join(filter(None, parts))
        content = add_media_description(content, alt_text)
        url = f"{POST_URL_BASE}/profile/{handle}/post/{rkey}"
        metadata = {
            "handle": handle,
            "display_name": display_name,
            "likes": likes,
            "reposts": count_or_zero(post.get("repostCount")),
            "replies": count_or_zero(post.get("replyCount")),
            "external_url": card_url or None,
            "category": cfg.category,
        }
        if is_repost:
            metadata.update(repost_metadata(parse_timestamp(created_at), reposted_at))
        if isinstance(cfg, BlueskyKeywordConfig):
            metadata["query"] = cfg.query.strip()

        try:
            return ContentItem(
                id=self._generate_id(SourceType.BLUESKY.value, "post", uri.removeprefix("at://")),
                source_type=self.SOURCE_TYPE,
                title=title,
                url=url,
                content=content,
                author=display_name or handle,
                published_at=published_at,
                profile=cfg.profile if cfg.profile is not None else self.bluesky_config.profile,
                metadata={key: value for key, value in metadata.items() if value is not None},
            )
        except ValidationError as exc:
            logger.warning("Skipping invalid Bluesky post %s: %s", uri, exc)
            return None

    async def _get_json(self, xrpc_path: str, params: dict[str, Any], *, api_base: str) -> dict[str, Any]:
        url = urljoin(api_base.rstrip("/") + "/", xrpc_path)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        response = await self._get_with_retry(url, params=params, headers=headers)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise TypeError("Bluesky returned an invalid response")
        return payload

    @staticmethod
    def _external_embed(embed: Any) -> dict | None:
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
    def _alt_text(embed: Any) -> str:
        """Return the author's descriptions of the attached images or video."""
        if not isinstance(embed, dict):
            return ""
        media = embed.get("media") if isinstance(embed.get("media"), dict) else embed
        if media.get("$type") in ("app.bsky.embed.gallery", "app.bsky.embed.gallery#view"):
            return join_field(media.get("items"), "alt")
        images = media.get("images")
        return join_field(images if isinstance(images, list) else [media], "alt")

    @staticmethod
    def _quote(embed: Any) -> tuple[str, str]:
        """Return the author and text of a quoted post."""
        if not isinstance(embed, dict):
            return "", ""
        record = embed.get("record")
        if not isinstance(record, dict):
            return "", ""
        view = record.get("record") if isinstance(record.get("record"), dict) else record
        value = view.get("value")
        if not isinstance(value, dict):
            value = view.get("record")
        if not isinstance(value, dict):
            return "", ""
        author = view.get("author") if isinstance(view.get("author"), dict) else {}
        text = BlueskyScraper._append_missing_links(
            str(value.get("text") or "").strip(), value.get("facets")
        )
        return str(author.get("handle") or "").strip(), text

    @staticmethod
    def _append_missing_links(text: str, facets: Any, card_url: str = "") -> str:
        """Keep link labels intact and append URLs missing from the text and card."""
        if not isinstance(facets, list):
            return text
        seen = {card_url}
        missing: list[str] = []
        for facet in facets:
            if not isinstance(facet, dict):
                continue
            features = facet.get("features")
            if not isinstance(features, list):
                continue
            for feature in features:
                if not isinstance(feature, dict):
                    continue
                if not str(feature.get("$type") or "").endswith("#link"):
                    continue
                uri = http_link(feature.get("uri"))
                if not uri or any(char.isspace() for char in uri):
                    continue
                # Only treat the URI as a prefix when URL characters continue after punctuation.
                if uri in seen or re.search(
                    re.escape(uri) + r"""(?![.,!?;:'")\]}]*[A-Za-z0-9_~%/#@$&+=-])""", text
                ):
                    continue
                seen.add(uri)
                missing.append(uri)
        return "\n".join(filter(None, [text, *missing]))
