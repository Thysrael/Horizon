import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import AsyncMock

import httpx
import pytest

from src.common.environment import workspace_environment
from src.models import (
    Comment,
    RedditConfig,
    RedditSubredditConfig,
    RedditUserConfig,
    SourceType,
    SourcesConfig,
)
from src.scrapers.reddit import REDDIT_HEADERS, RedditScraper


@pytest.fixture(autouse=True)
def clear_redlisten_key(monkeypatch):
    monkeypatch.delenv("REDLISTEN_KEY", raising=False)


def _make_config(fetch_comments=1, profile=None, *, subreddits=("LocalLLaMA",)):
    return RedditConfig(
        enabled=True,
        subreddits=[
            RedditSubredditConfig(subreddit=name, sort="hot", fetch_limit=1, min_score=1, profile=profile)
            for name in subreddits
        ],
        users=[],
        fetch_comments=fetch_comments,
    )


def _fetch(handler, config, since=None):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await RedditScraper(config, client).fetch(
                since or datetime.now(timezone.utc) - timedelta(hours=1)
            )

    return asyncio.run(run())


def _listing_payload() -> dict:
    now = datetime.now(timezone.utc)
    return {
        "data": {
            "children": [
                {
                    "kind": "t3",
                    "data": {
                        "id": "abc123",
                        "title": "Test post",
                        "is_self": True,
                        "subreddit": "LocalLLaMA",
                        "permalink": "/r/LocalLLaMA/comments/abc123/test_post/",
                        "author": "tester",
                        "created_utc": now.timestamp(),
                        "score": 42,
                        "upvote_ratio": 0.97,
                        "num_comments": 5,
                        "selftext": "post body",
                    },
                }
            ]
        }
    }


@pytest.mark.parametrize("delay, status, attempts", [(5, 200, 2), (3600, 429, 1)])
def test_reddit_429_http_date_respects_wait_budget(scraper_sleep, delay, status, attempts):
    requests = []
    now = datetime.now(timezone.utc)
    retry_at = now + timedelta(seconds=delay)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": format_datetime(retry_at, usegmt=True)},
            )
        return httpx.Response(200, json={"ok": True})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    scraper = RedditScraper(_make_config(fetch_comments=0), client)

    response = asyncio.run(scraper._get_with_retry("https://www.reddit.com/test", params={}, headers=REDDIT_HEADERS))
    asyncio.run(client.aclose())
    assert response.status_code == status
    assert len(requests) == attempts
    assert scraper_sleep.await_count == attempts - 1
    if scraper_sleep.await_count:
        assert scraper_sleep.await_args.args[0] in {4, 5}


def _old_listing_html() -> str:
    timestamp_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return f"""
    <!doctype html>
    <div class="thing link self" data-fullname="t3_old123"
         data-subreddit="LocalLLaMA" data-author="old_author"
         data-score="42" data-timestamp="{timestamp_ms}"
         data-permalink="/r/LocalLLaMA/comments/old123/test_post/">
      <a class="title" href="/r/LocalLLaMA/comments/old123/test_post/">Old HTML post</a>
      <a class="comments">7 comments</a>
      <div class="expando"><div class="usertext-body"><div class="md">old body</div></div></div>
    </div>
    """


def _old_listing_html_for(subreddit: str, post_id: str) -> str:
    timestamp_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return f"""
    <!doctype html>
    <div class="thing link self" data-fullname="t3_{post_id}"
         data-subreddit="{subreddit}" data-author="old_author"
         data-score="42" data-timestamp="{timestamp_ms}"
         data-permalink="/r/{subreddit}/comments/{post_id}/test_post/">
      <a class="title" href="/r/{subreddit}/comments/{post_id}/test_post/">{subreddit} post</a>
      <a class="comments">7 comments</a>
      <div class="expando"><div class="usertext-body"><div class="md">old body</div></div></div>
    </div>
    """


def _old_comments_html() -> str:
    return """
    <!doctype html>
    <div class="comment" data-fullname="t1_c1" data-author="alice" data-score="10">
      <div class="usertext-body"><div class="md">first old comment</div></div>
    </div>
    <div class="comment" data-fullname="t1_c2" data-author="bob" data-score="2">
      <div class="usertext-body"><div class="md">second old comment</div></div>
    </div>
    """


def test_old_reddit_comments_skip_moderator_comments_but_not_their_neighbours():
    def comment(author, score, tagline, replies=""):
        return f"""
        <div class="thing comment" data-fullname="t1_{author}" data-author="{author}" data-score="{score}">
          <div class="entry"><p class="tagline">{tagline}</p>
            <div class="usertext-body"><div class="md">comment by {author}</div></div></div>
          <div class="child">{replies}</div>
        </div>"""

    moderator = (
        '<a class="author moderator">AutoModerator</a>'
        '<span class="userattrs">[<a class="moderator">M</a>]</span>'
    )
    page = comment("AutoModerator", 100, moderator) + comment(
        "alice", 20, '<a class="author">alice</a>', replies=comment("mod", 5, moderator)
    )
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=page))
    client = httpx.AsyncClient(transport=transport)
    scraper = RedditScraper(_make_config(fetch_comments=3), client)

    comments = asyncio.run(scraper._fetch_comments_html("LocalLLaMA", "p1", 3))
    asyncio.run(client.aclose())

    assert [c["author"] for c in comments] == ["alice"]


def test_reddit_fetch_uses_browser_like_headers():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=_old_listing_html())

    _fetch(handler, _make_config(fetch_comments=0))

    assert len(requests) == 1
    assert requests[0].url.host == "old.reddit.com"
    assert requests[0].headers["user-agent"] == REDDIT_HEADERS["User-Agent"]
    assert requests[0].headers["accept-language"] == REDDIT_HEADERS["Accept-Language"]
    assert requests[0].headers["referer"] == REDDIT_HEADERS["Referer"]


def test_reddit_comment_403_degrades_to_post_without_comments():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "old.reddit.com":
            return httpx.Response(500, text="old reddit unavailable")
        if request.url.path.endswith("/hot.json"):
            return httpx.Response(200, json=_listing_payload())
        if "/comments/" in request.url.path:
            return httpx.Response(403, text="blocked")
        raise AssertionError(f"unexpected url: {request.url}")

    items = _fetch(handler, _make_config(fetch_comments=3)).items

    assert len(items) == 1
    assert items[0].title == "Test post"
    assert items[0].content == "post body"
    assert items[0].comments == []


def test_reddit_listing_uses_old_reddit_first():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "old.reddit.com" and request.url.path.endswith("/hot/"):
            return httpx.Response(200, text=_old_listing_html())
        raise AssertionError(f"unexpected url: {request.url}")

    items = _fetch(handler, _make_config(fetch_comments=0, profile="subreddit-profile")).items

    assert [str(request.url.host) for request in requests] == ["old.reddit.com"]
    assert len(items) == 1
    assert items[0].title == "Old HTML post"
    assert items[0].content == "old body"
    assert items[0].author == "old_author"
    assert items[0].metadata["score"] == 42
    assert items[0].metadata["num_comments"] == 7
    assert items[0].profile == "subreddit-profile"


def test_reddit_html_listing_retries_once_after_429(scraper_sleep):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        if request.url.host == "old.reddit.com" and request.url.path.endswith("/hot/"):
            return httpx.Response(200, text=_old_listing_html())
        raise AssertionError(f"unexpected url: {request.url}")

    result = _fetch(handler, _make_config(fetch_comments=0))

    assert [request.url.host for request in requests] == ["old.reddit.com", "old.reddit.com"]
    assert result.status == "success"
    assert [item.title for item in result.items] == ["Old HTML post"]
    scraper_sleep.assert_awaited_once_with(5)


def test_reddit_listing_filtered_by_min_score_does_not_fall_back():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "old.reddit.com":
            return httpx.Response(200, text=_old_listing_html())
        raise AssertionError(f"unexpected url: {request.url}")

    config = _make_config(fetch_comments=0)
    config.subreddits[0].min_score = 100  # the listed post has 42 points
    result = _fetch(handler, config)

    assert [request.url.host for request in requests] == ["old.reddit.com"]
    assert result.items == []
    assert result.failures == {}


def test_login_redirect_is_not_an_empty_listing():
    def handler(request):
        if request.url.path == "/login/":
            return httpx.Response(200, text="Sign in")
        if request.url.host == "old.reddit.com":
            return httpx.Response(302, headers={"Location": "/login/?reason=lor2"})
        return httpx.Response(403 if request.url.path.endswith(".json") else 404)

    config = _make_config(fetch_comments=0)
    config.users = [RedditUserConfig(username="tester")]
    result = _fetch(handler, config, datetime.now(timezone.utc))
    assert result.status == "failure"
    assert "HTML: redirected to login; JSON: HTTP 403" in result.failures["r/LocalLLaMA"]
    assert "JSON: HTTP 403; HTML: redirected to login" in result.failures["u/tester"]


@pytest.mark.parametrize("status,reason", [(403, "HTTP 403"), (200, "invalid JSON response")])
def test_reddit_failed_anonymous_listing_stops_after_json(status, reason):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "old.reddit.com":
            return httpx.Response(500, text="old reddit unavailable")
        if request.url.path.endswith("/hot.json"):
            return httpx.Response(status, text="<html>blocked</html>", headers={"Content-Type": "text/html"})
        raise AssertionError(f"unexpected url: {request.url}")

    result = _fetch(handler, _make_config(fetch_comments=0), datetime(2029, 12, 31, tzinfo=timezone.utc))

    assert [request.url.path for request in requests] == [
        "/r/LocalLLaMA/hot/",
        "/r/LocalLLaMA/hot.json",
    ]
    assert result.status == "failure"
    assert f"HTML: HTTP 500; JSON: {reason}" in result.failures["r/LocalLLaMA"]


def test_reddit_user_profile_propagates() -> None:
    config = RedditConfig(
        enabled=True,
        subreddits=[],
        users=[RedditUserConfig(username="tester", profile="user-profile")],
        fetch_comments=0,
    )
    scraper = RedditScraper(config, AsyncMock())
    payload = _listing_payload()
    del payload["data"]["children"][0]["data"]["score"]
    scraper._reddit_get = AsyncMock(return_value=payload)

    items = asyncio.run(
        scraper.fetch(datetime.now(timezone.utc) - timedelta(hours=1))
    ).items

    assert len(items) == 1
    assert items[0].profile == "user-profile"
    assert items[0].metadata["score"] is None


def test_reddit_comments_use_old_reddit_first():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "old.reddit.com" and request.url.path.endswith("/hot/"):
            return httpx.Response(200, text=_old_listing_html())
        if request.url.host == "old.reddit.com" and "/comments/old123/" in request.url.path:
            return httpx.Response(200, text=_old_comments_html())
        raise AssertionError(f"unexpected url: {request.url}")

    items = _fetch(handler, _make_config(fetch_comments=2)).items

    assert [str(request.url.host) for request in requests] == [
        "old.reddit.com",
        "old.reddit.com",
    ]
    assert len(items) == 1
    assert items[0].content == "old body"
    assert "Top Comments" not in (items[0].content or "")
    assert items[0].comments == [
        Comment(
            text="first old comment",
            author="alice",
            score=10,
            source_type=SourceType.REDDIT,
        ),
        Comment(
            text="second old comment",
            author="bob",
            score=2,
            source_type=SourceType.REDDIT,
        ),
    ]


def test_overlapping_listings_share_only_successful_comments_per_fetch():
    config = RedditConfig(provider="anonymous", fetch_comments=1, subreddits=[
        RedditSubredditConfig(subreddit="LocalLLaMA", sort=sort, profile=sort, category=sort)
        for sort in ("hot", "top")
    ])
    calls = 0

    def handler(request):
        nonlocal calls
        if "/comments/" not in request.url.path:
            return httpx.Response(200, text=_old_listing_html())
        if request.url.path.endswith(".json"):
            return httpx.Response(200, json=[])  # Invalid comment thread after empty HTML.
        calls += 1
        if calls == 1:
            return httpx.Response(200, text="")
        return httpx.Response(200, text=_old_comments_html())

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            scraper = RedditScraper(config, client)
            since = datetime.now(timezone.utc) - timedelta(hours=1)
            hot, top = (await scraper.fetch(since)).items
            assert calls == 2  # The first listing's failure must not suppress the second.
            assert hot.comments == []
            assert [c.text for c in top.comments] == ["first old comment"]

            hot, top = (await scraper.fetch(since)).items
            assert calls == 3  # One fresh request shared by this round's two listings.
            assert [(i.profile, i.metadata["category"]) for i in (hot, top)] == [
                ("hot", "hot"), ("top", "top"),
            ]
            assert hot.comments == top.comments and hot.comments[0] is not top.comments[0]

    asyncio.run(run())


def test_reddit_post_truncates_body_and_comments_without_mixing_them():
    scraper = RedditScraper(_make_config(fetch_comments=0), AsyncMock())
    post = {
        "id": "long1",
        "title": "Long post",
        "is_self": True,
        "subreddit": "LocalLLaMA",
        "permalink": "/r/LocalLLaMA/comments/long1/long_post/",
        "author": "op",
        "created_utc": datetime.now(timezone.utc).timestamp(),
        "score": 42,
        "selftext": "a" * 1600,
    }

    item = scraper._parse_post(
        post,
        [{"author": "alice", "body": "b" * 510, "score": 7}],
        "subreddit",
        profile="tech-news",
    )

    assert item is not None
    assert len(item.content or "") == 1500
    assert (item.content or "").endswith("...")
    assert item.comments == [
        Comment(
            text="b" * 497 + "...",
            author="alice",
            score=7,
            source_type=SourceType.REDDIT,
        )
    ]
    assert "b" * 10 not in (item.content or "")


def test_reddit_post_without_selftext_or_comments_uses_none_and_empty_list():
    scraper = RedditScraper(_make_config(fetch_comments=0), AsyncMock())
    post = {
        "id": "link1",
        "title": "A link post",
        "is_self": False,
        "subreddit": "LocalLLaMA",
        "permalink": "/r/LocalLLaMA/comments/link1/a_link_post/",
        "author": "op",
        "created_utc": datetime.now(timezone.utc).timestamp(),
        "score": 42,
        "url": "https://example.com/article",
        "selftext": "",
    }

    item = scraper._parse_post(post, [], "subreddit", profile="tech-news")

    assert item is not None
    assert item.content is None
    assert item.comments == []


def test_reddit_subreddits_are_fetched_sequentially():
    requests = []
    local_done = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if "/r/LocalLLaMA/" in request.url.path:
            await asyncio.sleep(0)
            local_done.set()
            return httpx.Response(200, text=_old_listing_html_for("LocalLLaMA", "local123"))
        if "/r/MachineLearning/" in request.url.path:
            assert local_done.is_set()
            return httpx.Response(
                200, text=_old_listing_html_for("MachineLearning", "ml123")
            )
        raise AssertionError(f"unexpected url: {request.url}")

    config = _make_config(fetch_comments=0, subreddits=("LocalLLaMA", "MachineLearning"))
    items = _fetch(handler, config).items

    assert requests == ["/r/LocalLLaMA/hot/", "/r/MachineLearning/hot/"]
    assert [item.metadata["subreddit"] for item in items] == [
        "LocalLLaMA",
        "MachineLearning",
    ]


@pytest.mark.parametrize("mode", ["json", "blocked", "malformed", "timeout", "disabled", "cancelled", "zero"])
def test_redlisten_fetches_comments_best_effort(mode, monkeypatch):
    monkeypatch.setenv("REDLISTEN_KEY", "only-for-redlisten")
    monkeypatch.setattr("src.scrapers.reddit.sleep", AsyncMock())
    requests = []

    def handler(request):
        requests.append(request)
        if "/comments/" in request.url.path:
            assert request.url.params["limit"] == "1"
            assert request.url.params["sort"] == "top"
            if mode == "cancelled":
                raise asyncio.CancelledError()
            if mode == "timeout":
                raise httpx.ReadTimeout("comments unavailable", request=request)
            if mode == "malformed":
                return httpx.Response(200, json=[{}, {"data": None}])
            if mode == "json":
                return httpx.Response(200, json=[{}, {"data": {"children": [
                    {"kind": "t1", "data": {"body": "mod", "score": 99, "distinguished": "moderator"}},
                    {"kind": "t1", "data": {"body": "[removed]", "score": 50}},
                    {"kind": "t1", "data": {"author": "bob", "body": "lower comment", "score": 2}},
                    {"kind": "t1", "data": {"author": "alice", "body": "top comment", "score": 10}},
                ]}}])
            return httpx.Response(403)
        listing = _listing_payload()
        if mode == "zero":
            listing["data"]["children"][0]["data"]["num_comments"] = 0
        return httpx.Response(200, json=listing)

    config = _make_config(fetch_comments=0 if mode == "disabled" else 1)
    if mode == "cancelled":
        with pytest.raises(asyncio.CancelledError):
            _fetch(handler, config)
        return
    result = _fetch(handler, config)
    assert result.status == "success"
    [item] = result.items
    assert item.content == "post body"
    assert item.metadata["provider"] == "redlisten"
    assert item.metadata["score"] == 42
    assert item.id == "reddit:subreddit:abc123"
    if mode == "json":
        assert item.comments == [
            Comment(
                text="top comment",
                author="alice",
                score=10,
                source_type=SourceType.REDDIT,
            )
        ]
    else:
        assert item.comments == []
    count = {"disabled": 0, "zero": 0, "timeout": 2}.get(mode, 1)
    assert [r.url.path for r in requests] == ["/r/LocalLLaMA/hot.json"] + ["/comments/abc123"] * count
    for request in requests:
        assert request.url.host == "api.redlisten.com"
        assert request.headers["authorization"] == "Bearer only-for-redlisten"
        assert "only-for-redlisten" not in str(request.url)


@pytest.mark.parametrize("mode", ["empty", "low_score", "old", "removed", "deleted"])
def test_redlisten_filtered_posts_do_not_trigger_comments_or_fallback(mode, monkeypatch):
    monkeypatch.setenv("REDLISTEN_KEY", "test")
    requests = []

    def handler(request):
        requests.append(request)
        listing = _listing_payload()
        post = listing["data"]["children"][0]["data"]
        if mode == "empty":
            listing["data"]["children"].clear()
        elif mode == "low_score":
            post["score"] = 0
        elif mode == "old":
            post["created_utc"] = 1
        else:
            post["selftext"] = f"[{mode}]"
        return httpx.Response(200, json=listing)

    result = _fetch(handler, _make_config())
    assert result.status == "empty"
    assert [r.url.host for r in requests] == ["api.redlisten.com"]


@pytest.mark.parametrize(
    ("sort", "expected"),
    [("top", "week"), ("controversial", "week"), ("hot", None), ("new", None)],
)
def test_redlisten_passes_time_filter(sort, expected, monkeypatch):
    monkeypatch.setenv("REDLISTEN_KEY", "test")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=_listing_payload())

    config = _make_config(fetch_comments=0)
    config.subreddits[0].sort = sort
    config.subreddits[0].time_filter = "week"
    assert _fetch(handler, config).status == "success"
    assert requests[0].url.params.get("t") == expected
    assert requests[0].url.params["limit"] == "1"


def test_redlisten_user_and_keyword_posts_respect_target_routing():
    sources = SourcesConfig(reddit=RedditConfig(
        users=[RedditUserConfig(username="alice", sort="new", profile="other", fetch_limit=3)],
        keywords=[
            {"query": " AI Agent ", "profile": "news", "category": "ml", "fetch_limit": 4},
            {"query": "unused", "enabled": False},
        ],
        fetch_comments=0,
    ))
    assert sources.for_profile("news").enabled_target_counts() == {"reddit": 1}
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=_listing_payload())

    with workspace_environment({"REDLISTEN_KEY": "workspace-key"}):
        result = _fetch(handler, sources.reddit)
    assert result.successful == 2
    user, keyword = result.items
    assert user.profile == "other" and keyword.profile == "news"
    assert keyword.metadata["query"] == "AI Agent" and keyword.metadata["category"] == "ml"
    assert [r.url.path for r in requests] == ["/user/alice/submitted.json", "/search"]
    assert dict(requests[0].url.params) == {"limit": "3", "sort": "new"}
    assert dict(requests[1].url.params) == {"q": "AI Agent", "limit": "4", "type": "link", "sort": "new"}
    assert all(r.headers["authorization"] == "Bearer workspace-key" for r in requests)


def test_redlisten_process_environment_precedes_workspace_and_anonymous_opts_out(monkeypatch):
    requests = []

    def handler(request):
        requests.append((request.url.host, request.headers.get("authorization")))
        if request.url.host == "old.reddit.com":
            return httpx.Response(200, text=_old_listing_html())
        return httpx.Response(200, json=_listing_payload())

    config = _make_config(fetch_comments=0)
    monkeypatch.setenv("REDLISTEN_KEY", "env")
    with workspace_environment({"REDLISTEN_KEY": "workspace"}):
        assert _fetch(handler, config).status == "success"
    config.provider = "anonymous"
    assert _fetch(handler, config).status == "success"
    assert requests == [
        ("api.redlisten.com", "Bearer env"), ("old.reddit.com", None),
    ]


@pytest.mark.parametrize("key", [None, "", "   "])
def test_missing_redlisten_key_fails_for_required_targets(monkeypatch, key):
    if key is not None:
        monkeypatch.setenv("REDLISTEN_KEY", key)
    config = _make_config()
    config.provider = "redlisten"
    result = _fetch(lambda _: pytest.fail("network"), config)
    assert result.status == "failure"
    assert "REDLISTEN_KEY" in result.failures["credentials"]
    search = RedditConfig(keywords=[{"query": "AI"}])
    result = _fetch(lambda _: pytest.fail("network"), search)
    assert "REDLISTEN_KEY" in result.failures["search:AI"]


@pytest.mark.parametrize("provider", ["auto", "redlisten"])
@pytest.mark.parametrize("failure", ["timeout", "server"])
def test_redlisten_unavailable_retries_then_only_auto_tries_anonymous(monkeypatch, provider, failure):
    monkeypatch.setenv("REDLISTEN_KEY", "test-key")
    wait = AsyncMock()
    monkeypatch.setattr("src.scrapers.reddit.sleep", wait)
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.host == "api.redlisten.com":
            if failure == "timeout":
                raise httpx.ConnectTimeout("test-key")
            return httpx.Response(503, headers={"Retry-After": "3"})
        assert "authorization" not in request.headers
        return httpx.Response(200, text=_old_listing_html())

    config = _make_config(fetch_comments=0)
    config.provider = provider
    result = _fetch(handler, config)
    wait.assert_awaited_once_with(1 if failure == "timeout" else 3)
    hosts = ["api.redlisten.com"] * 2
    if provider == "auto":
        assert result.status == "success"
        hosts.append("old.reddit.com")
    else:
        assert result.status == "failure"
        assert "test-key" not in str(result.failures)
    assert [r.url.host for r in requests] == hosts


def test_redlisten_fallback_is_local_to_one_listing_and_its_comments(monkeypatch):
    monkeypatch.setenv("REDLISTEN_KEY", "test-key")
    monkeypatch.setattr("src.scrapers.reddit.sleep", AsyncMock())
    requests = []

    def handler(request):
        requests.append((request.url.host, request.url.path))
        if request.url.host == "old.reddit.com":
            assert "authorization" not in request.headers
            html = _old_comments_html() if "/comments/" in request.url.path else _old_listing_html()
            return httpx.Response(200, text=html)
        if request.url.path == "/r/one/hot.json":
            return httpx.Response(503)
        if request.url.path == "/comments/abc123":
            return httpx.Response(200, json=[{}, {"data": {"children": []}}])
        return httpx.Response(200, json=_listing_payload())

    result = _fetch(handler, _make_config(subreddits=("one", "two")))
    assert result.status == "success"
    first, second = result.items
    assert first.id == "reddit:subreddit-html:old123"
    assert first.comments[0].text == "first old comment"
    assert second.metadata["provider"] == "redlisten"
    assert requests == [
        ("api.redlisten.com", "/r/one/hot.json"),
        ("api.redlisten.com", "/r/one/hot.json"),
        ("old.reddit.com", "/r/one/hot/"),
        ("old.reddit.com", "/r/LocalLLaMA/comments/old123/"),
        ("api.redlisten.com", "/r/two/hot.json"),
        ("api.redlisten.com", "/comments/abc123"),
    ]


@pytest.mark.parametrize("status", [302, 401, 403, 429, 200])
def test_redlisten_denial_or_malformed_data_does_not_fall_back_or_leak(monkeypatch, status, caplog):
    monkeypatch.setenv("REDLISTEN_KEY", "private-value")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, headers={"Location": "https://example.com"},
                              json={"error": {"code": "quota_exceeded", "message": "private-value"}})

    result = _fetch(handler, _make_config())
    assert result.status == "failure"
    assert len(requests) == 1
    assert "private-value" not in str(result.failures) + caplog.text


@pytest.mark.parametrize("code", ["quota_exceeded", "items_quota_exceeded"])
def test_redlisten_monthly_quota_stops_remaining_targets(monkeypatch, code):
    monkeypatch.setenv("REDLISTEN_KEY", "test")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(429, json={"error": {"code": code}})

    result = _fetch(handler, _make_config(subreddits=("one", "two")))
    assert len(requests) == 1
    assert set(result.failures) == {"r/one", "r/two"}
    assert "Monthly quota" in result.failures["r/one"]


def test_redlisten_short_rate_limit_recovers(monkeypatch):
    monkeypatch.setenv("REDLISTEN_KEY", "test")
    wait = AsyncMock()
    monkeypatch.setattr("src.scrapers.reddit.sleep", wait)
    responses = iter([httpx.Response(429, headers={"Retry-After": "2"}), httpx.Response(200, json=_listing_payload())])
    result = _fetch(lambda _: next(responses), _make_config(fetch_comments=0))
    assert result.status == "success"
    wait.assert_awaited_once_with(2)


def test_old_reddit_crosspost_relative_url_keeps_the_listing():
    timestamp_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    html = _old_listing_html() + f"""
    <div class="thing link" data-fullname="t3_cross1"
         data-subreddit="LocalLLaMA" data-author="crossposter"
         data-score="42" data-timestamp="{timestamp_ms}"
         data-url="/r/MachineLearning/comments/orig99/original_post/"
         data-permalink="/r/LocalLLaMA/comments/cross1/original_post/">
      <a class="title" href="/r/MachineLearning/comments/orig99/original_post/">Crosspost</a>
    </div>
    """

    config = _make_config(fetch_comments=0)
    config.subreddits[0].fetch_limit = 2
    result = _fetch(lambda _: httpx.Response(200, text=html), config)

    assert result.failures == {}
    assert [(item.title, str(item.url)) for item in result.items] == [
        (
            "Old HTML post",
            "https://www.reddit.com/r/LocalLLaMA/comments/old123/test_post/",
        ),
        (
            "Crosspost",
            "https://www.reddit.com/r/MachineLearning/comments/orig99/original_post/",
        ),
    ]


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "/r/MachineLearning/comments/orig99/original_post/",
            "https://www.reddit.com/r/MachineLearning/comments/orig99/original_post/",
        ),
        ("https://example.com/article?x=1", "https://example.com/article?x=1"),
        ("https://example.com/" + "a" * 2100, "https://www.reddit.com/r/tester/comments/post1/title/"),
        ("https://example.com:bad/", "https://www.reddit.com/r/tester/comments/post1/title/"),
        ("http://[invalid", "https://www.reddit.com/r/tester/comments/post1/title/"),
    ],
)
def test_reddit_json_link_post_url_is_absolute(url, expected):
    payload = _listing_payload()
    payload["data"]["children"][0]["data"].update(
        is_self=False, url=url, permalink="/r/tester/comments/post1/title/"
    )
    config = RedditConfig(
        enabled=True,
        subreddits=[],
        users=[RedditUserConfig(username="tester")],
        fetch_comments=0,
    )
    scraper = RedditScraper(config, AsyncMock())
    scraper._reddit_get = AsyncMock(return_value=payload)

    result = asyncio.run(scraper.fetch(datetime.now(timezone.utc) - timedelta(hours=1)))

    assert result.failures == {}
    assert [str(item.url) for item in result.items] == [expected]


@pytest.mark.parametrize("status, attribute, expected", [
    (403, 'data-score="0"', 0),
    (403, "", None),
    (200, 'data-score="42"', 42),  # A block page instead of JSON.
])
def test_reddit_user_json_falls_back_to_old_html(status, attribute, expected):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/submitted.json"):
            return httpx.Response(status, text="<html>blocked</html>", headers={"Content-Type": "text/html"})
        if request.url.host == "old.reddit.com" and request.url.path == "/user/spez/submitted/":
            return httpx.Response(200, text=_old_listing_html().replace('data-score="42"', attribute))
        raise AssertionError(f"unexpected url: {request.url}")

    config = RedditConfig(
        enabled=True,
        subreddits=[],
        users=[RedditUserConfig(username="spez", fetch_limit=5, profile="user-profile")],
        fetch_comments=0,
    )
    result = _fetch(handler, config)

    assert [r.url.path for r in requests] == ["/user/spez/submitted.json", "/user/spez/submitted/"]
    assert requests[1].url.params["sort"] == "new"
    assert requests[1].url.params["limit"] == "5"
    assert len(result.items) == 1
    assert result.items[0].title == "Old HTML post"
    assert result.items[0].profile == "user-profile"
    assert result.items[0].metadata["score"] == expected


def test_comments_of_at_most_two_posts_are_requested_at_once():
    running, most = 0, 0

    async def handler(request):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1
        return httpx.Response(200, text=_old_comments_html())

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            scraper = RedditScraper(_make_config(fetch_comments=2), client)
            return await asyncio.gather(*(scraper._fetch_comments("LocalLLaMA", f"p{i}") for i in range(6)))

    comments = asyncio.run(run())

    assert [len(found) for found in comments] == [2] * 6
    assert most == 2
