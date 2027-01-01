"""Offline tests for Playwright Twitter cookie-isolation behaviour."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.models import TwitterConfig
from src.scrapers import twitter_playwright
from src.scrapers.base import FetchResult
from src.scrapers.twitter_playwright import _get_proxy, _load_valid_cookie_sets

SINCE = datetime(2026, 11, 1, tzinfo=timezone.utc)


def test_invalid_cookie_file_does_not_block_later_valid_file(tmp_path):
    invalid = tmp_path / "x_cookies_bad.json"
    valid = tmp_path / "x_cookies_good.json"
    invalid.write_text("{", encoding="utf-8")
    valid.write_text(
        json.dumps([{"name": "auth_token", "value": "placeholder", "domain": ".x.com"}]),
        encoding="utf-8",
    )
    result = FetchResult()

    cookie_sets = _load_valid_cookie_sets([invalid, valid], result)

    assert cookie_sets == [
        (1, [{"name": "auth_token", "value": "placeholder", "domain": ".x.com", "path": "/", "secure": True, "httpOnly": False}])
    ]
    assert set(result.failures) == {"cookie_file_1"}
    assert "placeholder" not in str(result.failures)


@pytest.mark.parametrize("key", ["HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"])
def test_get_proxy_reads_uppercase_env_vars(monkeypatch, key):
    for name in (
        "PROXY", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(key, "http://proxy:3128")

    assert _get_proxy() == "http://proxy:3128"


def test_get_proxy_prefers_explicit_proxy(monkeypatch):
    for name in (
        "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://upper:3128")
    monkeypatch.setenv("PROXY", "http://explicit:3128")

    assert _get_proxy() == "http://explicit:3128"


class _FakePage:
    def __init__(self):
        self.goto = AsyncMock()
        self.close = AsyncMock()


class _FakeContext:
    def __init__(self):
        self.add_cookies = AsyncMock()
        self.new_page = AsyncMock(return_value=_FakePage())
        self.close = AsyncMock()


class _FakeBrowser:
    def __init__(self):
        self.contexts: list[_FakeContext] = []
        self.new_context = AsyncMock(side_effect=self._new_context)
        self.close = AsyncMock()

    def _new_context(self, **kwargs):
        context = _FakeContext()
        context.user_agent = kwargs.get("user_agent")
        self.contexts.append(context)
        return context


class _FakeStealthContext:
    def __init__(self, playwright):
        self._playwright = playwright

    async def __aenter__(self):
        return self._playwright

    async def __aexit__(self, *exc_info):
        return False


class _FakeStealth:
    def __init__(self, playwright):
        self._playwright = playwright

    def use_async(self, _playwright_manager):
        return _FakeStealthContext(self._playwright)


class _FakeAsyncio:
    """Delegate to the real asyncio module but skip real waiting."""

    sleep = AsyncMock()

    def __getattr__(self, name):
        return getattr(asyncio, name)


def _install_fake_playwright(monkeypatch, browser: _FakeBrowser):
    """Replace Playwright with in-memory fakes so no browser is ever launched."""
    playwright = SimpleNamespace(
        chromium=SimpleNamespace(launch=AsyncMock(return_value=browser))
    )
    monkeypatch.setattr(twitter_playwright, "PLAYWRIGHT_AVAILABLE", True)
    # raising=False: these names only exist when the optional playwright extra is installed.
    monkeypatch.setattr(
        twitter_playwright, "Stealth", lambda: _FakeStealth(playwright), raising=False
    )
    monkeypatch.setattr(
        twitter_playwright, "async_playwright", lambda: SimpleNamespace(), raising=False
    )
    monkeypatch.setattr(twitter_playwright, "asyncio", _FakeAsyncio())
    return playwright


def _make_scraper(cookie_dir, users=("karpathy",)):
    config = TwitterConfig(
        enabled=True,
        mode="playwright",
        users=list(users),
        cookie_dir=str(cookie_dir),
    )
    return twitter_playwright.TwitterPlaywrightScraper(config)


def test_all_cookie_files_invalid_retains_failures_without_launching(monkeypatch, tmp_path):
    (tmp_path / "x_cookies_a.json").write_text("{", encoding="utf-8")
    (tmp_path / "x_cookies_b.json").write_text(
        json.dumps([{"value": "placeholder", "domain": ".x.com"}]), encoding="utf-8"
    )

    browser = _FakeBrowser()
    playwright = _install_fake_playwright(monkeypatch, browser)
    scraper = _make_scraper(tmp_path)

    scraped: list[str] = []

    async def fake_scrape_user(ctx, username, since):
        scraped.append(username)
        return []

    monkeypatch.setattr(scraper, "_scrape_user", fake_scrape_user)

    result = asyncio.run(scraper.fetch(SINCE))

    assert set(result.failures) == {"cookie_file_1", "cookie_file_2"}
    assert all("Invalid cookie file" in msg for msg in result.failures.values())
    assert "placeholder" not in str(result.failures)
    assert result.status == "failure"
    assert playwright.chromium.launch.await_count == 0
    assert browser.new_context.await_count == 0
    assert scraped == []


def test_valid_cookie_file_after_malformed_one_keeps_original_numbering(
    monkeypatch, tmp_path, caplog
):
    (tmp_path / "x_cookies_a.json").write_text("{", encoding="utf-8")
    (tmp_path / "x_cookies_b.json").write_text(
        json.dumps([{"name": "auth_token", "value": "placeholder", "domain": ".x.com"}]),
        encoding="utf-8",
    )

    browser = _FakeBrowser()
    _install_fake_playwright(monkeypatch, browser)
    scraper = _make_scraper(tmp_path)

    scraped: list[str] = []

    async def fake_scrape_user(ctx, username, since):
        scraped.append(username)
        return [
            {
                "tweet_id": "1",
                "text": "hello",
                "datetime": "2026-11-01T00:00:00+00:00",
            }
        ]

    monkeypatch.setattr(scraper, "_scrape_user", fake_scrape_user)

    with caplog.at_level(logging.INFO, logger="src.scrapers.twitter_playwright"):
        result = asyncio.run(scraper.fetch(SINCE))

    assert set(result.failures) == {"cookie_file_1"}
    assert scraped == ["karpathy"]
    assert len(browser.contexts) == 1
    browser.contexts[0].add_cookies.assert_awaited_once()
    # Cookie-file index 1 (the second file) still drives the profile string.
    assert "Chrome/131.0.0.0" in browser.contexts[0].user_agent
    assert len(result.items) == 1
    assert result.successful == 1
    # Diagnostics keep the numbering of the configured cookie files, not the
    # index of the surviving entry.
    assert "Cookie #2 warm-up done" in caplog.text
    assert "with cookie #2" in caplog.text
    assert "with cookie #1" not in caplog.text
    browser.close.assert_awaited_once()


def test_escaped_post_text_is_decoded_in_title_and_content(tmp_path):
    item = _make_scraper(tmp_path)._parse_tweet(
        {
            "tweet_id": "1",
            "text": "AT&amp;T Q&amp;A: latency &lt; 10ms, was &gt; 50ms in the old build",
            "datetime": "2026-11-01T00:00:00+00:00",
        },
        "alice",
    )

    assert item is not None
    assert item.content == "AT&T Q&A: latency < 10ms, was > 50ms in the old build"
    assert item.title == "@alice: AT&T Q&A: latency < 10ms, was > 50ms in the old bu..."


ACCOUNT = {
    "__typename": "User",
    "rest_id": "42",
    "legacy": {"screen_name": "alice", "created_at": "Mon Nov 02 07:00:00 +0000 2026"},
}
POST = {
    "rest_id": "1",
    "legacy": {"full_text": "New post", "created_at": "Mon Nov 02 08:00:00 +0000 2026"},
}


def _timeline(*entries, field="timeline"):
    return {field: {"timeline": {"entries": list(entries)}}}


@pytest.fixture
def scrape(monkeypatch, tmp_path):
    """Deliver a profile on load and optionally a timeline on load or scroll."""
    clock = iter(range(0, 1000, 5))
    fake = _FakeAsyncio()
    fake.get_event_loop = lambda: SimpleNamespace(time=lambda: next(clock))
    monkeypatch.setattr(twitter_playwright, "asyncio", fake)

    def run(initial=None, *, after_scroll=None, scrolls=1, at_bottom=False, errors=None):
        handlers = {}
        scrolled = iter(range(1, 1000))

        async def send(operation, result, **extra):
            payload = {"data": {"user": {"result": result}}, **extra}
            await handlers["response"](SimpleNamespace(url=operation, json=AsyncMock(return_value=payload)))

        async def load(*args, **kwargs):
            await send("UserByScreenName", ACCOUNT)
            if initial is not None:
                await send("UserTweets", initial, errors=errors)

        async def scroll(*args):
            if next(scrolled) == scrolls and after_scroll is not None:
                await send("UserTweets", after_scroll)

        page = SimpleNamespace(
            on=handlers.__setitem__, goto=load, mouse=SimpleNamespace(move=scroll),
            route=AsyncMock(), close=AsyncMock(),
            evaluate=AsyncMock(side_effect=lambda script: at_bottom if "scrollHeight" in script else ""),
        )
        context = SimpleNamespace(new_page=AsyncMock(return_value=page))
        return asyncio.run(_make_scraper(tmp_path)._scrape_user(context, "alice", SINCE))

    return run


@pytest.mark.parametrize("initial", [None, _timeline()], ids=["profile-only", "empty-first-page"])
def test_waits_for_posts(scrape, initial):
    tweets = scrape(initial, after_scroll=_timeline({"user": ACCOUNT}, POST))
    assert [tweet["text"] for tweet in tweets] == ["New post"]


@pytest.mark.parametrize("at_bottom, last_scroll", [(True, 3), (False, 11)], ids=["at-bottom", "time-limit"])
def test_keeps_posts_from_the_last_scroll(scrape, at_bottom, last_scroll):
    timeline = _timeline(POST)
    tweets = scrape(after_scroll=timeline, scrolls=last_scroll, at_bottom=at_bottom)
    assert [tweet["text"] for tweet in tweets] == ["New post"]
    assert scrape(after_scroll=timeline, scrolls=last_scroll + 1, at_bottom=at_bottom) is None


@pytest.mark.parametrize("response", [
    pytest.param({}, id="profile-only"),
    pytest.param({"initial": {"__typename": "UserUnavailable"}}, id="unavailable"),
    pytest.param({"initial": {"timeline": None}}, id="null-timeline"),
    pytest.param({"initial": _timeline(), "errors": [{"message": "Timeout"}]}, id="graphql-error"),
])
def test_missing_or_failed_timeline_is_retryable(scrape, response):
    assert scrape(**response) is None


@pytest.mark.parametrize("field", ["timeline", "timeline_v2"])
def test_empty_timeline_is_not_a_failure(scrape, field):
    assert scrape(_timeline(field=field)) == []


def test_nested_timeline_excludes_quotes_and_reposts(scrape):
    quoted = {"result": {**POST, "rest_id": "2"}}
    post = {**POST, "quoted_status_result": quoted}
    textless = {
        "rest_id": "3",
        "legacy": {"full_text": "", "retweeted_status_result": quoted},
        "quoted_status_result": quoted,
    }
    tweets = scrape({**ACCOUNT, **_timeline(post, textless, field="timeline_v2")})
    assert [tweet["tweet_id"] for tweet in tweets] == ["1"]


def test_long_posts_and_reposts_keep_their_full_text(scrape, tmp_path):
    def post(id, text, note=None, **legacy):
        extra = {"note_tweet": {"note_tweet_results": {"result": note}}} if note else {}
        return {"rest_id": id, "legacy": {**POST["legacy"], "full_text": text, **legacy}, **extra}

    def repost(id, original):
        return post(id, "RT @bob: Cut…", retweeted_status_result={"result": original})

    note = {"text": "Write &lt; for <"}
    tweets = scrape(_timeline(
        post("1", "Cut", note),
        repost("2", post("20", "Write &amp;lt; for &lt;")),
        repost("3", post("30", "Cut", note)),
        repost("4", {"__typename": "TweetWithVisibilityResults", "tweet": post("40", "Whole")}),
        repost("5", {"__typename": "TweetTombstone"}),
        repost("6", post("60", 42)),
        post("7", "Cut", ["unexpected"]),
        post("8", "Cut", {"text": 42}),
        post("9", "Last"),
    ))
    scraper = _make_scraper(tmp_path)
    assert [scraper._parse_tweet(tweet, "alice").content for tweet in tweets] == [
        "Write &lt; for <",
        "RT @bob: Write &lt; for <",
        "RT @bob: Write &lt; for <",
        "RT @bob: Whole",
        "RT @bob: Cut…",
        "RT @bob: Cut…",
        "Cut",
        "Cut",
        "Last",
    ]
