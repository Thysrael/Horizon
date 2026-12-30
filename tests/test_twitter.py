"""Tests for TwitterScraper."""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
from rich.console import Console

from src.cli.icons import get_icons
from src.models import Comment, SourceType, TwitterConfig
from src.scrapers.twitter import TwitterScraper, expand_twitter_discussions
from src.scrapers.twitter_playwright import TwitterPlaywrightScraper


def _make_config(**kwargs) -> TwitterConfig:
    defaults = dict(
        enabled=True,
        users=["karpathy"],
        fetch_limit=3,
        actor_id="altimis~scweet",
        apify_token_env="APIFY_TOKEN",
    )
    defaults.update(kwargs)
    return TwitterConfig(**defaults)


def _tweet(
    tweet_id: str = "123456",
    screen_name: str = "karpathy",
    text: str = "Hello world",
    created_at: str = None,
    conversation_id: str = None,
    **extra,
) -> dict:
    if created_at is None:
        now = datetime.now(timezone.utc)
        created_at = now.strftime("%a %b %d %H:%M:%S +0000 %Y")
    return {
        "id_str": tweet_id,
        "conversation_id": conversation_id or tweet_id,
        "created_at": created_at,
        "full_text": text,
        "user": {"screen_name": screen_name, "name": screen_name.capitalize()},
        "favorite_count": 10,
        "retweet_count": 2,
        "reply_count": 1,
        **extra,
    }


def _reply_row(
    tweet_id: str = "999",
    handle: str = "someone",
    text: str = "Great point!",
    likes: int = 5,
) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "id": f"tweet-{tweet_id}",
        "handle": handle,
        "text": text,
        "favorite_count": likes,
        "reply_count": 0,
        "created_at": now.strftime("%a %b %d %H:%M:%S +0000 %Y"),
        "user": {"handle": handle, "name": handle},
    }


def _run_resp(run_id="run1", dataset_id="ds1"):
    return {"data": {"id": run_id, "defaultDatasetId": dataset_id}}


def _status_resp(status="SUCCEEDED"):
    return {"data": {"status": status}}


# ---------------------------------------------------------------------------
# Existing fetch tests
# ---------------------------------------------------------------------------

def _fetch(config, handler, since=None):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TwitterScraper(config, client).fetch(
                since or datetime.now(timezone.utc) - timedelta(hours=1)
            )

    return asyncio.run(run())


def _no_request(request):
    pytest.fail(f"Unexpected Apify request: {request.url.path}")


@pytest.mark.parametrize("options", [{"enabled": False}, {"users": [], "keywords": []}])
def test_inactive_sources_skip_apify(monkeypatch, options):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    result = _fetch(_make_config(**options), _no_request)
    assert result.status == "empty"
    assert result.successful == 0


@pytest.mark.parametrize("options", [{}, {"users": [], "keywords": ["AI"]}])
def test_missing_token_reports_credentials_failure(monkeypatch, options):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    result = _fetch(_make_config(**options), _no_request)
    assert result.status == "failure"
    assert set(result.failures) == {"credentials"}


def test_successful_fetch_returns_items(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    tweets = [_tweet("1"), _tweet("2", text="Another tweet")]

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=tweets)
        raise AssertionError(f"Unexpected: {request.url}")

    result = _fetch(_make_config(profile="twitter-profile"), handler, since).items

    assert len(result) == 2
    assert result[0].source_type.value == "twitter"
    assert result[0].metadata["favorite_count"] == 10
    assert result[0].profile == "twitter-profile"


def test_playwright_parse_tweet_propagates_profile():
    scraper = TwitterPlaywrightScraper(
        _make_config(profile="playwright-profile"), http_client=None
    )
    item = scraper._parse_tweet(
        {
            "tweet_id": "123",
            "text": "Hello from Playwright",
            "datetime": datetime.now(timezone.utc).isoformat(),
        },
        "karpathy",
    )

    assert item is not None
    assert item.profile == "playwright-profile"


def test_metadata_keys_aligned_for_analyzer(monkeypatch):
    """Analyzer reads favorite_count/retweet_count/reply_count — verify they are set."""
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    tweets = [_tweet("42", **{"favorite_count": 99, "retweet_count": 7, "reply_count": 3})]

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=tweets)
        raise AssertionError(f"Unexpected: {request.url}")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    result = asyncio.run(TwitterScraper(_make_config(), client).fetch(since)).items
    asyncio.run(client.aclose())

    assert len(result) == 1
    meta = result[0].metadata
    assert meta["favorite_count"] == 99
    assert meta["retweet_count"] == 7
    assert meta["reply_count"] == 3
    assert meta["tweet_id"] == "42"
    assert "conversation_id" in meta


def test_filters_old_tweets(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc)
    old = (since - timedelta(hours=2)).strftime("%a %b %d %H:%M:%S +0000 %Y")

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=[_tweet("1", created_at=old)])
        raise AssertionError(f"Unexpected: {request.url}")

    result = _fetch(_make_config(), handler, since)
    assert result.status == "empty"
    assert result.successful == 1


@pytest.mark.parametrize("options,source,status", [
    ({}, "profiles", "FAILED"),
    ({"users": [], "keywords": ["AI"]}, "search:AI", "TIMED-OUT"),
])
def test_failed_run_reports_source_without_fetching_dataset(monkeypatch, options, source, status):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp(status))
        pytest.fail(f"Unexpected request: {request.url.path}")

    result = _fetch(_make_config(**options), handler)
    assert calls == ["POST", "GET"]
    assert result.status == "failure"
    assert "failed or timed out" in result.failures[source]


@pytest.mark.parametrize("options,source", [
    ({}, "profiles"), ({"users": [], "keywords": ["AI"]}, "search:AI"),
])
def test_start_run_http_error_reports_source(monkeypatch, options, source):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    result = _fetch(_make_config(**options), lambda r: httpx.Response(500, text="error"))
    assert result.status == "failure"
    assert "Failed to start" in result.failures[source]


def test_no_results_item_skipped(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=[{"noResults": True}, _tweet("99")])
        raise AssertionError(f"Unexpected: {request.url}")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    result = asyncio.run(TwitterScraper(_make_config(), client).fetch(since)).items
    asyncio.run(client.aclose())

    assert len(result) == 1
    assert result[0].id == "twitter:tweet:99"


def test_iso_date_fallback(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    iso_tweet = _tweet("77")
    iso_tweet["created_at"] = datetime.now(timezone.utc).isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=[iso_tweet])
        raise AssertionError(f"Unexpected: {request.url}")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    result = asyncio.run(TwitterScraper(_make_config(), client).fetch(since)).items
    asyncio.run(client.aclose())
    assert len(result) == 1


def test_url_constructed_when_missing(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    tweet = _tweet("55", screen_name="testuser")
    tweet.pop("url", None)

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=[tweet])
        raise AssertionError(f"Unexpected: {request.url}")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    result = asyncio.run(TwitterScraper(_make_config(), client).fetch(since)).items
    asyncio.run(client.aclose())

    assert len(result) == 1
    assert "testuser" in str(result[0].url)
    assert "55" in str(result[0].url)


# ---------------------------------------------------------------------------
# Keyword search fetch tests
# ---------------------------------------------------------------------------

def test_keywords_only_fetch_returns_items(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    tweets = [_tweet("k1", text="LLM news")]
    posted = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            posted["n"] += 1
            posted["payload"] = json.loads(request.content)
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=tweets)
        raise AssertionError(f"Unexpected: {request.url}")

    result = _fetch(_make_config(users=[], keywords=["LLM"]), handler, since).items

    assert len(result) == 1
    assert result[0].id == "twitter:tweet:k1"
    assert posted["n"] == 1
    assert posted["payload"]["source_mode"] == "search"
    assert posted["payload"]["search_query"] == "LLM"
    assert posted["payload"]["search_sort"] == "Latest"
    assert posted["payload"]["max_items"] == 100


def test_keyword_failure_does_not_drop_user_tweets(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    user_tweets = [_tweet("u1", text="from timeline")]

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            body = json.loads(request.content)
            if body.get("source_mode") == "profiles":
                return httpx.Response(200, json=_run_resp("run-users", "ds-users"))
            return httpx.Response(200, json=_run_resp("run-kw", "ds-kw"))
        if request.url.path.endswith("/run-users"):
            return httpx.Response(200, json=_status_resp("SUCCEEDED"))
        if request.url.path.endswith("/run-kw"):
            return httpx.Response(200, json=_status_resp("FAILED"))
        if "/datasets/ds-users" in request.url.path:
            return httpx.Response(200, json=user_tweets)
        if "/datasets/ds-kw" in request.url.path:
            raise AssertionError("failed keyword run should not fetch dataset")
        raise AssertionError(f"Unexpected: {request.url}")

    result = _fetch(_make_config(users=["karpathy"], keywords=["AI"]), handler, since)

    assert len(result.items) == 1
    assert result.items[0].id == "twitter:tweet:u1"
    assert result.status == "partial_failure"
    assert set(result.failures) == {"search:AI"}


def test_keyword_no_results_returns_empty(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=[{"noResults": True}])
        raise AssertionError(f"Unexpected: {request.url}")

    result = _fetch(_make_config(users=[], keywords=["nobody-uses-this"]), handler, since)
    assert result.status == "empty"
    assert result.successful == 1


def test_users_and_keywords_dedupe_by_id(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    shared = _tweet("same", text="seen twice")

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            body = json.loads(request.content)
            if body.get("source_mode") == "profiles":
                return httpx.Response(200, json=_run_resp("run-users", "ds-users"))
            return httpx.Response(200, json=_run_resp("run-kw", "ds-kw"))
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=[shared])
        raise AssertionError(f"Unexpected: {request.url}")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    result = asyncio.run(
        TwitterScraper(
            _make_config(users=["karpathy"], keywords=["LLM"]), client
        ).fetch(since)
    ).items
    asyncio.run(client.aclose())

    assert len(result) == 1
    assert result[0].id == "twitter:tweet:same"


def test_playwright_keywords_only_skips_without_users():
    scraper = TwitterPlaywrightScraper(
        _make_config(users=[], keywords=["LLM"], mode="playwright"),
        http_client=None,
    )
    result = asyncio.run(scraper.fetch(datetime.now(timezone.utc)))
    assert result.items == []
    assert result.status == "failure"
    assert "keywords" in result.failures


def test_playwright_browser_failure_is_reported(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import src.scrapers.twitter_playwright as module

    @asynccontextmanager
    async def browser_context():
        yield SimpleNamespace(chromium=SimpleNamespace(launch=AsyncMock(side_effect=RuntimeError("browser missing"))))

    monkeypatch.setattr(module, "PLAYWRIGHT_AVAILABLE", True)
    monkeypatch.setattr(module, "async_playwright", lambda: None, raising=False)
    monkeypatch.setattr(module, "Stealth", lambda: SimpleNamespace(use_async=lambda _: browser_context()))
    (tmp_path / "x_cookies_test.json").write_text("[]")
    scraper = TwitterPlaywrightScraper(_make_config(mode="playwright", cookie_dir=str(tmp_path)))

    result = asyncio.run(scraper.fetch(datetime.now(timezone.utc)))
    assert result.status == "failure"
    assert result.failures["browser"] == "RuntimeError: browser missing"


# ---------------------------------------------------------------------------
# Reply fetch tests
# ---------------------------------------------------------------------------

def test_fetch_replies_disabled_by_default():
    """fetch_reply_text defaults to False — verify config default."""
    cfg = TwitterConfig()
    assert cfg.fetch_reply_text is False


def test_fetch_replies_returns_typed_comments(monkeypatch):
    """When fetch_reply_text=True, replies come back as typed comments."""
    monkeypatch.setenv("APIFY_TOKEN", "test_token")

    replies = [
        _reply_row("r1", "alice", "Interesting take!", likes=20),
        _reply_row("r2", "bob", "I disagree because...", likes=5),
        _reply_row("r3", "carol", "Great point!", likes=15),
        _reply_row("r4", "dave", "Low quality reply", likes=0),
    ]

    run_counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "/runs" in request.url.path and request.method == "POST":
            run_counter["n"] += 1
            ds = f"ds{run_counter['n']}"
            return httpx.Response(200, json=_run_resp(f"run{run_counter['n']}", ds))
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=replies)
        raise AssertionError(f"Unexpected: {request.url}")

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    cfg = _make_config(
        fetch_reply_text=True,
        max_replies_per_tweet=3,
        reply_min_likes=1,
    )
    scraper = TwitterScraper(cfg, client)

    from src.models import ContentItem, SourceType
    from datetime import datetime, timezone

    item = ContentItem(
        id="twitter:tweet:42",
        source_type=SourceType.TWITTER,
        title="@karpathy: test tweet",
        url="https://twitter.com/karpathy/status/42",
        content="test tweet body",
        author="Andrej Karpathy",
        published_at=datetime.now(timezone.utc),
        metadata={"tweet_id": "42", "conversation_id": "42"},
    )

    comments = asyncio.run(scraper.fetch_replies_for_item(item))
    asyncio.run(client.aclose())

    # min_likes=1 filters out dave (0 likes); max 3 returned sorted by score
    assert comments == [
        Comment(
            text="Interesting take!",
            author="alice",
            score=20,
            replies=0,
            source_type=SourceType.TWITTER,
        ),
        Comment(
            text="Great point!",
            author="carol",
            score=15,
            replies=0,
            source_type=SourceType.TWITTER,
        ),
        Comment(
            text="I disagree because...",
            author="bob",
            score=5,
            replies=0,
            source_type=SourceType.TWITTER,
        ),
    ]
    assert item.comments == []


def test_reply_expansion_caps_attempts_and_returns_only_changed_tweets(monkeypatch):
    config = _make_config(fetch_reply_text=True, max_tweets_to_expand=3)
    scraper = TwitterScraper(config, None)
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    tweets = [scraper._parse_item(_tweet(str(i)), since) for i in range(4)]
    reply = Comment(text="reply", author="reader", source_type=SourceType.TWITTER)
    tweets[1].comments = [reply]
    fetch = AsyncMock(side_effect=[RuntimeError("timeout"), [reply], [reply]])
    monkeypatch.setattr(TwitterScraper, "fetch_replies_for_item", fetch)
    logs = []

    changed = asyncio.run(expand_twitter_discussions(tweets, config, icons=get_icons(), log=logs.append))

    assert [call.args[0] for call in fetch.await_args_list] == tweets[:3]
    assert changed == [tweets[2]]
    assert any("timeout" in message for message in logs)
    assert [len(item.comments) for item in tweets] == [0, 1, 1, 0]


def test_reply_expansion_prints_brackets_as_text(monkeypatch):
    config = _make_config(fetch_reply_text=True)
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    tweets = [TwitterScraper(config, None)._parse_item(_tweet(str(i)), since) for i in range(2)]
    tweets[0].title = "@dev: use the [/health] endpoint"
    reply = Comment(text="reply", author="reader", source_type=SourceType.TWITTER)
    fetch = AsyncMock(side_effect=[[reply], RuntimeError("bad [/reply]")])
    monkeypatch.setattr(TwitterScraper, "fetch_replies_for_item", fetch)
    console = Console(record=True, width=200)

    changed = asyncio.run(expand_twitter_discussions(tweets, config, icons=get_icons(), log=console.print))

    assert changed == [tweets[0]]
    output = console.export_text()
    assert "replies added to: @dev: use the [/health] endpoint" in output
    assert "bad [/reply]" in output


@pytest.mark.parametrize("options", [{"enabled": False}, {"fetch_reply_text": False}, {"mode": "playwright"}])
def test_reply_expansion_skips_unavailable_modes(monkeypatch, options):
    config = _make_config(**{"fetch_reply_text": True, **options})
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    tweet = TwitterScraper(config, None)._parse_item(_tweet(), since)
    fetch = AsyncMock()
    monkeypatch.setattr(TwitterScraper, "fetch_replies_for_item", fetch)

    assert asyncio.run(expand_twitter_discussions([tweet], config, icons=get_icons())) == []
    fetch.assert_not_awaited()


def test_append_discussion_content_appends_to_comments_without_touching_body():
    from src.models import ContentItem

    item = ContentItem(
        id="twitter:tweet:1",
        source_type=SourceType.TWITTER,
        title="test",
        url="https://twitter.com/x/status/1",
        content="original text",
        author="x",
        published_at=datetime.now(timezone.utc),
        metadata={},
    )
    reply = Comment(
        text="reply text",
        author="alice",
        score=5,
        replies=1,
        source_type=SourceType.TWITTER,
    )
    changed = TwitterScraper.append_discussion_content(item, [reply])
    assert changed is True
    assert item.content == "original text"
    assert item.comments == [reply]


def test_append_discussion_content_empty_lines_no_change():
    from src.models import ContentItem

    item = ContentItem(
        id="twitter:tweet:2",
        source_type=SourceType.TWITTER,
        title="test",
        url="https://twitter.com/x/status/2",
        content="original",
        author="x",
        published_at=datetime.now(timezone.utc),
        metadata={},
    )
    changed = TwitterScraper.append_discussion_content(item, [])
    assert changed is False
    assert item.content == "original"
    assert item.comments == []


def test_append_discussion_content_deduplicates_by_source_author_and_text():
    from src.models import ContentItem

    existing = Comment(
        text="reply text",
        author="alice",
        score=5,
        replies=1,
        source_type=SourceType.TWITTER,
    )
    same_identity_different_counts = Comment(
        text="reply text",
        author="alice",
        score=99,
        replies=7,
        source_type=SourceType.TWITTER,
    )
    same_text_from_other_source = Comment(
        text="reply text",
        author="alice",
        score=5,
        replies=0,
        source_type=SourceType.REDDIT,
    )
    new_reply = Comment(
        text="another reply",
        author="bob",
        score=1,
        replies=0,
        source_type=SourceType.TWITTER,
    )
    item = ContentItem(
        id="twitter:tweet:3",
        source_type=SourceType.TWITTER,
        title="test",
        url="https://twitter.com/x/status/3",
        content="original",
        author="x",
        published_at=datetime.now(timezone.utc),
        comments=[existing],
    )

    changed = TwitterScraper.append_discussion_content(
        item,
        [same_identity_different_counts, same_text_from_other_source, new_reply],
    )

    assert changed is True
    assert item.comments == [existing, same_text_from_other_source, new_reply]
    assert TwitterScraper.append_discussion_content(item, [same_identity_different_counts]) is False
    assert len(item.comments) == 3


def test_reply_text_is_truncated_to_280_characters():
    scraper = TwitterScraper(_make_config(), None)
    item = scraper._parse_item(_tweet("42"), datetime.now(timezone.utc) - timedelta(days=1))
    assert item is not None

    comments = scraper._extract_reply_comments(
        item,
        [_reply_row("long", "alice", text="x" * 300, likes=3)],
        3,
    )

    assert comments == [
        Comment(
            text="x" * 280,
            author="alice",
            score=3,
            replies=0,
            source_type=SourceType.TWITTER,
        )
    ]


def test_fetch_replies_no_conversation_id_returns_empty(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=[]))
    client = httpx.AsyncClient(transport=transport)
    cfg = _make_config(fetch_reply_text=True)
    scraper = TwitterScraper(cfg, client)

    from src.models import ContentItem, SourceType

    item = ContentItem(
        id="twitter:tweet:x",
        source_type=SourceType.TWITTER,
        title="test",
        url="https://twitter.com/x/status/x",
        content="body",
        author="x",
        published_at=datetime.now(timezone.utc),
        metadata={},  # no conversation_id
    )
    result = asyncio.run(scraper.fetch_replies_for_item(item))
    asyncio.run(client.aclose())
    assert result == []


def test_poll_timeout_includes_http_request_time(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock
    from types import SimpleNamespace
    import src.scrapers.twitter as module

    clock = [0.0]
    timeouts = []

    async def get(*args, **kwargs):
        timeouts.append(kwargs["timeout"])
        clock[0] += 6.0
        response = MagicMock()
        response.json.return_value = {"data": {"status": "SUCCEEDED" if len(timeouts) == 2 else "RUNNING"}}
        return response

    async def sleep(delay):
        clock[0] += delay

    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: clock[0]), raising=False)
    monkeypatch.setattr(module, "_MAX_WAIT", 10)
    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    scraper = TwitterScraper(TwitterConfig(), AsyncMock())
    scraper.client.get.side_effect = get
    assert asyncio.run(scraper._wait_for_run("synthetic-token", "synthetic-run")) is False
    assert timeouts == [10.0, 1.0]


def test_poll_wall_clock_budget_cancels_a_blocked_request(monkeypatch):
    from unittest.mock import AsyncMock
    import src.scrapers.twitter as module

    monkeypatch.setattr(module, "_MAX_WAIT", 0.05)
    cancelled = []

    async def blocked_request(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    async def run():
        scraper = TwitterScraper(TwitterConfig(), AsyncMock())
        scraper.client.get.side_effect = blocked_request
        result = await asyncio.wait_for(
            scraper._wait_for_run("synthetic-token", "synthetic-run"), timeout=0.5,
        )
        assert result is False
        assert cancelled == [True]

    asyncio.run(run())


def test_poll_error_warning_redacts_apify_token(monkeypatch, caplog):
    token = "synthetic-secret-token"
    monkeypatch.setattr("src.scrapers.twitter.asyncio.sleep", AsyncMock())
    responses = iter([
        httpx.Response(500),
        httpx.Response(200, json={"data": {"status": "SUCCEEDED"}}),
    ])

    def handler(request):
        return next(responses)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TwitterScraper(_make_config(), client)._wait_for_run(token, "run1")

    with caplog.at_level(logging.WARNING, logger="src.scrapers.twitter"):
        assert asyncio.run(run()) is True
    assert "Error polling Apify run run1: HTTP 500" in caplog.text
    assert token not in caplog.text


def test_apify_requests_send_token_in_authorization_header_not_url(monkeypatch, caplog):
    token = "synthetic-secret-token"
    monkeypatch.setenv("APIFY_TOKEN", token)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "/runs" in request.url.path and request.method == "POST":
            return httpx.Response(200, json=_run_resp())
        if "/actor-runs/" in request.url.path:
            return httpx.Response(200, json=_status_resp())
        if "/datasets/" in request.url.path:
            return httpx.Response(200, json=[_tweet("1")])
        raise AssertionError(f"Unexpected: {request.url}")

    with caplog.at_level(logging.INFO, logger="httpx"):
        result = _fetch(_make_config(), handler)

    assert len(result.items) == 1
    assert len(seen) == 3
    for request in seen:
        assert request.headers.get("Authorization") == f"Bearer {token}"
        assert "token" not in request.url.params
        assert token not in str(request.url)
    assert token not in caplog.text


@pytest.mark.parametrize("stage, status", [("start", 401), ("dataset", 500)])
def test_apify_error_causes_omit_token(stage, status):
    token = "synthetic-secret-token"

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(status))
        async with httpx.AsyncClient(transport=transport) as client:
            scraper = TwitterScraper(_make_config(), client)
            if stage == "start":
                await scraper._start_run_with_payload(token, {"source_mode": "profiles"})
            else:
                await scraper._fetch_dataset(token, "ds1")

    with pytest.raises(RuntimeError) as exc_info:
        asyncio.run(run())

    assert token not in str(exc_info.value)
    assert token not in str(exc_info.value.__cause__)


def test_playwright_does_not_attribute_nested_quoted_tweets_to_timeline_owner(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import src.scrapers.twitter_playwright as module

    callbacks = {}
    quoted = {"rest_id": "quoted", "legacy": {
        "full_text": "Someone else's claim", "created_at": "Tue Jan 01 00:00:00 +0000 2030",
    }}
    payload = {"entries": [{"result": {"rest_id": "original", "legacy": {
        "full_text": "Timeline owner comments on a quote", "created_at": "Tue Jan 01 00:00:00 +0000 2030",
    }, "quoted_status_result": {"result": quoted}}}]}
    page = SimpleNamespace(
        on=lambda event, handler: callbacks.update({event: handler}),
        route=AsyncMock(), close=AsyncMock(), evaluate=AsyncMock(return_value=""),
    )

    async def goto(*args, **kwargs):
        await callbacks["response"](SimpleNamespace(
            url="https://x.com/i/api/graphql/UserTweets", json=AsyncMock(return_value=payload),
        ))

    page.goto = goto
    monkeypatch.setattr(module.asyncio, "sleep", AsyncMock())
    scraper = TwitterPlaywrightScraper(_make_config())
    items = asyncio.run(scraper._scrape_user(
        SimpleNamespace(new_page=AsyncMock(return_value=page)), "owner",
        datetime(2029, 1, 1, tzinfo=timezone.utc),
    ))
    assert [item["tweet_id"] for item in items] == ["original"]
    assert items[0]["text"] == "Timeline owner comments on a quote"


def test_post_link_uses_the_numeric_id():
    item = TwitterScraper(_make_config(), None)._parse_item(
        _reply_row("1996300676012376299", handle="alice"),
        datetime.now(timezone.utc) - timedelta(days=1),
    )

    assert str(item.url) == "https://twitter.com/alice/status/1996300676012376299"


def test_self_replies_use_account_handle_not_display_name():
    scraper = TwitterScraper(_make_config(), None)
    raw = _tweet("original", screen_name="karpathy")
    raw["user"]["name"] = "Andrej Karpathy"
    item = scraper._parse_item(raw, datetime.now(timezone.utc) - timedelta(days=1))
    comments = scraper._extract_reply_comments(item, [
        _reply_row("self", handle="KARPATHY", text="Author follow-up", likes=100),
        _reply_row("other", handle="alice", text="Independent discussion", likes=10),
    ], 3)
    assert item.author == "Andrej Karpathy"
    assert len(comments) == 1
    assert comments[0].author == "alice"
    assert comments[0].text == "Independent discussion"
    assert comments[0].source_type is SourceType.TWITTER
    assert "Author follow-up" not in comments[0].text
