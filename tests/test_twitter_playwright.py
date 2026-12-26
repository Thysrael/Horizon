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
from src.scrapers.twitter_playwright import _load_valid_cookie_sets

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


def _run_scrape_user(monkeypatch, tmp_path, on_load, on_scroll):
    """Run _scrape_user with X's responses arriving on page load and on each scroll."""
    handlers = {}

    def deliver(responses):
        async def handler(*args, **kwargs):
            for operation, payload in responses:
                url = f"https://x.com/i/api/graphql/abc/{operation}"
                response = SimpleNamespace(url=url, json=AsyncMock(return_value=payload))
                await handlers["response"](response)

        return handler

    clock = iter(range(0, 10_000, 5))
    monkeypatch.setattr(twitter_playwright.asyncio, "sleep", AsyncMock())
    monkeypatch.setattr(
        twitter_playwright.asyncio, "get_event_loop", lambda: SimpleNamespace(time=lambda: next(clock))
    )
    page = SimpleNamespace(
        on=lambda event, handler: handlers.update({event: handler}),
        route=AsyncMock(),
        close=AsyncMock(),
        evaluate=AsyncMock(return_value=""),
        goto=deliver(on_load),
        mouse=SimpleNamespace(move=deliver(on_scroll)),
    )
    context = SimpleNamespace(new_page=AsyncMock(return_value=page))
    return asyncio.run(_make_scraper(tmp_path)._scrape_user(context, "alice", SINCE))


ACCOUNT = {
    "__typename": "User",
    "rest_id": "42",
    "legacy": {"screen_name": "alice", "created_at": "Mon Nov 02 07:00:00 +0000 2026"},
}
POST = {
    "rest_id": "1",
    "legacy": {"full_text": "New post", "created_at": "Mon Nov 02 08:00:00 +0000 2026"},
}
PROFILE = ("UserByScreenName", {"data": {"user": {"result": ACCOUNT}}})


def _timeline(*entries):
    return ("UserTweets", {"data": {"user": {"result": {"timeline": {"entries": list(entries)}}}}})


def test_profile_response_does_not_end_the_wait_for_posts(monkeypatch, tmp_path):
    tweets = _run_scrape_user(monkeypatch, tmp_path, on_load=[PROFILE], on_scroll=[_timeline(POST)])

    assert [tweet["text"] for tweet in tweets] == ["New post"]


def test_profile_without_posts_response_is_a_failure(monkeypatch, tmp_path):
    assert _run_scrape_user(monkeypatch, tmp_path, on_load=[PROFILE], on_scroll=[]) is None


@pytest.mark.parametrize("field", ["timeline", "timeline_v2"])
def test_empty_timeline_is_not_a_failure(monkeypatch, tmp_path, field):
    empty = ("UserTweets", {"data": {"user": {"result": {field: {"timeline": {"instructions": []}}}}}})

    assert _run_scrape_user(monkeypatch, tmp_path, on_load=[PROFILE, empty], on_scroll=[]) == []


def test_empty_first_page_does_not_end_the_wait_for_posts(monkeypatch, tmp_path):
    tweets = _run_scrape_user(
        monkeypatch, tmp_path, on_load=[PROFILE, _timeline()], on_scroll=[_timeline(POST)]
    )

    assert [tweet["text"] for tweet in tweets] == ["New post"]


@pytest.mark.parametrize(
    "payload",
    [
        {"data": {"user": {"result": {"__typename": "UserUnavailable"}}}},
        {"data": {"user": {"result": {"timeline": None}}}},
        {"data": _timeline()[1]["data"], "errors": [{"message": "Timeout"}]},
    ],
    ids=["unavailable", "null timeline", "errors"],
)
def test_response_without_a_usable_timeline_is_a_failure(monkeypatch, tmp_path, payload):
    responses = [PROFILE, ("UserTweets", payload)]

    assert _run_scrape_user(monkeypatch, tmp_path, on_load=responses, on_scroll=[]) is None


def test_suggested_accounts_in_the_timeline_are_not_posts(monkeypatch, tmp_path):
    tweets = _run_scrape_user(
        monkeypatch, tmp_path, on_load=[_timeline({"user": ACCOUNT}, POST)], on_scroll=[]
    )

    assert [tweet["text"] for tweet in tweets] == ["New post"]


def test_posts_inside_an_account_object_are_found(monkeypatch, tmp_path):
    quoted = {**POST, "rest_id": "2"}
    post = {**POST, "quoted_status_result": {"result": quoted}}
    account = {**ACCOUNT, "timeline_v2": {"timeline": {"entries": [post]}}}
    response = ("UserTweets", {"data": {"user": {"result": account}}})

    tweets = _run_scrape_user(monkeypatch, tmp_path, on_load=[response], on_scroll=[])

    assert [tweet["tweet_id"] for tweet in tweets] == ["1"]


@pytest.mark.parametrize("legacy", [{"full_text": ""}, {"lang": "en"}], ids=["empty text", "no text"])
def test_post_quoted_by_a_post_without_text_is_not_counted(monkeypatch, tmp_path, legacy):
    legacy = {**legacy, "retweeted_status_result": {"result": POST}}
    post = {"rest_id": "2", "legacy": legacy, "quoted_status_result": {"result": POST}}

    assert _run_scrape_user(monkeypatch, tmp_path, on_load=[_timeline(post)], on_scroll=[]) == []
