"""Telegram public channel scraper implementation."""

import asyncio
import logging
import math
import re
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import AbstractSet, List, Optional

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl, ValidationError

from .base import BaseScraper, FetchResult
from .. import __version__
from ..models import ContentItem, TelegramConfig, TelegramChannelConfig, SourceType
from ..processing.deduplication import _deduplication_url_key

logger = logging.getLogger(__name__)

TELEGRAM_WEB_BASES = (
    "https://telegram.me/s",
    "https://telegram.dog/s",
    "https://t.me/s",
)
TELEGRAM_LINK_BASE = "https://telegram.me"
MIN_FOOTER_MESSAGES = 3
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
                tasks.append(result.collect(channel_cfg.channel, self._fetch_channel(channel_cfg, since)))

        await asyncio.gather(*tasks)
        return result

    async def _fetch_channel(self, cfg: TelegramChannelConfig, since: datetime) -> List[ContentItem]:
        headers = {"User-Agent": USER_AGENT}
        failures = []

        for web_base in TELEGRAM_WEB_BASES:
            url = f"{web_base}/{cfg.channel}"
            try:
                response = await self.client.get(url, headers=headers, follow_redirects=True, timeout=120.0)
                if response.status_code == 429:
                    try:
                        retry_after = int(response.headers.get("Retry-After", 5))
                    except ValueError:
                        try:
                            retry_at = parsedate_to_datetime(response.headers["Retry-After"])
                            if retry_at.tzinfo is None:
                                retry_at = retry_at.replace(tzinfo=timezone.utc)
                            retry_after = math.ceil((retry_at - datetime.now(timezone.utc)).total_seconds())
                        except (TypeError, ValueError, OverflowError):
                            retry_after = 5
                    retry_after = max(0, retry_after)
                    logger.warning("Telegram rate limited for %s, retrying after %ds", cfg.channel, retry_after)
                    await asyncio.sleep(retry_after)
                    response = await self.client.get(url, headers=headers, follow_redirects=True, timeout=120.0)
                response.raise_for_status()
                return self._parse_channel_html(response.text, cfg, since)
            except httpx.HTTPError as exc:
                failures.append(exc)
                logger.warning(
                    "Telegram request failed for %s via %s: [%s] %r",
                    cfg.channel,
                    web_base,
                    type(exc).__name__,
                    exc,
                )

        last_failure = failures[-1]
        raise RuntimeError(
            f"All Telegram endpoints failed for {cfg.channel}: "
            f"{type(last_failure).__name__}: {last_failure}"
        ) from last_failure

    def _parse_channel_html(
        self, html: str, cfg: TelegramChannelConfig, since: datetime
    ) -> List[ContentItem]:
        soup = BeautifulSoup(html, "html.parser")
        messages = soup.select("div.tgme_widget_message[data-post]")

        link_counts = Counter(
            key for msg in messages for key in {_deduplication_url_key(link) for link in self._external_links(msg)}
        )
        footer_links = {key for key, count in link_counts.items() if count >= MIN_FOOTER_MESSAGES}

        items = []
        for msg in messages[-cfg.fetch_limit:]:
            item = self._parse_message(msg, cfg, since, footer_links)
            if item:
                items.append(item)
        return items

    @staticmethod
    def _external_links(msg_el) -> List[str]:
        links = []
        for a in msg_el.select("div.tgme_widget_message_text.js-message_text a[href]"):
            try:
                link = HttpUrl(a["href"])
            except ValidationError:
                continue
            if link.host not in {"t.me", "telegram.me", "telegram.dog"}:
                links.append(str(link))
        return links

    def _parse_message(
        self, msg_el, cfg: TelegramChannelConfig, since: datetime, footer_links: AbstractSet[tuple] = frozenset()
    ) -> Optional[ContentItem]:
        channel = cfg.channel
        # Extract message ID
        data_post = msg_el.get("data-post", "")
        msg_id = data_post.split("/")[-1] if "/" in data_post else data_post
        if not msg_id:
            return None

        # Extract timestamp
        time_el = msg_el.select_one("time[datetime]")
        if not time_el:
            return None
        try:
            published_at = datetime.fromisoformat(time_el["datetime"].replace("Z", "+00:00"))
        except (ValueError, KeyError):
            return None

        if published_at < since:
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
        title = self._make_title(text)

        # Find first external link as canonical URL; fallback to message URL
        msg_url = f"{TELEGRAM_LINK_BASE}/{channel}/{msg_id}"
        canonical_url = next(
            (link for link in self._external_links(msg_el) if _deduplication_url_key(link) not in footer_links),
            msg_url,
        )

        return ContentItem(
            id=self._generate_id("telegram", channel, msg_id),
            source_type=SourceType.TELEGRAM,
            title=title,
            url=canonical_url,
            content=text,
            author=channel,
            published_at=published_at,
            profile=cfg.profile,
            metadata={"msg_url": msg_url, "channel": channel, "category": cfg.category},
        )

    @staticmethod
    def _make_title(text: str) -> str:
        # Take first paragraph (split on double newline)
        first_para = text.split("\n\n")[0].replace("\n", " ").strip()

        if len(first_para) <= 80:
            return first_para

        # Try to break at a Chinese sentence-ending punctuation within first 80 chars
        match = re.search(r"[。！？]", first_para[:80])
        if match:
            return first_para[: match.end()]

        # Fallback: hard truncate
        return first_para[:80]
