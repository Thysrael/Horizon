"""Mastodon public API scraper implementation."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import ValidationError

from .. import __version__
from ..common.html import html_to_text
from ..common.retry import retry_delay_within_budget
from ..models import (
    ContentItem,
    MastodonAccountConfig,
    MastodonConfig,
    MastodonHashtagConfig,
    SourceType,
    profile_route_key,
)
from .base import BaseScraper, FetchResult

logger = logging.getLogger(__name__)

USER_AGENT = f"Mozilla/5.0 (compatible; Horizon/{__version__}; +https://github.com/thysrael/horizon)"
MAX_RETRY_AFTER_SEC = 60

Target = MastodonAccountConfig | MastodonHashtagConfig


class MastodonScraper(BaseScraper):
    """Scraper for public Mastodon posts via the unauthenticated REST API."""

    SOURCE_TYPE = SourceType.MASTODON

    def __init__(self, config: MastodonConfig, http_client: httpx.AsyncClient):
        super().__init__(config.model_dump(), http_client)
        self.mastodon_config = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.mastodon_config.enabled:
            return result

        since = self._ensure_utc(since)
        default = self.mastodon_config.default_instance
        targets: list[tuple[str, Any]] = []
        coroutines = []
        for cfg in self.mastodon_config.accounts:
            if not cfg.enabled:
                continue
            username, instance = cfg.resolve(default)
            if not username:
                continue
            targets.append((f"@{username}@{instance}", cfg))
            coroutines.append(self._fetch_account(cfg, username, instance, since))
        for cfg in self.mastodon_config.hashtags:
            if not cfg.enabled:
                continue
            tag = cfg.tag
            if not tag:
                continue
            instance = cfg.instance or default
            targets.append((f"#{tag}@{instance}", cfg))
            coroutines.append(self._fetch_hashtag(cfg, tag, instance, since))

        # Keep configuration order, not response timing, when two targets match.
        pages = await asyncio.gather(*coroutines, return_exceptions=True)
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

    async def _fetch_account(
        self,
        cfg: MastodonAccountConfig,
        username: str,
        instance: str,
        since: datetime,
    ) -> list[ContentItem]:
        lookup = await self._get_json(
            f"https://{instance}/api/v1/accounts/lookup",
            {"acct": username},
        )
        if not isinstance(lookup, dict):
            raise TypeError("Mastodon returned an invalid account")
        account_id = str(lookup.get("id") or "").strip()
        if not account_id:
            raise TypeError("Mastodon returned an invalid account")
        payload = await self._get_json(
            f"https://{instance}/api/v1/accounts/{quote(account_id, safe='')}/statuses",
            {
                "limit": cfg.fetch_limit,
                "exclude_replies": cfg.exclude_replies,
                "exclude_reblogs": cfg.exclude_reblogs,
            },
        )
        return self._parse_statuses(payload, cfg, instance, since)

    async def _fetch_hashtag(
        self,
        cfg: MastodonHashtagConfig,
        tag: str,
        instance: str,
        since: datetime,
    ) -> list[ContentItem]:
        params: dict[str, Any] = {"limit": cfg.fetch_limit}
        if cfg.local:
            params["local"] = True
        payload = await self._get_json(
            f"https://{instance}/api/v1/timelines/tag/{quote(tag, safe='')}",
            params,
        )
        return self._parse_statuses(payload, cfg, instance, since, hashtag=tag)

    def _parse_statuses(
        self,
        payload: Any,
        cfg: Target,
        instance: str,
        since: datetime,
        hashtag: str | None = None,
    ) -> list[ContentItem]:
        if not isinstance(payload, list):
            raise TypeError("Mastodon returned invalid statuses")
        items: list[ContentItem] = []
        for entry in payload:
            item = self._parse_status(entry, cfg, instance, since, hashtag=hashtag)
            if item:
                items.append(item)
                if len(items) >= cfg.fetch_limit:
                    break
        return items

    def _parse_status(
        self,
        entry: Any,
        cfg: Target,
        instance: str,
        since: datetime,
        hashtag: str | None = None,
    ) -> ContentItem | None:
        if not isinstance(entry, dict):
            return None
        reblog = entry.get("reblog")
        if getattr(cfg, "exclude_reblogs", False) and reblog:
            return None
        if cfg.exclude_replies and entry.get("in_reply_to_id"):
            return None

        published_at = self._parse_datetime(entry.get("created_at"))
        if published_at is None or published_at < since:
            return None

        source = reblog if isinstance(reblog, dict) else entry
        favourites = self._as_int(source.get("favourites_count"))
        if favourites < cfg.min_favourites:
            return None

        language = str(source.get("language") or "").strip() or None
        wanted = (cfg.language or "").strip()
        if wanted and (language or "").casefold() != wanted.casefold():
            return None

        url = str(source.get("url") or "").strip() or str(source.get("uri") or "").strip()
        status_id = str(source.get("id") or "").strip()
        if not url or not status_id:
            return None

        account = source.get("account") if isinstance(source.get("account"), dict) else {}
        acct = str(account.get("acct") or account.get("username") or "").strip()
        if "@" in acct:
            acct = acct.rsplit("@", 1)[0].strip()
        display_name = str(account.get("display_name") or "").strip() or None

        content = self._build_content(source)
        title = self._make_title(
            html_to_text(str(source.get("content") or "")).strip(),
            fallback=self._fallback_title(source),
        )
        if not title:
            return None

        card = source.get("card") if isinstance(source.get("card"), dict) else None
        card_url = str(card.get("url") or "").strip() if card else ""
        metadata = {
            "instance": instance,
            "acct": acct or None,
            "display_name": display_name,
            "favourites": favourites,
            "reblogs": self._as_int(source.get("reblogs_count")),
            "replies": self._as_int(source.get("replies_count")),
            "language": language,
            "card_url": card_url or None,
            "hashtag": hashtag,
            "category": cfg.category,
        }

        try:
            return ContentItem(
                id=self._generate_id(
                    SourceType.MASTODON.value, "status", f"{instance}/{status_id}"
                ),
                source_type=self.SOURCE_TYPE,
                title=title,
                url=url,
                content=content,
                author=display_name or acct or None,
                published_at=published_at,
                profile=cfg.profile,
                metadata={key: value for key, value in metadata.items() if value is not None},
            )
        except ValidationError as exc:
            logger.warning("Skipping invalid Mastodon status %s: %s", url, exc)
            return None

    async def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        response = await self.client.get(
            url, params=params, headers=headers, follow_redirects=True
        )
        if response.status_code == 429:
            retry_after = retry_delay_within_budget(
                response.headers.get("Retry-After"), budget=MAX_RETRY_AFTER_SEC
            )
            if retry_after is None:
                logger.warning(
                    "Mastodon requested more than %gs of backoff; skipping retry",
                    MAX_RETRY_AFTER_SEC,
                )
            else:
                logger.warning("Mastodon rate limited, retrying after %gs", retry_after)
                await asyncio.sleep(retry_after)
                response = await self.client.get(
                    url, params=params, headers=headers, follow_redirects=True
                )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def _build_content(status: dict[str, Any]) -> str | None:
        parts: list[str] = []
        spoiler = str(status.get("spoiler_text") or "").strip()
        if spoiler:
            parts.append(f"CW: {spoiler}")
        body = html_to_text(str(status.get("content") or "")).strip()
        if body:
            parts.append(body)

        card = status.get("card") if isinstance(status.get("card"), dict) else None
        if card:
            embed_text = "\n".join(
                part
                for part in (
                    str(card.get("title") or "").strip(),
                    str(card.get("description") or "").strip(),
                    str(card.get("url") or "").strip(),
                )
                if part
            )
            if embed_text:
                parts.append(embed_text)

        poll = status.get("poll") if isinstance(status.get("poll"), dict) else None
        options = poll.get("options") if poll and isinstance(poll.get("options"), list) else []
        option_text = "\n".join(
            str(option.get("title") or "").strip()
            for option in options
            if isinstance(option, dict) and str(option.get("title") or "").strip()
        )
        if option_text:
            parts.append(option_text)
        return "\n\n".join(parts) or None

    @staticmethod
    def _fallback_title(status: dict[str, Any]) -> str:
        spoiler = str(status.get("spoiler_text") or "").strip()
        if spoiler:
            return spoiler
        card = status.get("card") if isinstance(status.get("card"), dict) else None
        if card:
            return str(card.get("title") or "").strip()
        poll = status.get("poll") if isinstance(status.get("poll"), dict) else None
        options = poll.get("options") if poll and isinstance(poll.get("options"), list) else []
        for option in options:
            if isinstance(option, dict):
                title = str(option.get("title") or "").strip()
                if title:
                    return title
        return ""

    @staticmethod
    def _make_title(text: str, fallback: str = "") -> str:
        body = (text or "").strip()
        if not body:
            first_fallback = (fallback or "").strip().split("\n", 1)[0].strip()
            return first_fallback
        first_line = body.split("\n", 1)[0].strip()
        if len(first_line) <= 80:
            return first_line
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
        return MastodonScraper._ensure_utc(parsed)

    @staticmethod
    def _ensure_utc(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            return moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC)
