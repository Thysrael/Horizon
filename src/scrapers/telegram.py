"""Telegram public channel scraper implementation."""

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import datetime
from typing import List, Optional

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl, ValidationError

from .. import __version__
from ..common.datetime import ensure_utc, parse_timestamp
from ..common.retry import retry_delay_within_budget
from ..models import ContentItem, SourceType, TelegramChannelConfig, TelegramConfig
from .base import BaseScraper, FetchResult
from .social import post_title

logger = logging.getLogger(__name__)

TELEGRAM_WEB_BASES = (
    "https://telegram.me/s",
    "https://telegram.dog/s",
    "https://t.me/s",
)
TELEGRAM_LINK_BASE = "https://telegram.me"
USER_AGENT = f"Mozilla/5.0 (compatible; Horizon/{__version__}; +https://github.com/thysrael/horizon)"


class TelegramScraper(BaseScraper):
    """Scraper for Telegram public channels via web preview."""

    def __init__(self, config: TelegramConfig, http_client: httpx.AsyncClient):
        super().__init__(config.model_dump(), http_client)
        self.telegram_config = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.config.get("enabled", True):
            return result

        tasks = []
        for channel_cfg in self.telegram_config.channels:
            if channel_cfg.enabled:
                tasks.append(self._collect_channel(result, channel_cfg, since))

        await asyncio.gather(*tasks)
        return result

    async def _collect_channel(self, result: FetchResult, cfg: TelegramChannelConfig, since: datetime) -> None:
        try:
            async for items in self._channel_pages(cfg, since):
                result.items.extend(items)
        except Exception as exc:
            result.fail(cfg.channel, exc)
        else:
            result.successful += 1

    async def _channel_pages(
        self, cfg: TelegramChannelConfig, since: datetime
    ) -> AsyncIterator[List[ContentItem]]:
        """Yield the newest page first so a later failure cannot discard its posts."""
        remaining = cfg.fetch_limit
        seen_posts: set[str] = set()
        seen_cursors: set[str] = set()
        params = {}
        while remaining > 0:
            soup = await self._fetch_page(cfg.channel, params)
            messages = soup.select("div.tgme_widget_message[data-post]")
            # Telegram redirects group previews to a landing page with HTTP 200.
            if not messages and soup.select_one("div.tgme_page"):
                raise ValueError("Telegram returned a landing page. Use a public channel with a web preview.")

            # Overlapping previews must not consume the limit twice.
            messages = [msg for msg in messages if msg["data-post"] not in seen_posts][-remaining:]
            if not messages:
                break
            seen_posts.update(msg["data-post"] for msg in messages)
            remaining -= len(messages)
            items = (self._parse_message(msg, cfg, since) for msg in messages)
            yield [item for item in items if item]

            # A page holds about 20 posts, oldest first, and links to the page before it.
            older = soup.select_one("a.tme_messages_more[data-before]")
            cursor = older["data-before"] if older else None
            if not remaining or not cursor or cursor in seen_cursors:
                break
            oldest = self._published_at(messages[0])
            if oldest and oldest < ensure_utc(since):
                break
            seen_cursors.add(cursor)
            params = {"before": cursor}

    async def _fetch_page(self, channel: str, params: dict[str, str]) -> BeautifulSoup:
        headers = {"User-Agent": USER_AGENT}
        failures = []

        for web_base in TELEGRAM_WEB_BASES:
            url = f"{web_base}/{channel}"
            try:
                response = await self.client.get(
                    url, params=params, headers=headers, follow_redirects=True, timeout=120.0
                )
                if response.status_code == 429:
                    retry_after = retry_delay_within_budget(response.headers.get("Retry-After"))
                    if retry_after is not None:
                        logger.warning("Telegram rate limited for %s, retrying after %gs", channel, retry_after)
                        await asyncio.sleep(retry_after)
                        response = await self.client.get(
                            url, params=params, headers=headers, follow_redirects=True, timeout=120.0
                        )
                response.raise_for_status()
                return BeautifulSoup(response.text, "html.parser")
            except httpx.HTTPError as exc:
                failures.append(exc)
                logger.warning(
                    "Telegram request failed for %s via %s: [%s] %r",
                    channel,
                    web_base,
                    type(exc).__name__,
                    exc,
                )

        last_failure = failures[-1]
        raise RuntimeError(
            f"All Telegram endpoints failed for {channel}: "
            f"{type(last_failure).__name__}: {last_failure}"
        ) from last_failure

    @staticmethod
    def _published_at(msg_el) -> Optional[datetime]:
        time_el = msg_el.select_one("time[datetime]")
        return parse_timestamp(time_el["datetime"]) if time_el else None

    def _parse_message(
        self, msg_el, cfg: TelegramChannelConfig, since: datetime
    ) -> Optional[ContentItem]:
        channel = cfg.channel
        # Extract message ID
        data_post = msg_el.get("data-post", "")
        msg_id = data_post.split("/")[-1] if "/" in data_post else data_post
        if not msg_id:
            return None

        published_at = self._published_at(msg_el)
        if published_at is None or published_at < ensure_utc(since):
            return None

        # Extract message text
        text_el = msg_el.select_one("div.tgme_widget_message_text.js-message_text")
        if not text_el:
            return None

        # Convert <br> to newlines, then strip tags
        for br in text_el.find_all("br"):
            br.replace_with("\n")
        raw_text = text_el.get_text(separator="")
        text = raw_text.strip()

        if not text:
            return None

        # Generate title from first paragraph
        first_para = text.partition("\n\n")[0].replace("\n", " ")
        title = post_title(first_para, cjk_only=True)

        # Different posts can share the same external link in a footer.
        msg_url = f"{TELEGRAM_LINK_BASE}/{channel}/{msg_id}"
        external_url = None
        for a in text_el.find_all("a", href=True):
            try:
                link = HttpUrl(a["href"])
            except ValidationError:
                continue
            if link.host not in {"t.me", "telegram.me", "telegram.dog"}:
                external_url = str(link)
                break

        return ContentItem(
            id=self._generate_id("telegram", channel, msg_id),
            source_type=SourceType.TELEGRAM,
            title=title,
            url=msg_url,
            content=text,
            author=channel,
            published_at=published_at,
            profile=cfg.profile,
            metadata={
                "msg_url": msg_url,
                "external_url": external_url,
                "channel": channel,
                "category": cfg.category,
            },
        )
