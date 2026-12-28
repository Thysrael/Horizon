"""Bluesky public AppView scraper implementation."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

import httpx
from pydantic import ValidationError

from .. import __version__
from ..models import (
    BlueskyConfig,
    BlueskyKeywordConfig,
    BlueskyUserConfig,
    ContentItem,
    SourceType,
    profile_route_key,
)
from .base import BaseScraper, FetchResult
from ..common.retry import retry_after_seconds

logger = logging.getLogger(__name__)

AUTHOR_FEED_XRPC = "xrpc/app.bsky.feed.getAuthorFeed"
SEARCH_POSTS_XRPC = "xrpc/app.bsky.feed.searchPosts"
POST_URL_BASE = "https://bsky.app"
DEFAULT_API_BASE = "https://public.api.bsky.app"
SEARCH_API_BASE = "https://api.bsky.app"
USER_AGENT = f"Mozilla/5.0 (compatible; Horizon/{__version__}; +https://github.com/thysrael/horizon)"
MAX_PAGE_LIMIT = 100
MAX_RETRY_AFTER_SEC = 60


Target = BlueskyUserConfig | BlueskyKeywordConfig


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

        since = self._ensure_utc(since)
        targets: list[tuple[str, Target]] = [
            (cfg.handle, cfg) for cfg in self.bluesky_config.users if cfg.enabled and cfg.handle
        ]
        targets.extend(
            (f"search:{cfg.query.strip()}", cfg)
            for cfg in self.bluesky_config.keywords
            if cfg.enabled and cfg.query.strip()
        )
        # Keep configuration order, not response timing, when two targets match.
        pages = await asyncio.gather(
            *(self._fetch_target(cfg, since) for _, cfg in targets), return_exceptions=True
        )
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

    async def _fetch_target(self, cfg: Target, since: datetime) -> list[ContentItem]:
        if cfg.fetch_limit <= 0:
            return []
        base = self.bluesky_config.api_base.strip().rstrip("/") or DEFAULT_API_BASE
        params: dict[str, Any] = {"limit": min(cfg.fetch_limit, MAX_PAGE_LIMIT)}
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

        payload = await self._get_json(method, params, api_base=base)
        entries = payload.get(field)
        if not isinstance(entries, list):
            raise TypeError(f"Bluesky returned invalid {field}")
        items = []
        for entry in entries:
            item = self._parse_entry(entry, since, cfg)
            if item:
                items.append(item)
                if len(items) >= cfg.fetch_limit:
                    break
        return items

    def _parse_entry(self, entry: Any, since: datetime, cfg: Target) -> ContentItem | None:
        if not isinstance(entry, dict):
            return None
        post = entry.get("post", entry)
        if not isinstance(post, dict):
            return None
        record = post.get("record") if isinstance(post.get("record"), dict) else {}
        if isinstance(cfg, BlueskyUserConfig):
            reason = entry.get("reason")
            if (
                cfg.exclude_reposts
                and isinstance(reason, dict)
                and "reasonRepost" in str(reason.get("$type"))
            ):
                return None
            if cfg.exclude_replies and record.get("reply") is not None:
                return None

        uri = str(post.get("uri") or "").strip()
        rkey = uri.rstrip("/").rsplit("/", 1)[-1].strip()
        if not rkey:
            return None

        published_at = self._parse_datetime(record.get("createdAt") or post.get("indexedAt"))
        if published_at is None or published_at < since:
            return None

        likes = self._as_int(post.get("likeCount"))
        if likes < cfg.min_likes:
            return None

        author = post.get("author") if isinstance(post.get("author"), dict) else {}
        handle = str(author.get("handle") or "").strip().lstrip("@")
        display_name = str(author.get("displayName") or "").strip() or None
        if not handle:
            handle = str(author.get("did") or "unknown").strip() or "unknown"

        raw_text = str(record.get("text") or "")
        embed = post.get("embed") if isinstance(post.get("embed"), dict) else record.get("embed")
        external = self._external_embed(embed) or {}
        # Keep the text as written (labels like "Read Now" stay intact) and
        # append facet links that are not already in the text or link card.
        text = self._append_missing_links(
            raw_text.strip(),
            record.get("facets"),
            known={str(external.get("uri") or "").strip()},
        )
        quoted = self._quoted_text(embed)
        external_title = str(external.get("title") or "").strip()
        # Title from the text as written: an expanded URL's dots would
        # otherwise read as a sentence end and cut the title mid-link.
        title = self._make_title(raw_text.strip(), fallback=external_title or quoted)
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
            "external_url": str(external.get("uri") or "").strip() or None,
        }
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
        response = await self.client.get(url, params=params, headers=headers, follow_redirects=True)
        if response.status_code == 429:
            retry_after = min(retry_after_seconds(response.headers.get("Retry-After")), MAX_RETRY_AFTER_SEC)
            logger.warning("Bluesky rate limited, retrying after %gs", retry_after)
            await asyncio.sleep(retry_after)
            response = await self.client.get(url, params=params, headers=headers, follow_redirects=True)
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
    def _quoted_text(embed: Any) -> str | None:
        if not isinstance(embed, dict):
            return None
        record = embed.get("record")
        if not isinstance(record, dict):
            return None
        view = record.get("record") if isinstance(record.get("record"), dict) else record
        value = view.get("value")
        if not isinstance(value, dict):
            value = view.get("record")
        if isinstance(value, dict):
            text = BlueskyScraper._append_missing_links(
                str(value.get("text") or "").strip(), value.get("facets")
            )
            return text or None
        return None

    @staticmethod
    def _append_missing_links(text: str, facets: Any, known: set[str] | None = None) -> str:
        """Keep the original text; append facet links not already present.

        A label like "Read Now" or a shortened stub stays as written, and
        the complete HTTP(S) URI from the facet is added after the text
        unless it already appears in the text or the link card.
        """
        if not isinstance(facets, list):
            return text
        seen = {uri for uri in (known or set()) if uri}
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
                uri = feature.get("uri")
                if not isinstance(uri, str):
                    continue
                uri = uri.strip()
                if not uri.lower().startswith(("http://", "https://")):
                    continue
                if any(char.isspace() for char in uri):
                    continue
                if uri in seen or uri in text:
                    continue
                seen.add(uri)
                missing.append(uri)
        if not missing:
            return text
        return "\n".join([text, *missing]) if text else "\n".join(missing)

    @staticmethod
    def _build_content(text: str, external: dict | None, quoted: str | None) -> str | None:
        parts: list[str] = []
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
        # A period inside "GPT-6.1" or "example.com" does not end a sentence.
        match = re.search(r"[.!?](?![\w.!?])|[。！？]", first_line, re.ASCII)
        if match and match.end() <= 80:
            return first_line[: match.end()]
        return first_line[:80]

    @staticmethod
    def _as_int(value: Any, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _parse_datetime(value: Any) -> datetime | None:
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return BlueskyScraper._ensure_utc(parsed)

    @staticmethod
    def _ensure_utc(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            return moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC)
