"""Tests that source config fields flow into items for all scrapers."""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from bs4 import BeautifulSoup

from src.models import (
    GitHubSourceConfig,
    HackerNewsConfig,
    RedditConfig,
    RedditSubredditConfig,
    RedditUserConfig,
    TelegramChannelConfig,
    TelegramConfig,
    TwitterConfig,
)
from src.scrapers.github import GitHubScraper
from src.scrapers.hackernews import HackerNewsScraper
from src.scrapers.reddit import RedditScraper
from src.scrapers.telegram import TelegramScraper
from src.scrapers.twitter import TwitterScraper

_SINCE = datetime(2020, 1, 1, tzinfo=timezone.utc)
_NOW = datetime(2025, 1, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(params=[{}, {"category": "tech", "profile": "tech-news"}], ids=["unset", "configured"])
def route(request):
    return request.param


def assert_route(item, route):
    assert item.metadata["category"] == route.get("category")
    assert item.profile == route.get("profile")


def test_hackernews_category_in_metadata(route):
    cfg = HackerNewsConfig(**route)
    scraper = HackerNewsScraper(cfg, AsyncMock())
    story = {
        "id": 1,
        "title": "A story",
        "url": "https://example.com",
        "by": "user",
        "time": int(_NOW.timestamp()),
        "score": 200,
        "type": "story",
        "descendants": 10,
    }
    assert_route(scraper._parse_story(story, []), route)


# ---------------------------------------------------------------------------
# GitHub
# ---------------------------------------------------------------------------


def _github_event(event_type: str = "PushEvent") -> dict:
    return {
        "id": "42",
        "type": event_type,
        "created_at": _NOW.isoformat().replace("+00:00", "Z"),
        "actor": {"login": "alice"},
        "repo": {"name": "alice/repo"},
        "payload": {"commits": [{"message": "init"}]},
    }


def test_github_parse_event_category_in_metadata(route):
    source = GitHubSourceConfig(type="user_events", username="alice", **route)
    scraper = GitHubScraper([source], AsyncMock())
    assert_route(scraper._parse_event(_github_event(), source), route)


def test_github_release_profile_propagates():
    source = GitHubSourceConfig(
        type="repo_releases",
        owner="alice",
        repo="repo",
        profile="github-release-profile",
    )
    response = MagicMock()
    response.json.return_value = [
        {
            "id": 7,
            "published_at": _NOW.isoformat().replace("+00:00", "Z"),
            "tag_name": "v1.0.0",
            "html_url": "https://github.com/alice/repo/releases/tag/v1.0.0",
            "author": {"login": "alice"},
        }
    ]
    client = AsyncMock()
    client.get.return_value = response
    scraper = GitHubScraper([source], client)

    items = asyncio.run(scraper._fetch_repo_releases(source, _SINCE))

    assert len(items) == 1
    assert items[0].profile == "github-release-profile"


# ---------------------------------------------------------------------------
# Reddit
# ---------------------------------------------------------------------------


def _reddit_post(subreddit: str = "LocalLLaMA") -> dict:
    return {
        "id": "xyz",
        "title": "Post title",
        "is_self": True,
        "subreddit": subreddit,
        "permalink": f"/r/{subreddit}/comments/xyz/",
        "author": "tester",
        "created_utc": _NOW.timestamp(),
        "score": 100,
        "upvote_ratio": 0.95,
        "num_comments": 3,
        "selftext": "",
    }


@pytest.mark.parametrize("source", ["subreddit", "user"])
def test_reddit_listing_propagates_route(route, source):
    config = RedditConfig(enabled=True, fetch_comments=0)
    client = AsyncMock()
    client.get.return_value = httpx.Response(
        200, json={"data": {"children": [{"kind": "t3", "data": _reddit_post()}]}},
        request=httpx.Request("GET", "https://www.reddit.com/"),
    )
    scraper = RedditScraper(config, client)
    if source == "user":
        cfg = RedditUserConfig(username="alice", **route)
        items = asyncio.run(scraper._fetch_user(cfg, _SINCE))
    else:
        cfg = RedditSubredditConfig(subreddit="LocalLLaMA", min_score=1, **route)
        scraper._fetch_subreddit_html = AsyncMock(return_value=None)
        items = asyncio.run(scraper._fetch_subreddit(cfg, _SINCE))
    [item] = items
    assert_route(item, route)


def test_reddit_rss_fallback_category_in_metadata(route):
    cfg = RedditSubredditConfig(subreddit="LocalLLaMA", sort="hot", **route)
    config = RedditConfig(enabled=True, subreddits=[cfg], fetch_comments=0)

    rss_xml = f"""<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>https://www.reddit.com/r/LocalLLaMA/comments/abc/test/</id>
        <title>RSS post</title>
        <link href="https://www.reddit.com/r/LocalLLaMA/comments/abc/test/"/>
        <updated>{_NOW.strftime('%Y-%m-%dT%H:%M:%S+00:00')}</updated>
        <author><name>rssuser</name></author>
        <summary>body text</summary>
      </entry>
    </feed>"""

    client = AsyncMock()
    client.get.return_value = httpx.Response(
        200, text=rss_xml, request=httpx.Request("GET", "https://www.reddit.com/"),
    )
    [item] = asyncio.run(RedditScraper(config, client)._fetch_subreddit_rss(cfg, _SINCE))
    assert item.metadata["fallback"] == "rss"
    assert_route(item, route)


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

_TELEGRAM_MSG_HTML = """
<div class="tgme_widget_message" data-post="channel/1">
  <div class="tgme_widget_message_text js-message_text">Hello world</div>
  <time datetime="2025-01-01T12:00:00+00:00">12:00</time>
</div>
"""


def _tg_msg_el():
    return BeautifulSoup(_TELEGRAM_MSG_HTML, "html.parser").select_one(
        "div.tgme_widget_message"
    )


def test_telegram_parse_message_category_in_metadata(route):
    cfg = TelegramChannelConfig(channel="channel", **route)
    scraper = TelegramScraper(TelegramConfig(), AsyncMock())
    assert_route(scraper._parse_message(_tg_msg_el(), cfg, _SINCE), route)


def test_telegram_fetch_passes_category():
    cfg = TelegramChannelConfig(channel="channel", fetch_limit=10, category="ai-news")
    client = AsyncMock()
    client.get.return_value = httpx.Response(
        200, text=_TELEGRAM_MSG_HTML, request=httpx.Request("GET", "https://telegram.me/"),
    )
    [item] = asyncio.run(TelegramScraper(TelegramConfig(channels=[cfg]), client).fetch(_SINCE)).items
    assert item.metadata["category"] == "ai-news"


# ---------------------------------------------------------------------------
# Twitter (Apify)
# ---------------------------------------------------------------------------


def _twitter_raw_item() -> dict:
    return {
        "id": "tweet-999",
        "tweet_id": "999",
        "full_text": "Hello twitter",
        "user": {"screen_name": "alice", "name": "Alice"},
        "created_at": "Wed Jan 01 12:00:00 +0000 2025",
        "favorite_count": 10,
        "retweet_count": 2,
        "reply_count": 1,
        "is_reply": False,
        "conversation_id": "999",
    }


def test_twitter_parse_item_category_in_metadata(route):
    cfg = TwitterConfig(enabled=True, users=["alice"], **route)
    scraper = TwitterScraper(cfg, AsyncMock())
    assert_route(scraper._parse_item(_twitter_raw_item(), _SINCE), route)
