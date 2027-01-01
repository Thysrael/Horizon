"""Mastodon public API scraper implementation."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import ValidationError

from .. import __version__
from ..common.datetime import ensure_utc, parse_timestamp
from ..common.html import html_to_text
from ..models import (
    ContentItem,
    MastodonAccountConfig,
    MastodonConfig,
    MastodonHashtagConfig,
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

USER_AGENT = f"Mozilla/5.0 (compatible; Horizon/{__version__}; +https://github.com/thysrael/horizon)"

Target = MastodonAccountConfig | MastodonHashtagConfig


class MastodonScraper(BaseScraper):
    """Scraper for public Mastodon posts via the unauthenticated REST API."""

    SOURCE_TYPE = SourceType.MASTODON

    def __init__(self, config: MastodonConfig, http_client: httpx.AsyncClient):
        super().__init__(config.model_dump(), http_client)
        self.mastodon_config = config

    async def fetch(self, since: datetime) -> FetchResult:
        if not self.mastodon_config.enabled:
            return FetchResult()

        since = ensure_utc(since)
        default = self.mastodon_config.default_instance
        targets: list[FeedRequest] = []
        for account in self.mastodon_config.accounts:
            if account.enabled and account.acct:
                user, instance = account.resolve(default)
                name = f"@{user} via {instance}" if "@" in user else f"@{user}@{instance}"
                targets.append((name, self._fetch_account(account, instance, since)))
        for tag in self.mastodon_config.hashtags:
            if tag.enabled and tag.tag:
                instance = tag.instance or default
                targets.append((f"#{tag.tag}@{instance}", self._fetch_hashtag(tag, instance, since)))
        return await collect_feeds(targets)

    async def _fetch_account(
        self,
        cfg: MastodonAccountConfig,
        instance: str,
        since: datetime,
    ) -> list[ContentItem]:
        lookup = await self._get_json(
            f"https://{instance}/api/v1/accounts/lookup",
            {"acct": cfg.acct},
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
        instance: str,
        since: datetime,
    ) -> list[ContentItem]:
        params: dict[str, Any] = {"limit": cfg.fetch_limit}
        if cfg.local:
            params["local"] = True
        payload = await self._get_json(
            f"https://{instance}/api/v1/timelines/tag/{quote(cfg.tag, safe='')}",
            params,
        )
        return self._parse_statuses(payload, cfg, instance, since)

    def _parse_statuses(
        self,
        payload: Any,
        cfg: Target,
        instance: str,
        since: datetime,
    ) -> list[ContentItem]:
        if not isinstance(payload, list):
            raise TypeError("Mastodon returned invalid statuses")
        items: list[ContentItem] = []
        for entry in payload:
            item = self._parse_status(entry, cfg, instance, since)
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
    ) -> ContentItem | None:
        if not isinstance(entry, dict):
            return None
        reblog = entry.get("reblog")
        if isinstance(cfg, MastodonAccountConfig) and cfg.exclude_reblogs and reblog:
            return None
        source = reblog if isinstance(reblog, dict) else entry
        if cfg.exclude_replies and (entry.get("in_reply_to_id") or source.get("in_reply_to_id")):
            return None

        published_at = parse_timestamp(entry.get("created_at"))
        if published_at is None or published_at < since:
            return None

        favourites = count_or_zero(source.get("favourites_count"))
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
        # Remote accounts already carry their home domain in acct.
        acct = str(account.get("acct") or account.get("username") or "").strip().lstrip("@")
        display_name = str(account.get("display_name") or "").strip() or None

        body = html_to_text(str(source.get("content") or "")).strip()
        quote_author, quoted, quote_url = self._quote(source.get("quote"))
        if quoted and quote_url:
            # Only remove a complete compatibility line, not a longer URL with the same prefix.
            first, _, rest = body.partition("\n")
            if first.strip() == f"RE: {quote_url}":
                body = rest.strip()
        spoiler = str(source.get("spoiler_text") or "").strip()
        card = source.get("card") if isinstance(source.get("card"), dict) else {}
        card_url = str(card.get("url") or "").strip()
        poll = source.get("poll") if isinstance(source.get("poll"), dict) else {}
        options = join_field(poll.get("options"), "title")
        alt_text = join_field(source.get("media_attachments"), "description")
        title = post_title(body, fallback=spoiler or str(card.get("title") or "").strip() or options or quoted)
        title = title or post_title(alt_text)
        if not title:
            return None
        parts = (
            f"CW: {spoiler}" if spoiler else "", body, card_text(card, card_url),
            options, quoted_post(quote_author, quoted),
        )
        content = add_media_description("\n\n".join(filter(None, parts)), alt_text)
        metadata = {
            "instance": instance,
            "acct": acct or None,
            "display_name": display_name,
            "favourites": favourites,
            "reblogs": count_or_zero(source.get("reblogs_count")),
            "replies": count_or_zero(source.get("replies_count")),
            "language": language,
            "card_url": card_url or None,
            "hashtag": cfg.tag if isinstance(cfg, MastodonHashtagConfig) else None,
            "category": cfg.category,
        }
        if isinstance(reblog, dict):
            metadata.update(repost_metadata(parse_timestamp(reblog.get("created_at")), published_at))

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

    @staticmethod
    def _quote(quote: Any) -> tuple[str, str, str]:
        """Return the author, text and URL of a quoted status, if its author accepted the quote."""
        accepted = isinstance(quote, dict) and quote.get("state") == "accepted"
        status = quote.get("quoted_status") if accepted else None
        if not isinstance(status, dict):
            return "", "", ""
        account = status.get("account") if isinstance(status.get("account"), dict) else {}
        spoiler = str(status.get("spoiler_text") or "").strip()
        body = html_to_text(str(status.get("content") or "")).strip()
        text = "\n\n".join(filter(None, (f"CW: {spoiler}" if spoiler else "", body)))
        return str(account.get("acct") or "").strip(), text, str(status.get("url") or "").strip()

    async def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        response = await self._get_with_retry(url, params=params, headers=headers)
        response.raise_for_status()
        return response.json()
