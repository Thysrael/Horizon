"""Reddit posts and comments from Redlisten or anonymous Reddit listings."""

import asyncio
import logging
import re
from asyncio import sleep
from datetime import datetime, timezone
from functools import partial
from typing import Any, List, Optional, cast
from urllib.parse import quote, urljoin

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl

from .base import BaseScraper, FetchCache, FetchResult
from ..common.environment import getenv
from ..common.retry import retry_delay_within_budget
from ..models import (
    Comment,
    ContentItem,
    ProfileRoute,
    RedditConfig,
    RedditKeywordConfig,
    RedditSubredditConfig,
    RedditUserConfig,
    SourceType,
)

logger = logging.getLogger(__name__)

RedditTarget = RedditSubredditConfig | RedditUserConfig | RedditKeywordConfig

REDDIT_BASE = "https://www.reddit.com"
OLD_REDDIT_BASE = "https://old.reddit.com"
REDLISTEN_BASE = "https://api.redlisten.com"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/135.0.0.0 Safari/537.36"
)
REDDIT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": f"{REDDIT_BASE}/",
}
MAX_COMMENT_CONCURRENCY = 2


class RedditError(Exception):
    """Safe to report without exposing the request headers or response body."""


class RedlistenUnavailable(RedditError):
    """Only transient failures allow automatic fallback to Reddit."""


class _Redlisten:
    """Keep the key and quota state scoped to one collection run."""

    def __init__(self, client: httpx.AsyncClient, key: str):
        self.client = client
        self.headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
        self.stop_reason: str | None = None

    async def get(self, path: str, params: dict) -> Any:
        for attempt in range(2):
            if self.stop_reason:
                raise RedditError(self.stop_reason)
            try:
                response = await self.client.get(
                    REDLISTEN_BASE + path, params=params, headers=self.headers, follow_redirects=False,
                )
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
                if attempt:
                    raise RedlistenUnavailable(f"Redlisten connection failed ({type(exc).__name__}).") from None
                await sleep(1)
                continue
            except (httpx.HTTPError, UnicodeError):
                raise RedditError("Redlisten request failed. Check REDLISTEN_KEY.") from None

            status = response.status_code
            if status == 401:
                self.stop_reason = "Redlisten HTTP 401. Check REDLISTEN_KEY."
                raise RedditError(self.stop_reason)
            if status == 429 and _quota_exhausted(response):
                self.stop_reason = "Redlisten HTTP 429. Monthly quota exhausted."
                raise RedditError(self.stop_reason)
            if status != 429 and not response.is_server_error:
                break

            delay = retry_delay_within_budget(response.headers.get("Retry-After"))
            if attempt or delay is None:
                if status == 429:
                    self.stop_reason = "Redlisten HTTP 429. Rate limit reached."
                    raise RedditError(self.stop_reason)
                raise RedlistenUnavailable(f"Redlisten HTTP {status}.")
            await sleep(delay)

        if not response.is_success:
            raise RedditError(f"Redlisten HTTP {status}. Check target and plan permissions.")
        for flag in ("partial", "stale"):
            if response.headers.get(f"x-data-{flag}") == "1":
                logger.warning("Redlisten returned %s data.", flag)
        return _json_body(response)


def _quota_exhausted(response: httpx.Response) -> bool:
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return False
    return code in ("quota_exceeded", "items_quota_exceeded")


def _json_body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        raise RedditError("invalid JSON response") from None


def _listing_children(listing: dict, kind: str) -> list[dict]:
    """Both providers use Reddit listings for posts (t3) and comments (t1)."""
    match listing:
        case {"data": {"children": list(children)}}:
            return [
                child["data"] for child in children
                if isinstance(child, dict) and child.get("kind") == kind and isinstance(child.get("data"), dict)
            ]
        case _:
            raise RedditError("Invalid Reddit listing.")


def _check_listing(response: httpx.Response) -> None:
    response.raise_for_status()
    if response.url.path.rstrip("/") == "/login":
        raise RedditError("redirected to login")


def _failure_reason(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return str(exc) if isinstance(exc, RedditError) else type(exc).__name__


class RedditScraper(BaseScraper):
    """Scraper for Reddit posts and comments."""

    def __init__(self, config: RedditConfig, http_client: httpx.AsyncClient):
        super().__init__({"reddit": config}, http_client)
        self._comment_semaphore = asyncio.Semaphore(MAX_COMMENT_CONCURRENCY)

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        config: RedditConfig = self.config["reddit"]
        if not config.enabled:
            return result

        targets: list[tuple[str, RedditTarget]] = []
        targets.extend((f"r/{s.subreddit}", s) for s in config.subreddits if s.enabled)
        targets.extend((f"u/{u.username}", u) for u in config.users if u.enabled)
        targets.extend((f"search:{k.query}", k) for k in config.keywords if k.enabled)
        if not targets:
            return result

        key = getenv("REDLISTEN_KEY", "").strip() if config.provider != "anonymous" else ""
        if config.provider == "redlisten" and not key:
            result.fail("credentials", ValueError("Set REDLISTEN_KEY in .env or the environment."))
            return result
        redlisten = _Redlisten(self.client, key) if key else None
        logger.info("Reddit listing provider: %s", "Redlisten" if redlisten else "anonymous")
        comment_cache = FetchCache[list[dict]]()
        for label, target in targets:
            await result.collect(label, self._fetch_target(target, since, redlisten, comment_cache))

        return result

    async def _fetch_target(
        self, target: RedditTarget, since: datetime, redlisten: _Redlisten | None,
        comment_cache: FetchCache[list[dict]],
    ) -> List[ContentItem]:
        params: dict[str, str | int] = {"limit": min(target.fetch_limit, 100)}
        subreddit = None
        if isinstance(target, RedditSubredditConfig):
            subtype = "subreddit"
            subreddit = target.subreddit
            path = f"/r/{quote(subreddit, safe='+')}/{quote(target.sort, safe='')}.json"
            if target.sort in ("top", "controversial"):
                params["t"] = target.time_filter
        elif isinstance(target, RedditUserConfig):
            subtype = "user"
            path = f"/user/{quote(target.username, safe='')}/submitted.json"
            params["sort"] = target.sort
        else:
            if redlisten is None:
                raise RedditError("Reddit keyword search requires Redlisten. Set REDLISTEN_KEY and use auto or redlisten.")
            subtype = "search"
            path = "/search"
            params.update(q=target.query, type="link", sort="new")

        if redlisten:
            try:
                posts = _listing_children(await redlisten.get(path, params), "t3")
            except RedlistenUnavailable as exc:
                if self.config["reddit"].provider != "auto" or subtype == "search":
                    raise
                logger.warning("%s Trying anonymous Reddit for this listing.", exc)
            else:
                posts = [
                    post for post in posts
                    if not post.get("removed_by_category") and post.get("selftext") not in ("[removed]", "[deleted]")
                ]
                return await self._process_posts(posts, since, subtype, target, comment_cache, redlisten)

        posts, is_html = await self._anonymous_listing(path, params, subreddit)
        return await self._process_posts(
            posts, since, f"{subtype}-html" if is_html else subtype, target, comment_cache,
        )

    async def _anonymous_listing(
        self, path: str, params: dict, subreddit: str | None,
    ) -> tuple[list[dict], bool]:
        """Return raw posts and whether HTML supplied them (part of the stored ID)."""
        order = ("HTML", "JSON") if subreddit is not None else ("JSON", "HTML")
        failures = []
        for fmt in order:
            try:
                if fmt == "JSON":
                    listing = await self._reddit_get(REDDIT_BASE + path, {**params, "raw_json": 1})
                    return _listing_children(listing, "t3"), False

                response = await self._get_with_retry(
                    OLD_REDDIT_BASE + path.removesuffix(".json") + "/",
                    params=params,
                    headers={**REDDIT_HEADERS, "Accept": "text/html,application/xhtml+xml,*/*"},
                )
                _check_listing(response)
                posts = self._parse_old_reddit_posts(response.text, params["limit"], subreddit or "")
                if posts or subreddit is None:
                    return posts, True
                reason = "no posts found"
            except (httpx.HTTPError, RedditError) as exc:
                # Only a blocked user listing warrants retrying it as HTML.
                if not failures and fmt == "JSON" and isinstance(exc, httpx.HTTPError):
                    raise
                reason = _failure_reason(exc)
            failures.append(f"{fmt}: {reason}")

        raise RedditError(
            f"Anonymous Reddit access failed ({'; '.join(failures)}). "
            "Check public visibility or configure REDLISTEN_KEY."
        )

    def _parse_old_reddit_posts(
        self, html: str, fetch_limit: int, default_subreddit: str = ""
    ) -> List[dict]:
        soup = BeautifulSoup(html, "html.parser")
        posts = []
        for thing in soup.select("div.thing.link[data-fullname]")[:fetch_limit]:
            fullname = str(thing.get("data-fullname") or "")
            post_id = fullname.removeprefix("t3_")
            title_el = thing.select_one("a.title")
            if not post_id or not title_el:
                continue

            permalink = str(thing.get("data-permalink") or "")
            if permalink.startswith(REDDIT_BASE):
                permalink = permalink.removeprefix(REDDIT_BASE)
            if not permalink.startswith("/"):
                permalink = f"/r/{default_subreddit}/comments/{post_id}/"

            url = str(thing.get("data-url") or "")
            classes = thing.get("class") or []
            is_self = isinstance(classes, list) and "self" in classes or not url
            selftext = ""
            body_el = thing.select_one("div.expando div.usertext-body div.md")
            if body_el:
                selftext = body_el.get_text("\n", strip=True)

            posts.append(
                {
                    "id": post_id,
                    "title": title_el.get_text(" ", strip=True),
                    "is_self": is_self,
                    "subreddit": str(thing.get("data-subreddit") or default_subreddit),
                    "permalink": permalink,
                    "author": str(thing.get("data-author") or "unknown"),
                    "created_utc": self._parse_old_reddit_timestamp(thing),
                    "score": self._parse_int(thing.get("data-score")),
                    "upvote_ratio": None,
                    "num_comments": self._parse_comment_count(thing),
                    "selftext": selftext,
                    "url": url or f"{REDDIT_BASE}{permalink}",
                    "link_flair_text": self._parse_flair(thing),
                }
            )
        return posts

    @staticmethod
    def _parse_old_reddit_timestamp(thing: Any) -> float:
        timestamp = thing.get("data-timestamp")
        try:
            return int(str(timestamp)) / 1000
        except (TypeError, ValueError):
            pass

        time_el = thing.select_one("time[datetime]")
        if time_el and time_el.get("datetime"):
            try:
                parsed = datetime.fromisoformat(
                    str(time_el["datetime"]).replace("Z", "+00:00")
                )
                return parsed.timestamp()
            except ValueError:
                pass
        return 0

    @staticmethod
    def _parse_int(value: Any) -> int | None:
        try:
            return int(str(value).replace(",", ""))
        except (TypeError, ValueError):
            return None

    @classmethod
    def _parse_comment_count(cls, thing: Any) -> int:
        comments_el = thing.select_one("a.comments")
        if not comments_el:
            return 0
        match = re.search(r"[\d,]+", comments_el.get_text(" ", strip=True))
        return (cls._parse_int(match.group(0)) or 0) if match else 0

    @staticmethod
    def _parse_flair(thing: Any) -> Optional[str]:
        flair_el = thing.select_one("span.linkflairlabel")
        if not flair_el:
            return None
        flair = flair_el.get_text(" ", strip=True)
        return flair or None

    async def _process_posts(
        self, posts: list[dict], since: datetime, subtype: str,
        target: RedditTarget, comment_cache: FetchCache[list[dict]], redlisten: _Redlisten | None = None,
    ) -> List[ContentItem]:
        min_score = 0 if isinstance(target, RedditUserConfig) else target.min_score
        cutoff = since.timestamp()
        valid_posts = [
            post for post in posts[:target.fetch_limit]
            if post.get("created_utc", 0) >= cutoff and (post.get("score") or 0) >= min_score
        ]

        async def build_item(post: dict) -> ContentItem:
            comments = []
            if self.config["reddit"].fetch_comments and not (redlisten and post.get("num_comments") == 0):
                try:
                    # A listing can fall back to anonymous Reddit in auto mode.
                    comments = await comment_cache.get(
                        (redlisten is not None, post["id"]),
                        partial(self._fetch_comments, post.get("subreddit", ""), post["id"], redlisten),
                    )
                except (httpx.HTTPError, RedditError) as exc:
                    logger.warning("Reddit comments unavailable for %s (%s); keeping post", post["id"], _failure_reason(exc))
            item = self._parse_post(post, comments, subtype, target.category, target.profile)
            if redlisten:
                item.metadata["provider"] = "redlisten"
            if isinstance(target, RedditKeywordConfig):
                item.metadata["query"] = target.query
            return item

        return await asyncio.gather(*(build_item(post) for post in valid_posts))

    async def _fetch_comments(
        self, subreddit: str, post_id: str, redlisten: _Redlisten | None = None,
    ) -> List[dict]:
        fetch_limit = self.config["reddit"].fetch_comments
        params = {"limit": fetch_limit, "depth": 1, "sort": "top"}
        async with self._comment_semaphore:
            if redlisten:
                data = await redlisten.get(f"/comments/{quote(post_id, safe='')}", params)
            else:
                html_comments = await self._fetch_comments_html(subreddit, post_id, fetch_limit)
                if html_comments:
                    return html_comments
                url = f"{REDDIT_BASE}/r/{subreddit}/comments/{post_id}.json"
                data = await self._reddit_get(url, {**params, "raw_json": 1})
        if not isinstance(data, list) or len(data) < 2:
            raise RedditError("Invalid comment thread.")

        comments = [
            c for c in _listing_children(data[1], "t1")
            if c.get("body") and c["body"] not in ("[removed]", "[deleted]") and c.get("distinguished") != "moderator"
        ]
        comments.sort(key=lambda c: c.get("score") or 0, reverse=True)
        return comments[:fetch_limit]

    async def _fetch_comments_html(
        self, subreddit: str, post_id: str, fetch_limit: int
    ) -> List[dict]:
        url = f"{OLD_REDDIT_BASE}/r/{subreddit}/comments/{post_id}/"
        params = {"limit": fetch_limit, "sort": "top"}

        try:
            response = await self.client.get(
                url,
                params=params,
                headers={
                    **REDDIT_HEADERS,
                    "Accept": "text/html,application/xhtml+xml,*/*",
                },
                follow_redirects=True,
            )
            response.raise_for_status()
        except httpx.HTTPError as e:
            logger.info("Reddit old HTML comments failed for %s: %s", post_id, e)
            return []

        soup = BeautifulSoup(response.text, "html.parser")
        comments = []
        for comment_el in soup.select("div.comment[data-fullname]"):
            classes = comment_el.get("class") or []
            if isinstance(classes, list) and "deleted" in classes:
                continue
            # The first tagline is the comment's own; replies come after it.
            tagline = comment_el.select_one("p.tagline")
            if tagline and tagline.select_one(".moderator"):
                continue
            body_el = comment_el.select_one("div.usertext-body div.md")
            if not body_el:
                continue
            body = body_el.get_text("\n", strip=True)
            if not body:
                continue
            comments.append(
                {
                    "author": str(comment_el.get("data-author") or "anon"),
                    "body": body,
                    "score": self._parse_int(comment_el.get("data-score")) or 0,
                }
            )

        comments.sort(key=lambda c: c.get("score", 0), reverse=True)
        return comments[:fetch_limit]

    def _parse_post(
        self,
        post: dict,
        comments: List[dict],
        subtype: str,
        category: Optional[str] = None,
        profile: ProfileRoute = None,
    ) -> ContentItem:
        post_id = post["id"]
        title = post.get("title", "")
        is_self = post.get("is_self", False)
        subreddit = post.get("subreddit", "")
        discussion_url = f"https://www.reddit.com{post.get('permalink', '')}"

        # For link posts, use the external URL; for self posts, use the discussion URL
        # Crossposts link to the original post with a relative path.
        try:
            url = (
                discussion_url
                if is_self
                else urljoin(discussion_url, post.get("url") or discussion_url)
            )
            HttpUrl(url)
        except ValueError:
            url = discussion_url

        author = post.get("author", "unknown")
        created = datetime.fromtimestamp(post.get("created_utc", 0), tz=timezone.utc)

        content = None
        if post.get("selftext"):
            text = post["selftext"]
            if len(text) > 1500:
                text = text[:1497] + "..."
            content = text

        return ContentItem(
            id=self._generate_id("reddit", subtype, post_id),
            source_type=SourceType.REDDIT,
            title=title,
            url=cast(Any, url),
            content=content,
            comments=self._build_comments(comments),
            author=author,
            published_at=created,
            profile=profile,
            metadata={
                "score": post.get("score"),
                "upvote_ratio": post.get("upvote_ratio"),
                "num_comments": post.get("num_comments", 0),
                "subreddit": subreddit,
                "is_self": is_self,
                "flair": post.get("link_flair_text"),
                "discussion_url": discussion_url,
                "category": category,
            },
        )

    @staticmethod
    def _build_comments(comments: List[dict]) -> List[Comment]:
        parsed: List[Comment] = []
        for comment in comments:
            body = (comment.get("body") or "").strip()
            if len(body) > 500:
                body = body[:497] + "..."
            parsed.append(
                Comment(
                    text=body,
                    author=comment.get("author") or "anon",
                    score=comment.get("score") or 0,
                    source_type=SourceType.REDDIT,
                )
            )
        return parsed

    async def _reddit_get(self, url: str, params: dict) -> Any:
        response = await self._get_with_retry(url, params=params, headers=REDDIT_HEADERS)
        if response.status_code == 403:
            raise RedditError("HTTP 403")
        _check_listing(response)
        return _json_body(response)
