"""Telegram public channel previews and opt-in public group history."""

import asyncio
import logging
import os
import re
from datetime import datetime
from typing import List, Optional

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl, ValidationError

from .base import BaseScraper, FetchResult
from .. import __version__
from ..common.retry import retry_delay_within_budget
from ..models import ContentItem, TelegramConfig, TelegramChannelConfig, TelegramGroupConfig, SourceType

logger = logging.getLogger(__name__)

TELEGRAM_WEB_BASES = (
    "https://telegram.me/s",
    "https://telegram.dog/s",
    "https://t.me/s",
)
TELEGRAM_LINK_BASE = "https://telegram.me"
USER_AGENT = f"Mozilla/5.0 (compatible; Horizon/{__version__}; +https://github.com/thysrael/horizon)"


class _GroupSetupError(RuntimeError):
    """An actionable configuration error safe to include in fetch diagnostics."""


def _group_client():
    # StringSession is an account credential. Never pass it as a filename
    # or use start(), which may prompt for a phone number on a scheduled run.
    try:
        from telethon import TelegramClient
        from telethon.sessions import StringSession
    except ImportError:
        raise _GroupSetupError("Install the telegram extra to read public groups") from None

    api_id = os.getenv("TELEGRAM_API_ID", "").strip()
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()
    session = os.getenv("TELEGRAM_SESSION", "").strip()
    if not api_id.isdecimal() or not api_hash or not session:
        raise _GroupSetupError("Set TELEGRAM_API_ID, TELEGRAM_API_HASH and TELEGRAM_SESSION")
    try:
        return TelegramClient(
            StringSession(session), int(api_id), api_hash,
            receive_updates=False, connection_retries=1, request_retries=1, flood_sleep_threshold=0,
        )
    except Exception:
        raise _GroupSetupError("Invalid Telegram API credentials or string session") from None


class TelegramScraper(BaseScraper):
    """Read public previews independently of authenticated group history."""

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

        groups = [cfg for cfg in self.telegram_config.groups if cfg.enabled]
        if groups:
            tasks.append(self._fetch_groups(groups, since, result))
        await asyncio.gather(*tasks)
        return result

    async def _fetch_groups(
        self, groups: list[TelegramGroupConfig], since: datetime, result: FetchResult
    ) -> None:
        """Share one non-interactive account connection, without joining any chats."""
        client = None
        try:
            client = _group_client()
            async with asyncio.timeout(30):
                await client.connect()
                if not await client.is_user_authorized():
                    raise _GroupSetupError("Telegram session is not authorized")
            for cfg in groups:
                await result.collect(cfg.group, self._fetch_group(client, cfg, since))
        except Exception as exc:
            # Library exceptions can contain account or request details.
            error = exc if isinstance(exc, _GroupSetupError) else RuntimeError("Telegram connection failed")
            for cfg in groups:
                result.fail(cfg.group, error)
        finally:
            if client is not None:
                try:
                    await client.disconnect()
                except Exception:
                    logger.warning("Could not disconnect the Telegram group client")

    async def _fetch_group(
        self, client, cfg: TelegramGroupConfig, since: datetime
    ) -> List[ContentItem]:
        try:
            async with asyncio.timeout(60):
                chat = await client.get_entity(f"@{cfg.group}")
                if (
                    not getattr(chat, "megagroup", False)
                    or getattr(chat, "left", False)
                    or (getattr(chat, "username", None) or "").lower() != cfg.group
                ):
                    raise _GroupSetupError("Expected a public supergroup the account has already joined")
                if getattr(chat, "noforwards", False):
                    raise _GroupSetupError("This group restricts saving content")
                items = []
                async for message in client.iter_messages(chat, limit=cfg.fetch_limit):
                    if not message.date or getattr(message, "noforwards", False):
                        continue
                    if message.date < since:
                        break
                    text = (message.raw_text or "").strip()
                    if not text:
                        continue
                    url = f"https://t.me/{cfg.group}/{message.id}"
                    items.append(ContentItem(
                        id=self._generate_id("telegram", cfg.group, str(message.id)),
                        source_type=SourceType.TELEGRAM,
                        title=self._make_title(text),
                        url=url,
                        content=text,
                        author=cfg.group,
                        published_at=message.date,
                        profile=cfg.profile,
                        metadata={"msg_url": url, "channel": cfg.group, "category": cfg.category},
                    ))
                return items
        except _GroupSetupError:
            raise
        except TimeoutError:
            raise RuntimeError("Timed out reading Telegram group history") from None
        except Exception as exc:
            raise RuntimeError(f"Telegram group history unavailable ({type(exc).__name__})") from None

    async def _fetch_channel(self, cfg: TelegramChannelConfig, since: datetime) -> List[ContentItem]:
        headers = {"User-Agent": USER_AGENT}
        failures = []

        for web_base in TELEGRAM_WEB_BASES:
            url = f"{web_base}/{cfg.channel}"
            try:
                response = await self.client.get(url, headers=headers, follow_redirects=True, timeout=120.0)
                if response.status_code == 429:
                    retry_after = retry_delay_within_budget(response.headers.get("Retry-After"))
                    if retry_after is not None:
                        logger.warning("Telegram rate limited for %s, retrying after %gs", cfg.channel, retry_after)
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
        # Telegram redirects group previews to a landing page with HTTP 200.
        if not messages and soup.select_one("div.tgme_page"):
            raise ValueError("Telegram returned a landing page. Use a public channel with a web preview.")

        items = []
        for msg in messages[-cfg.fetch_limit:]:
            item = self._parse_message(msg, cfg, since)
            if item:
                items.append(item)
        return items

    def _parse_message(
        self, msg_el, cfg: TelegramChannelConfig, since: datetime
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
        canonical_url = msg_url
        for a in text_el.find_all("a", href=True):
            try:
                link = HttpUrl(a["href"])
            except ValidationError:
                continue
            if link.host not in {"t.me", "telegram.me", "telegram.dog"}:
                canonical_url = link
                break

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
