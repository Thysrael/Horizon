"""Hacker News scraper implementation."""

from html import unescape
from datetime import datetime, timezone
from typing import List, Optional
import asyncio
import httpx
from bs4 import BeautifulSoup, NavigableString

from .base import BaseScraper, FetchResult
from ..models import Comment, ContentItem, SourceType, HackerNewsConfig

# Max top-level comments to fetch per story
TOP_COMMENTS_LIMIT = 5


def _html_text(value: str) -> str:
    """Decode HN HTML while retaining paragraph, line, and code boundaries."""
    soup = BeautifulSoup(value, "html.parser")
    blocks = ("p", "div", "li", "pre", "blockquote")
    for block in soup.find_all(blocks):
        previous = block.previous_sibling
        if (
            isinstance(previous, NavigableString)
            and previous.isspace()
            and getattr(previous.previous_sibling, "name", None) in blocks
            and block.find_parent("pre") is None
        ):
            # The preceding block already supplies the paragraph break.
            previous.extract()
        elif previous is not None and previous.name not in blocks:
            # HN often separates paragraphs with just <p>, which html.parser nests.
            block.insert_before("\n\n")
        block.append("\n\n")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    return soup.get_text().strip("\r\n")


class HackerNewsScraper(BaseScraper):
    """Scraper for Hacker News stories with top comments."""

    def __init__(self, config: HackerNewsConfig, http_client: httpx.AsyncClient):
        super().__init__(config.model_dump(), http_client)
        self.base_url = "https://hacker-news.firebaseio.com/v0"

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        if not self.config.get("enabled", True):
            return result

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
        if not story or story.get("score", 0) < self.config.get("min_score", 100):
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

    def _parse_story(self, story: dict, comments: List[dict]) -> ContentItem:
        story_id = story["id"]
        title = unescape(story.get("title", ""))
        url = story.get("url", f"https://news.ycombinator.com/item?id={story_id}")
        author = story.get("by", "unknown")
        published_at = datetime.fromtimestamp(story["time"], tz=timezone.utc)

        content = _html_text(story["text"]) if story.get("text") else None
        parsed_comments: List[Comment] = []
        for c in comments:
            # HN text is HTML; decode entities along with removing markup.
            text = _html_text(c.get("text", ""))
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
        hn_discussion_url = f"https://news.ycombinator.com/item?id={story_id}"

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
