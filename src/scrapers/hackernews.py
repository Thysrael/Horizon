"""Hacker News scraper implementation."""

from html import unescape
from datetime import datetime, timezone
import re
from typing import List, Optional
from urllib.parse import urljoin
import asyncio
import httpx
from pydantic import HttpUrl, ValidationError

from .base import BaseScraper, FetchResult
from ..common.datetime import ensure_utc
from ..common.html import html_to_text
from ..models import Comment, ContentItem, SourceType, HackerNewsConfig

# Max top-level comments to fetch per story
TOP_COMMENTS_LIMIT = 5
HN_ITEM_PATH_RE = re.compile(r"^/?item\?id=\d+(?:[&#][^\s]*)?$")


class HackerNewsScraper(BaseScraper):
    """Scraper for Hacker News stories with top comments."""

    def __init__(self, config: HackerNewsConfig, http_client: httpx.AsyncClient):
        super().__init__(config.model_dump(), http_client)
        self.base_url = "https://hacker-news.firebaseio.com/v0"

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.config.get("enabled", True):
            return result
        since = ensure_utc(since)

        try:
            response = await self.client.get(f"{self.base_url}/topstories.json")
            response.raise_for_status()
            story_ids = response.json()

            if not isinstance(story_ids, list):
                raise ValueError("Hacker News returned an invalid story list")
        except Exception as exc:
            result.fail("topstories", exc)
            return result

        await asyncio.gather(*(
            result.collect(f"story:{story_id}", self._fetch_story_item(story_id, since))
            for story_id in story_ids[:self.config.get("fetch_top_stories", 30)]
        ))
        return result

    async def _fetch_story_item(self, story_id: int, since: datetime) -> List[ContentItem]:
        story = await self._fetch_story(story_id)
        if not story or (story.get("score") or 0) < self.config.get("min_score", 100):
            return []
        if story.get("dead") or story.get("deleted") or story.get("type", "story") != "story":
            return []
        if datetime.fromtimestamp(story["time"], tz=timezone.utc) < since:
            return []
        comments = await self._fetch_comments(story.get("kids", [])[:TOP_COMMENTS_LIMIT])
        return [self._parse_story(story, comments)]

    async def _fetch_story(self, story_id: int) -> Optional[dict]:
        response = await self.client.get(f"{self.base_url}/item/{story_id}.json")
        response.raise_for_status()
        return response.json()

    async def _fetch_comments(self, comment_ids: List[int]) -> List[dict]:
        """Fetch multiple comments concurrently."""
        if not comment_ids:
            return []

        tasks = [self._fetch_story(cid) for cid in comment_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        comments = []
        for r in results:
            if isinstance(r, dict) and r.get("text") and not r.get("deleted") and not r.get("dead"):
                comments.append(r)
        return comments

    @staticmethod
    def _resolve_story_url(raw_url: object, fallback_url: str) -> str:
        if not isinstance(raw_url, str):
            return fallback_url
        stripped = raw_url.strip()
        if not stripped:
            return fallback_url
        if HN_ITEM_PATH_RE.match(stripped):
            candidate = urljoin("https://news.ycombinator.com/", stripped)
        elif stripped.lower().startswith(("http://", "https://")):
            candidate = stripped
        else:
            return fallback_url
        try:
            HttpUrl(candidate)
            return candidate
        except (ValidationError, ValueError):
            return fallback_url

    def _parse_story(self, story: dict, comments: List[dict]) -> ContentItem:
        story_id = story["id"]
        title = unescape(story.get("title") or "")
        hn_discussion_url = f"https://news.ycombinator.com/item?id={story_id}"
        url = self._resolve_story_url(story.get("url"), hn_discussion_url)
        author = story.get("by") or "unknown"
        published_at = datetime.fromtimestamp(story["time"], tz=timezone.utc)

        content = html_to_text(story.get("text") or "", expand_shortened_links=True)
        parsed_comments: List[Comment] = []
        for c in comments:
            # HN text is HTML; decode entities along with removing markup.
            text = html_to_text(c.get("text", ""), expand_shortened_links=True)
            # Truncate very long comments
            if len(text) > 500:
                text = text[:497] + "..."
            parsed_comments.append(
                Comment(
                    text=text,
                    author=c.get("by") or "anon",
                    source_type=SourceType.HACKERNEWS,
                )
            )

        return ContentItem(
            id=self._generate_id("hackernews", "story", str(story_id)),
            source_type=SourceType.HACKERNEWS,
            title=title,
            url=url,
            content=content or None,
            comments=parsed_comments,
            author=author,
            published_at=published_at,
            profile=self.config.get("profile"),
            metadata={
                "score": story.get("score", 0),
                "descendants": story.get("descendants", 0),
                "type": story.get("type", "story"),
                "discussion_url": hn_discussion_url,
                "comment_count": len(comments),
                "category": self.config.get("category"),
            }
        )
