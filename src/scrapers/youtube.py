"""YouTube scraper using public Atom feeds with optional Apify support.

Public Atom feeds (https://www.youtube.com/feeds/videos.xml?channel_id=UC...)
require no API key and cover known UC... channel IDs out of the box.

Optional Apify support (reusing APIFY_TOKEN, the same token used by the
Twitter/X scraper) unlocks two capabilities the public Atom feed cannot provide:
- Channel handles (@handle), channel URLs, Shorts/Live tabs, and >15 videos
  via the channel videos Actor.
- Keyword search discovery across recent YouTube videos via the search Actor.
"""

from __future__ import annotations

import asyncio
import calendar
import io
import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, List, Optional

import feedparser
import httpx
from dateutil.parser import isoparse

from ..common.datetime import ensure_utc
from ..models import (
    ContentItem,
    SourceType,
    YouTubeChannelConfig,
    YouTubeConfig,
    YouTubeKeywordConfig,
    extract_youtube_channel_id,
)
from .base import BaseScraper, FetchResult

logger = logging.getLogger(__name__)

_FEED_URL = "https://www.youtube.com/feeds/videos.xml"
_APIFY_BASE = "https://api.apify.com/v2"
_POLL_INTERVAL = 3.0
_MAX_WAIT = 180
_MAX_RETRY_AFTER = 60.0
_VIDEO_ID_RE = re.compile(r"(?:v=|/shorts/|/live/|youtu\.be/)([A-Za-z0-9_-]{11})")


def _parse_int(value: Any, default: int = 0) -> int:
    """Coerce a numeric or string count into a non-negative integer."""
    if value is None or isinstance(value, bool):
        return default
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return default


def _extract_video_id(raw_id: Any, url: str) -> Optional[str]:
    if isinstance(raw_id, str) and raw_id.strip():
        cleaned = raw_id.strip()
        if cleaned.startswith("yt:video:"):
            cleaned = cleaned[len("yt:video:"):]
        if cleaned:
            return cleaned
    if url:
        match = _VIDEO_ID_RE.search(url)
        if match:
            return match.group(1)
    return None


def _parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    if not header_value:
        return 1.0
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return 1.0
    if seconds < 0:
        return 0.0
    if seconds > _MAX_RETRY_AFTER:
        return None
    return seconds


class YouTubeScraper(BaseScraper):
    """Fetch YouTube videos from public Atom feeds and optional Apify Actors."""

    def __init__(self, config: YouTubeConfig, http_client: httpx.AsyncClient):
        super().__init__(config, http_client)
        self.config = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.config.enabled:
            return result

        since_utc = ensure_utc(since)
        feed_channels: list[tuple[YouTubeChannelConfig, str]] = []
        apify_channels: list[YouTubeChannelConfig] = []

        for channel_cfg in self.config.channels:
            if not channel_cfg.enabled:
                continue
            channel_id = extract_youtube_channel_id(channel_cfg.channel)
            if channel_cfg.mode == "feed" or (channel_cfg.mode == "auto" and channel_id):
                if not channel_id:
                    result.fail(
                        f"channel:{channel_cfg.channel}",
                        ValueError("Public Atom feed requires a UC... channel ID"),
                    )
                    continue
                feed_channels.append((channel_cfg, channel_id))
            else:
                apify_channels.append(channel_cfg)

        active_keywords = [kw for kw in self.config.keywords if kw.enabled]

        if not feed_channels and not apify_channels and not active_keywords:
            logger.debug("No enabled YouTube channels or keywords configured, skipping.")
            return result

        for channel_cfg, channel_id in feed_channels:
            await result.collect(
                f"channel:{channel_cfg.channel}",
                self._fetch_channel_feed(channel_cfg, channel_id, since_utc),
            )

        if apify_channels or active_keywords:
            token = os.environ.get(self.config.apify_token_env)
            if not token:
                result.fail(
                    "credentials",
                    ValueError(f"Missing environment variable: {self.config.apify_token_env}"),
                )
            else:
                for channel_cfg in apify_channels:
                    await result.collect(
                        f"channel:{channel_cfg.channel}",
                        self._fetch_channel_apify(token, channel_cfg, since_utc),
                    )
                for keyword_cfg in active_keywords:
                    await result.collect(
                        f"search:{keyword_cfg.query}",
                        self._fetch_keyword_apify(token, keyword_cfg, since_utc),
                    )

        deduped: dict[tuple[str, Any], ContentItem] = {}
        for item in result.items:
            profile_key = tuple(item.profile) if isinstance(item.profile, list) else item.profile
            deduped.setdefault((item.id, profile_key), item)
        result.items = list(deduped.values())

        logger.info("Fetched %d YouTube items.", len(result.items))
        return result

    async def _fetch_channel_feed(
        self,
        channel_cfg: YouTubeChannelConfig,
        channel_id: str,
        since: datetime,
    ) -> List[ContentItem]:
        """Fetch recent uploads from YouTube's public Atom feed (no API key)."""
        params = {"channel_id": channel_id}
        response = await self.client.get(
            _FEED_URL, params=params, follow_redirects=True, timeout=30.0
        )
        if response.status_code == 429:
            delay = _parse_retry_after(response.headers.get("Retry-After"))
            if delay is not None:
                await asyncio.sleep(delay)
                response = await self.client.get(
                    _FEED_URL, params=params, follow_redirects=True, timeout=30.0
                )
        response.raise_for_status()

        feed = feedparser.parse(io.BytesIO(response.content))
        if feed.bozo and not feed.entries:
            raise ValueError(f"Invalid YouTube Atom feed for {channel_id}")

        feed_title = (feed.feed.get("title") or "").strip() if hasattr(feed, "feed") else ""
        items: List[ContentItem] = []

        for entry in feed.entries:
            if len(items) >= channel_cfg.fetch_limit:
                break
            parsed = self._parse_feed_entry(entry, channel_cfg, channel_id, feed_title, since)
            if parsed is not None:
                items.append(parsed)

        return items

    def _parse_feed_entry(
        self,
        entry: Any,
        channel_cfg: YouTubeChannelConfig,
        channel_id: str,
        feed_title: str,
        since: datetime,
    ) -> Optional[ContentItem]:
        published_at = self._parse_feed_timestamp(entry)
        if published_at is None or published_at < since:
            return None

        url = (entry.get("link") or "").strip()
        video_id = _extract_video_id(entry.get("yt_videoid") or entry.get("id"), url)
        if not video_id:
            return None
        if not url:
            url = f"https://www.youtube.com/watch?v={video_id}"

        title = (entry.get("title") or "").strip()
        if not title:
            return None

        stats = entry.get("media_statistics") or {}
        views = _parse_int(stats.get("views") if isinstance(stats, dict) else None)
        if views < channel_cfg.min_views:
            return None

        rating = entry.get("media_starrating") or {}
        likes = _parse_int(rating.get("count") if isinstance(rating, dict) else None)

        author = (entry.get("author") or feed_title or channel_id).strip()
        description = (entry.get("summary") or entry.get("media_description") or "").strip()
        is_short = "/shorts/" in url

        metadata: dict[str, Any] = {
            "video_id": video_id,
            "channel_id": channel_id,
            "channel_name": author,
            "views": views,
            "likes": likes,
            "is_short": is_short,
            "source_mode": "feed",
        }
        category = channel_cfg.category or self.config.category
        if category:
            metadata["category"] = category

        return ContentItem(
            id=self._generate_id("youtube", "video", video_id),
            source_type=SourceType.YOUTUBE,
            title=title,
            url=url,
            content=description or None,
            author=author,
            published_at=published_at,
            metadata=metadata,
            profile=channel_cfg.profile if channel_cfg.profile is not None else self.config.profile,
        )

    @staticmethod
    def _parse_feed_timestamp(entry: Any) -> Optional[datetime]:
        for key in ("published", "updated"):
            raw = entry.get(key)
            if raw:
                try:
                    return ensure_utc(isoparse(str(raw)))
                except (TypeError, ValueError):
                    pass
        for key in ("published_parsed", "updated_parsed"):
            parsed = entry.get(key)
            if parsed is not None:
                try:
                    return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
                except (OverflowError, TypeError, ValueError):
                    pass
        return None

    async def _fetch_channel_apify(
        self,
        token: str,
        channel_cfg: YouTubeChannelConfig,
        since: datetime,
    ) -> List[ContentItem]:
        """Fetch channel videos via the configured Apify channel videos Actor."""
        payload: dict[str, Any] = {
            "channelUrls": [channel_cfg.channel],
            "contentType": channel_cfg.content_type,
            "maxVideosPerChannel": channel_cfg.fetch_limit,
            "sortBy": "latest",
        }
        if channel_cfg.content_type != "lives":
            payload["publishedAfter"] = since.strftime("%Y-%m-%d")
        if channel_cfg.min_views > 0:
            payload["minViews"] = channel_cfg.min_views

        rows = await self._run_apify_actor(token, self.config.channel_actor_id, payload)
        items: List[ContentItem] = []
        for row in rows:
            if len(items) >= channel_cfg.fetch_limit:
                break
            if not isinstance(row, dict):
                continue
            parsed = self._parse_apify_channel_row(row, channel_cfg, since)
            if parsed is not None:
                items.append(parsed)
        return items

    async def _fetch_keyword_apify(
        self,
        token: str,
        keyword_cfg: YouTubeKeywordConfig,
        since: datetime,
    ) -> List[ContentItem]:
        """Fetch keyword search videos via the configured Apify YouTube search Actor."""
        payload: dict[str, Any] = {
            "searchQueries": [keyword_cfg.query],
            "maxResultsPerQuery": keyword_cfg.fetch_limit,
            "resultType": "video",
            "sortBy": keyword_cfg.sort_by,
            "uploadDate": keyword_cfg.upload_date,
            "excludeShorts": keyword_cfg.exclude_shorts,
            "dedupeAcrossQueries": True,
        }
        if keyword_cfg.min_views > 0:
            payload["minViews"] = keyword_cfg.min_views

        rows = await self._run_apify_actor(token, self.config.search_actor_id, payload)
        items: List[ContentItem] = []
        for row in rows:
            if len(items) >= keyword_cfg.fetch_limit:
                break
            if not isinstance(row, dict):
                continue
            parsed = self._parse_apify_search_row(row, keyword_cfg, since)
            if parsed is not None:
                items.append(parsed)
        return items

    async def _run_apify_actor(
        self, token: str, actor_id: str, payload: dict[str, Any]
    ) -> list:
        run_id, dataset_id = await self._start_apify_run(token, actor_id, payload)
        if not run_id or not dataset_id:
            raise RuntimeError("Apify did not return a run and dataset ID")
        if not await self._wait_for_apify_run(token, run_id):
            raise RuntimeError("Apify run failed or timed out")
        return await self._fetch_apify_dataset(token, dataset_id)

    async def _start_apify_run(
        self, token: str, actor_id: str, payload: dict[str, Any]
    ) -> tuple[Optional[str], Optional[str]]:
        url = f"{_APIFY_BASE}/acts/{actor_id}/runs?token={token}"
        try:
            resp = await self.client.post(url, json=payload, timeout=30.0)
            resp.raise_for_status()
            data = resp.json()["data"]
            return data["id"], data["defaultDatasetId"]
        except Exception as exc:
            raise RuntimeError(f"Failed to start Apify run for {actor_id}") from exc

    async def _wait_for_apify_run(self, token: str, run_id: str) -> bool:
        url = f"{_APIFY_BASE}/actor-runs/{run_id}?token={token}"
        deadline = time.monotonic() + _MAX_WAIT
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                async with asyncio.timeout(remaining):
                    resp = await self.client.get(url, timeout=min(10.0, remaining))
                if time.monotonic() >= deadline:
                    break
                resp.raise_for_status()
                status = resp.json()["data"]["status"]
                if status == "SUCCEEDED":
                    return True
                if status in ("FAILED", "ABORTED", "TIMED-OUT"):
                    logger.error("Apify run %s ended with status: %s", run_id, status)
                    return False
            except Exception as exc:
                logger.warning("Error polling Apify run %s: %s", run_id, exc)
            remaining = deadline - time.monotonic()
            if remaining > 0:
                await asyncio.sleep(min(_POLL_INTERVAL, remaining))
        logger.warning("Apify run %s timed out after %ss.", run_id, _MAX_WAIT)
        return False

    async def _fetch_apify_dataset(self, token: str, dataset_id: str) -> list:
        url = f"{_APIFY_BASE}/datasets/{dataset_id}/items?token={token}"
        try:
            resp = await self.client.get(url, timeout=30.0)
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list):
                raise ValueError("Invalid Apify dataset")
            return rows
        except Exception as exc:
            raise RuntimeError("Failed to fetch Apify dataset") from exc

    def _parse_apify_channel_row(
        self,
        row: dict[str, Any],
        channel_cfg: YouTubeChannelConfig,
        since: datetime,
    ) -> Optional[ContentItem]:
        published_at = self._parse_iso_timestamp(row.get("publishedAt"))
        if published_at is None or published_at < since:
            return None

        url = str(row.get("videoUrl") or row.get("url") or "").strip()
        video_id = _extract_video_id(row.get("videoId"), url)
        if not video_id:
            return None
        if not url:
            url = f"https://www.youtube.com/watch?v={video_id}"

        title = str(row.get("title") or "").strip()
        if not title:
            return None

        views = _parse_int(row.get("viewCount"))
        if views < channel_cfg.min_views:
            return None

        likes = _parse_int(row.get("likeCount"))
        comments_count = _parse_int(row.get("commentCount"))
        duration_seconds = _parse_int(row.get("durationSeconds"))
        channel_name = str(
            row.get("channelName") or row.get("channelHandle") or channel_cfg.channel
        ).strip()
        channel_id = str(row.get("channelId") or "").strip() or None
        description = str(row.get("description") or "").strip()
        is_short = bool(row.get("isShort")) or "/shorts/" in url

        metadata: dict[str, Any] = {
            "video_id": video_id,
            "channel_id": channel_id,
            "channel_name": channel_name,
            "views": views,
            "likes": likes,
            "comments": comments_count,
            "duration_seconds": duration_seconds,
            "is_short": is_short,
            "source_mode": "apify",
        }
        category = channel_cfg.category or self.config.category
        if category:
            metadata["category"] = category

        return ContentItem(
            id=self._generate_id("youtube", "video", video_id),
            source_type=SourceType.YOUTUBE,
            title=title,
            url=url,
            content=description or None,
            author=channel_name,
            published_at=published_at,
            metadata=metadata,
            profile=channel_cfg.profile if channel_cfg.profile is not None else self.config.profile,
        )

    def _parse_apify_search_row(
        self,
        row: dict[str, Any],
        keyword_cfg: YouTubeKeywordConfig,
        since: datetime,
    ) -> Optional[ContentItem]:
        row_type = str(row.get("type") or "video").lower()
        if row_type not in ("video", ""):
            return None

        published_at = self._parse_iso_timestamp(row.get("publishedAt"))
        if published_at is None or published_at < since:
            return None

        url = str(row.get("url") or row.get("videoUrl") or "").strip()
        video_id = _extract_video_id(row.get("videoId"), url)
        if not video_id:
            return None
        if not url:
            url = f"https://www.youtube.com/watch?v={video_id}"

        title = str(row.get("title") or "").strip()
        if not title:
            return None

        views = _parse_int(row.get("viewCount"))
        if views < keyword_cfg.min_views:
            return None

        is_short = bool(row.get("isShort")) or "/shorts/" in url
        if keyword_cfg.exclude_shorts and is_short:
            return None

        duration_seconds = _parse_int(row.get("durationSeconds"))
        channel_name = str(row.get("channelName") or "unknown").strip()
        channel_id = str(row.get("channelId") or "").strip() or None
        description = str(row.get("description") or "").strip()

        metadata: dict[str, Any] = {
            "video_id": video_id,
            "channel_id": channel_id,
            "channel_name": channel_name,
            "query": keyword_cfg.query,
            "views": views,
            "duration_seconds": duration_seconds,
            "is_short": is_short,
            "source_mode": "apify",
        }
        category = keyword_cfg.category or self.config.category
        if category:
            metadata["category"] = category

        return ContentItem(
            id=self._generate_id("youtube", "video", video_id),
            source_type=SourceType.YOUTUBE,
            title=title,
            url=url,
            content=description or None,
            author=channel_name,
            published_at=published_at,
            metadata=metadata,
            profile=keyword_cfg.profile if keyword_cfg.profile is not None else self.config.profile,
        )

    @staticmethod
    def _parse_iso_timestamp(value: Any) -> Optional[datetime]:
        if not value:
            return None
        try:
            return ensure_utc(isoparse(str(value)))
        except (TypeError, ValueError, OverflowError):
            return None
