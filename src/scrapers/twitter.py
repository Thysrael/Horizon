"""Twitter scraper using Apify altimis/scweet actor."""

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime
from html import unescape
from typing import List, Optional

import httpx
from dateutil.parser import isoparse
from rich.markup import escape

from ..common.environment import getenv
from ..common.datetime import ensure_utc
from ..models import Comment, ContentItem, SourceType, TwitterConfig
from ..processing.content import comment_identity
from .base import BaseScraper, FetchResult
from .social import tweet_title

logger = logging.getLogger(__name__)

_APIFY_BASE = "https://api.apify.com/v2"
_POLL_INTERVAL = 3.0
_MAX_WAIT = 180


async def expand_twitter_discussions(
    items: list[ContentItem],
    config: TwitterConfig | None,
    *,
    icons: dict[str, str],
    log: Callable[[str], None] | None = None,
) -> list[ContentItem]:
    """Fetch replies in rank order and return only tweets with new comments."""
    if not config or not config.enabled or not config.fetch_reply_text:
        return []

    tweets = [item for item in items if item.source_type == SourceType.TWITTER]
    tweets = tweets[:config.max_tweets_to_expand]
    if not tweets:
        return []

    if log:
        log(f"{icons['discussion']} Fetching reply text for {len(tweets)} Twitter items...")
    if config.mode == "playwright":
        if log:
            log("   [yellow]Reply expansion not yet supported in Playwright mode.[/yellow]")
        return []

    expanded = []
    async with httpx.AsyncClient(timeout=30.0) as client:
        scraper = TwitterScraper(config, client)
        for item in tweets:
            try:
                replies = await scraper.fetch_replies_for_item(item)
                before = len(item.comments)
                if not scraper.append_discussion_content(item, replies):
                    continue
            except Exception as exc:
                if log:
                    log(f"   [yellow]{icons['warning']} Reply fetch failed for {escape(item.id)}: {escape(str(exc))}[/yellow]")
                continue

            expanded.append(item)
            if log:
                log(f"   {icons['discussion']} {len(item.comments) - before} replies added to: {escape(item.title[:60])}")
    return expanded


class TwitterScraper(BaseScraper):
    """Fetch tweets via the Apify altimis/scweet actor."""

    def __init__(self, config: TwitterConfig, http_client: httpx.AsyncClient):
        super().__init__(config, http_client)
        self.config = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.config.enabled:
            return result

        users = [u.strip().lstrip("@") for u in self.config.users if u.strip()]
        keywords = [k.strip() for k in self.config.keywords if k.strip()]
        if not users and not keywords:
            logger.debug("No Twitter users or keywords configured, skipping.")
            return result

        token = getenv(self.config.apify_token_env)
        if not token:
            result.fail("credentials", ValueError(f"Missing environment variable: {self.config.apify_token_env}"))
            return result

        max_items = max(100, self.config.fetch_limit)

        if users:
            logger.info(f"Fetching Twitter (Apify) for users: {users}")
            await result.collect("profiles", self._collect_from_payload(
                token,
                {
                    "source_mode": "profiles",
                    "profile_urls": users,
                    "search_sort": "Latest",
                    "max_items": max_items,
                },
                since,
            ))

        for keyword in keywords:
            logger.info(f"Fetching Twitter (Apify) search for keyword: {keyword}")
            await result.collect(f"search:{keyword}", self._collect_from_payload(
                token,
                {
                    "source_mode": "search",
                    "search_query": keyword,
                    "search_sort": "Latest",
                    "max_items": max_items,
                },
                since,
            ))

        result.items = list({item.id: item for item in result.items}.values())
        logger.info("Fetched %d tweets via Apify.", len(result.items))
        return result

    async def _collect_from_payload(
        self,
        token: str,
        payload: dict,
        since: datetime,
    ) -> List[ContentItem]:
        run_id, dataset_id = await self._start_run_with_payload(token, payload)
        if not run_id or not dataset_id:
            raise RuntimeError("Apify did not return a run and dataset ID")
        if not await self._wait_for_run(token, run_id):
            raise RuntimeError("Apify run failed or timed out")
        raw_items = await self._fetch_dataset(token, dataset_id)
        items = []
        for raw in raw_items:
            if isinstance(raw, dict) and raw.get("noResults"):
                continue
            parsed = self._parse_item(raw, since)
            if parsed:
                items.append(parsed)
        return items

    @staticmethod
    def _apify_headers(token: str) -> dict[str, str]:
        """Authenticate with the Authorization header so the token stays out of URLs."""
        return {"Authorization": f"Bearer {token}"}

    async def _start_run_with_payload(
        self, token: str, payload: dict
    ) -> tuple[Optional[str], Optional[str]]:
        url = f"{_APIFY_BASE}/acts/{self.config.actor_id}/runs"
        try:
            resp = await self.client.post(
                url, headers=self._apify_headers(token), json=payload, timeout=30.0
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            run_id = data["id"]
            dataset_id = data["defaultDatasetId"]
            logger.debug(f"Started Apify run {run_id}, dataset {dataset_id}")
            return run_id, dataset_id
        except Exception as exc:
            raise RuntimeError("Failed to start Apify run") from exc

    async def _start_run(
        self, token: str, users: List[str]
    ) -> tuple[Optional[str], Optional[str]]:
        return await self._start_run_with_payload(
            token,
            {
                "source_mode": "profiles",
                "profile_urls": users,
                "search_sort": "Latest",
                "max_items": max(100, self.config.fetch_limit),
            },
        )

    async def _wait_for_run(self, token: str, run_id: str) -> bool:
        url = f"{_APIFY_BASE}/actor-runs/{run_id}"
        headers = self._apify_headers(token)
        deadline = time.monotonic() + _MAX_WAIT
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                async with asyncio.timeout(remaining):
                    resp = await self.client.get(
                        url, headers=headers, timeout=min(10.0, remaining)
                    )
                if time.monotonic() >= deadline:
                    break
                resp.raise_for_status()
                status = resp.json()["data"]["status"]
                if status == "SUCCEEDED":
                    return True
                if status in ("FAILED", "ABORTED", "TIMED-OUT"):
                    logger.error(f"Apify run {run_id} ended with status: {status}")
                    return False
            except Exception as exc:
                # Keep polling warnings concise without raw exception text.
                reason = (
                    f"HTTP {exc.response.status_code}"
                    if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
                )
                logger.warning("Error polling Apify run %s: %s", run_id, reason)
            remaining = deadline - time.monotonic()
            if remaining > 0:
                await asyncio.sleep(min(_POLL_INTERVAL, remaining))
        logger.warning(f"Apify run {run_id} timed out after {_MAX_WAIT}s.")
        return False

    async def _fetch_dataset(self, token: str, dataset_id: str) -> list:
        url = f"{_APIFY_BASE}/datasets/{dataset_id}/items"
        try:
            resp = await self.client.get(
                url, headers=self._apify_headers(token), timeout=30.0
            )
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list):
                raise ValueError("Invalid Apify dataset")
            return rows
        except Exception as exc:
            raise RuntimeError("Failed to fetch Apify dataset") from exc

    async def fetch_replies_for_item(self, item: ContentItem) -> List[Comment]:
        """Fetch reply comments for one tweet using scweet search mode."""
        if not self.config.fetch_reply_text:
            return []

        token = getenv(self.config.apify_token_env)
        if not token:
            return []

        conversation_id = str(item.metadata.get("conversation_id") or "")
        if not conversation_id:
            return []

        max_replies = max(self.config.max_replies_per_tweet, 0)
        if max_replies == 0:
            return []

        max_items = max(100, max_replies * 5)
        payload = {
            "source_mode": "search",
            "search_query": f"conversation_id:{conversation_id}",
            "search_sort": "Latest",
            "max_items": max_items,
        }

        run_id, dataset_id = await self._start_run_with_payload(token, payload)
        if not run_id or not dataset_id:
            return []

        if not await self._wait_for_run(token, run_id):
            return []

        rows = await self._fetch_dataset(token, dataset_id)
        return self._extract_reply_comments(item, rows, max_replies)

    def _extract_reply_comments(self, item: ContentItem, rows: list, max_replies: int) -> List[Comment]:
        """Convert scweet rows into ranked, typed reply comments."""
        min_likes = max(self.config.reply_min_likes, 0)
        tweet_id = str(item.metadata.get("tweet_id") or "")
        own_author = (item.metadata.get("screen_name") or item.author or "").lstrip("@")
        candidates = []

        for row in rows:
            if not isinstance(row, dict) or row.get("noResults"):
                continue

            row_id = str(row.get("id") or "")
            if row_id.startswith("tweet-"):
                row_id = row_id[6:]
            if tweet_id and row_id == tweet_id:
                continue

            user = row.get("user") or {}
            handle = (
                user.get("handle")
                or row.get("handle")
                or user.get("username")
                or "unknown"
            )
            handle = str(handle).lstrip("@") or "unknown"
            if handle and own_author and handle.lstrip("@").lower() == own_author.lower():
                continue

            text = unescape((row.get("text") or "").strip())
            if not text:
                continue

            likes = int(row.get("favorite_count") or 0)
            replies = int(row.get("reply_count") or 0)
            if likes < min_likes:
                continue

            rank = likes * 2 + replies
            comment = Comment(
                text=text[:280],
                author=handle,
                score=likes,
                replies=replies,
                source_type=SourceType.TWITTER,
            )
            candidates.append((rank, comment))

        candidates.sort(key=lambda x: x[0], reverse=True)
        return [comment for _, comment in candidates[:max_replies]]

    @staticmethod
    def append_discussion_content(item: ContentItem, replies: List[Comment]) -> bool:
        """Append new replies to the item's typed comments."""
        if not replies:
            return False

        seen = {comment_identity(comment) for comment in item.comments}
        added: List[Comment] = []
        for reply in replies:
            identity = comment_identity(reply)
            if identity in seen:
                continue
            seen.add(identity)
            added.append(reply)
        if not added:
            return False
        item.comments.extend(added)
        return True

    def _parse_item(self, item: dict, since: datetime) -> Optional[ContentItem]:
        try:
            created_at_str = item.get("created_at")
            if not created_at_str:
                return None

            try:
                published_at = datetime.strptime(
                    created_at_str, "%a %b %d %H:%M:%S %z %Y"
                )
            except ValueError:
                published_at = isoparse(created_at_str)

            published_at = ensure_utc(published_at)
            if published_at < ensure_utc(since):
                return None

            tweet_id = str(item.get("id_str") or item.get("id") or "")
            if not tweet_id:
                return None

            # Normalize tweet_id: scweet prefixes with "tweet-"
            raw_id = item.get("id") or ""
            numeric_id = (
                str(raw_id).replace("tweet-", "")
                if str(raw_id).startswith("tweet-")
                else tweet_id
            )
            conversation_id = str(
                item.get("conversation_id")
                or item.get("tweet", {}).get("conversation_id")
                or numeric_id
            )

            user = item.get("user") or {}
            candidates = (
                user.get("screen_name"),
                user.get("username"),
                user.get("handle"),
                item.get("handle"),
                item.get("username"),
            )
            screen_name = next(
                (cleaned for raw in candidates if raw and (cleaned := str(raw).strip().lstrip("@"))),
                "unknown",
            )
            author = user.get("name") or screen_name

            text = item.get("full_text") or item.get("text") or ""
            if not text:
                return None
            text = unescape(text)

            url = item.get("url")
            if not url:
                permalink = item.get("permalink")
                if permalink and screen_name != "unknown":
                    url = f"https://twitter.com/{screen_name}{permalink}"
                else:
                    url = f"https://twitter.com/{screen_name}/status/{numeric_id}"

            return ContentItem(
                id=self._generate_id(SourceType.TWITTER.value, "tweet", numeric_id),
                source_type=SourceType.TWITTER,
                title=tweet_title(screen_name, text),
                url=url,
                content=text,
                author=author,
                published_at=published_at,
                profile=self.config.profile,
                metadata={
                    "tweet_id": numeric_id,
                    "screen_name": screen_name,
                    "conversation_id": conversation_id,
                    "favorite_count": item.get("favorite_count", 0),
                    "retweet_count": item.get("retweet_count", 0),
                    "reply_count": item.get("reply_count", 0),
                    "view_count": item.get("view_count"),
                    "is_reply": item.get("is_reply", False),
                    "in_reply_to_status_id": item.get("in_reply_to_status_id"),
                    "in_reply_to_screen_name": item.get("in_reply_to_screen_name"),
                    "category": self.config.category,
                },
            )
        except Exception as exc:
            logger.debug(f"Failed to parse tweet: {exc}")
            return None
