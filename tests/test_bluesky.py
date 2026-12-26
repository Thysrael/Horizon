from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from io import StringIO
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from pydantic import ValidationError
from rich.console import Console

from src.cli.icons import get_icons
from src.models import (
    BlueskyConfig,
    BlueskyKeywordConfig,
    BlueskyUserConfig,
    Config,
    SourceType,
)
from src.scrapers import BlueskyScraper as ExportedBlueskyScraper
from src.scrapers.bluesky import (
    AUTHOR_FEED_XRPC,
    DEFAULT_API_BASE,
    MAX_RETRY_AFTER_SEC,
    SEARCH_API_BASE,
    SEARCH_POSTS_XRPC,
    BlueskyScraper,
    _retry_after_seconds,
)
from src.scrapers.collector import SourceCollector, sub_source_label


SINCE = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)
NOW = "2026-12-26T09:00:00.000Z"
OLD = "2026-12-24T09:00:00.000Z"
API_BASE = "https://public.api.bsky.app"


def _post(
    rkey: str,
    *,
    handle: str = "jay.bsky.social",
    did: str = "did:plc:jay",
    text: str = "Hello from Bluesky",
    created_at: str = NOW,
    likes: int = 10,
    reposts: int = 2,
    replies: int = 1,
    display_name: str = "Jay",
    embed: dict | None = None,
    reply: dict | None = None,
) -> dict:
    record = {
        "$type": "app.bsky.feed.post",
        "text": text,
        "createdAt": created_at,
    }
    if reply is not None:
        record["reply"] = reply
    post = {
        "uri": f"at://{did}/app.bsky.feed.post/{rkey}",
        "cid": f"cid-{rkey}",
        "author": {
            "did": did,
            "handle": handle,
            "displayName": display_name,
        },
        "record": record,
        "likeCount": likes,
        "repostCount": reposts,
        "replyCount": replies,
        "indexedAt": created_at,
    }
    if embed is not None:
        post["embed"] = embed
    return post


def _feed(*posts: dict, reasons: list | None = None) -> dict:
    entries = []
    for index, post in enumerate(posts):
        item = {"post": post}
        if reasons and index < len(reasons) and reasons[index] is not None:
            item["reason"] = reasons[index]
        entries.append(item)
    return {"feed": entries}


def _search(*posts: dict) -> dict:
    return {"posts": list(posts)}


def _external_embed(
    uri: str = "https://example.com/article",
    title: str = "Example Article",
    description: str = "A longer description of the link.",
) -> dict:
    return {
        "$type": "app.bsky.embed.external#view",
        "external": {"uri": uri, "title": title, "description": description},
    }


def _quoted_embed(text: str = "The quoted post body") -> dict:
    return {
        "$type": "app.bsky.embed.record#view",
        "record": {
            "$type": "app.bsky.embed.record#viewRecord",
            "uri": "at://did:plc:other/app.bsky.feed.post/quoted",
            "author": {"handle": "other.bsky.social", "displayName": "Other"},
            "value": {"$type": "app.bsky.feed.post", "text": text, "createdAt": NOW},
        },
    }


def _quote_with_media_embed() -> dict:
    return {
        "$type": "app.bsky.embed.recordWithMedia#view",
        "record": {
            "record": {
                "$type": "app.bsky.embed.record#viewRecord",
                "uri": "at://did:plc:other/app.bsky.feed.post/quoted-media",
                "value": {
                    "$type": "app.bsky.feed.post",
                    "text": "Quoted with a card",
                    "createdAt": NOW,
                },
            }
        },
        "media": _external_embed(
            uri="https://example.com/media",
            title="Media Title",
            description="Media description",
        ),
    }


def _user_config(**overrides) -> BlueskyUserConfig:
    values = {"handle": "jay.bsky.social", "fetch_limit": 30}
    values.update(overrides)
    return BlueskyUserConfig(**values)


def _keyword_config(**overrides) -> BlueskyKeywordConfig:
    values = {"query": "open source"}
    values.update(overrides)
    return BlueskyKeywordConfig(**values)


def _config(*, users=None, keywords=None, **overrides) -> BlueskyConfig:
    values = {
        "enabled": True,
        "users": users if users is not None else [_user_config()],
        "keywords": keywords if keywords is not None else [],
    }
    values.update(overrides)
    return BlueskyConfig(**values)


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_package_export_is_the_scraper_class() -> None:
    assert ExportedBlueskyScraper is BlueskyScraper


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("jay.bsky.social", "jay.bsky.social"),
        ("@jay.bsky.social", "jay.bsky.social"),
        ("  @jay.bsky.social  ", "jay.bsky.social"),
        ("@@custom.handle", "custom.handle"),
    ],
)
def test_handle_normalization_strips_leading_at(raw, expected) -> None:
    assert BlueskyUserConfig(handle=raw).handle == expected


def test_keyword_sort_rejects_unknown_values() -> None:
    with pytest.raises(ValidationError, match="sort"):
        BlueskyKeywordConfig(query="ai", sort="hot")


def test_author_feed_parses_posts_and_builds_canonical_url() -> None:
    post = _post("3kabc", text="First line of the post\nMore detail")
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_feed(post))

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(_config(), client).fetch(SINCE)

    result = asyncio.run(run())
    assert result.status == "success"
    assert len(result.items) == 1
    item = result.items[0]
    assert item.source_type is SourceType.BLUESKY
    assert item.title == "First line of the post"
    assert item.content == "First line of the post\nMore detail"
    assert str(item.url) == "https://bsky.app/profile/jay.bsky.social/post/3kabc"
    assert item.author == "Jay"
    assert item.id == "bluesky:post:did:plc:jay/app.bsky.feed.post/3kabc"
    assert item.metadata == {
        "handle": "jay.bsky.social",
        "display_name": "Jay",
        "likes": 10,
        "reposts": 2,
        "replies": 1,
    }
    assert requests[0].url.path.endswith("/" + AUTHOR_FEED_XRPC)
    assert requests[0].url.params["actor"] == "jay.bsky.social"
    assert requests[0].url.params["limit"] == "30"
    assert requests[0].url.params["filter"] == "posts_no_replies"


def test_keyword_search_uses_search_endpoint_and_records_query() -> None:
    post = _post("search1", handle="news.bsky.social", text="LLM release notes")
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_search(post))

    config = _config(
        users=[],
        keywords=[_keyword_config(query="open source", lang="en", sort="top", fetch_limit=12)],
        profile="tech-news",
    )

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(config, client).fetch(SINCE)

    result = asyncio.run(run())
    assert len(result.items) == 1
    item = result.items[0]
    assert item.metadata["query"] == "open source"
    assert item.metadata["handle"] == "news.bsky.social"
    assert item.profile == "tech-news"
    params = requests[0].url.params
    assert requests[0].url.path.endswith("/" + SEARCH_POSTS_XRPC)
    assert str(requests[0].url).startswith(SEARCH_API_BASE)
    assert params["q"] == "open source"
    assert params["limit"] == "12"
    assert params["sort"] == "top"
    assert params["lang"] == "en"
    assert params["since"] == "2026-12-25T12:00:00.000Z"


def test_embeds_and_quoted_posts_enrich_title_and_content() -> None:
    external_only = _post(
        "ext",
        text="",
        embed=_external_embed(
            uri="https://example.com/story",
            title="External Headline",
            description="Why this matters.",
        ),
    )
    quoted = _post("quote", text="Sharing this take", embed=_quoted_embed("Original argument"))
    both = _post("both", text="Read this", embed=_quote_with_media_embed())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_feed(external_only, quoted, both))

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(_config(), client).fetch(SINCE)

    by_rkey = {str(item.url).rsplit("/", 1)[-1]: item for item in asyncio.run(run()).items}

    assert by_rkey["ext"].title == "External Headline"
    assert "External Headline" in by_rkey["ext"].content
    assert "Why this matters." in by_rkey["ext"].content
    assert "https://example.com/story" in by_rkey["ext"].content
    assert by_rkey["ext"].metadata["external_url"] == "https://example.com/story"

    assert by_rkey["quote"].title == "Sharing this take"
    assert "Original argument" in by_rkey["quote"].content

    assert by_rkey["both"].title == "Read this"
    assert "Quoted with a card" in by_rkey["both"].content
    assert "Media Title" in by_rkey["both"].content
    assert "https://example.com/media" in by_rkey["both"].content
    assert by_rkey["both"].metadata["external_url"] == "https://example.com/media"


def test_since_filter_drops_older_posts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_feed(
                _post("old", text="Yesterday", created_at=OLD),
                _post("new", text="Today", created_at=NOW),
            ),
        )

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(_config(), client).fetch(SINCE)

    items = asyncio.run(run()).items
    assert [item.title for item in items] == ["Today"]


def test_min_likes_filter() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_feed(
                _post("quiet", text="Low engagement", likes=2),
                _post("loud", text="High engagement", likes=20),
            ),
        )

    async def run():
        async with _client(handler) as client:
            scraper = BlueskyScraper(_config(users=[_user_config(min_likes=10)]), client)
            return await scraper.fetch(SINCE)

    items = asyncio.run(run()).items
    assert [item.title for item in items] == ["High engagement"]


def test_exclude_replies_sets_filter_and_drops_reply_records() -> None:
    requests = []
    reply_ref = {
        "root": {"uri": "at://did:plc:jay/app.bsky.feed.post/root", "cid": "c1"},
        "parent": {"uri": "at://did:plc:jay/app.bsky.feed.post/parent", "cid": "c2"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json=_feed(
                _post("reply", text="A reply", reply=reply_ref),
                _post("top", text="A top-level post"),
            ),
        )

    async def run(exclude_replies: bool):
        async with _client(handler) as client:
            scraper = BlueskyScraper(
                _config(users=[_user_config(exclude_replies=exclude_replies)]),
                client,
            )
            return await scraper.fetch(SINCE)

    excluded = asyncio.run(run(True))
    assert requests[0].url.params["filter"] == "posts_no_replies"
    assert [item.title for item in excluded.items] == ["A top-level post"]

    included = asyncio.run(run(False))
    assert requests[1].url.params["filter"] == "posts_with_replies"
    assert [item.title for item in included.items] == ["A reply", "A top-level post"]


def test_exclude_reposts_skips_reason_repost_feed_items() -> None:
    reason = {"$type": "app.bsky.feed.defs#reasonRepost", "by": {"handle": "reposter.bsky.social"}}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_feed(
                _post("orig", text="Original post"),
                _post("boost", text="Someone else's post", handle="other.bsky.social"),
                reasons=[None, reason],
            ),
        )

    async def run(exclude_reposts: bool):
        async with _client(handler) as client:
            scraper = BlueskyScraper(
                _config(users=[_user_config(exclude_reposts=exclude_reposts)]),
                client,
            )
            return await scraper.fetch(SINCE)

    excluded = asyncio.run(run(True))
    assert [item.title for item in excluded.items] == ["Original post"]
    included = asyncio.run(run(False))
    assert [item.title for item in included.items] == ["Original post", "Someone else's post"]


def test_fetch_limit_caps_parsed_items_and_request_param() -> None:
    posts = [_post(f"p{i}", text=f"Post {i}") for i in range(5)]
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_feed(*posts))

    async def run():
        async with _client(handler) as client:
            scraper = BlueskyScraper(_config(users=[_user_config(fetch_limit=2)]), client)
            return await scraper.fetch(SINCE)

    items = asyncio.run(run()).items
    assert [item.title for item in items] == ["Post 0", "Post 1"]
    assert requests[0].url.params["limit"] == "2"


def test_deduplicates_the_same_post_from_user_and_keyword_search() -> None:
    shared = _post("shared", text="Seen in both places")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(AUTHOR_FEED_XRPC):
            return httpx.Response(200, json=_feed(shared, _post("only-user", text="User only")))
        return httpx.Response(200, json=_search(shared, _post("only-search", text="Search only")))

    config = _config(keywords=[_keyword_config()])

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(config, client).fetch(SINCE)

    result = asyncio.run(run())
    titles = [item.title for item in result.items]
    assert titles.count("Seen in both places") == 1
    assert "User only" in titles
    assert "Search only" in titles
    assert len(result.items) == 3


@pytest.mark.parametrize(
    "header, expected",
    [
        ("7", 7),
        ("Mon, 01 Jan 2029 00:00:07 GMT", 7),
        ("Sun, 31 Dec 2028 23:59:00 GMT", 0),
        ("try later", 5),
        (None, 5),
        ("3600", 60),
        ("Mon, 01 Jan 2030 00:00:00 GMT", 60),
    ],
)
def test_retry_after_seconds_parses_delta_and_http_date(header, expected, monkeypatch) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2029, 1, 1, tzinfo=timezone.utc)

    monkeypatch.setattr("src.scrapers.bluesky.datetime", Clock)
    assert _retry_after_seconds(header, now=Clock(2029, 1, 1, tzinfo=timezone.utc)) == expected
    assert expected <= MAX_RETRY_AFTER_SEC


def test_http_429_retries_after_retry_after_header(monkeypatch) -> None:
    sleep = AsyncMock()
    monkeypatch.setattr("src.scrapers.bluesky.asyncio.sleep", sleep)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, json=_feed(_post("ok", text="Recovered")))

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(_config(), client).fetch(SINCE)

    result = asyncio.run(run())
    assert result.status == "success"
    assert [item.title for item in result.items] == ["Recovered"]
    sleep.assert_awaited_once_with(3)
    assert len(requests) == 2


def test_retry_after_wait_is_capped_at_sixty_seconds(monkeypatch) -> None:
    sleep = AsyncMock()
    monkeypatch.setattr("src.scrapers.bluesky.asyncio.sleep", sleep)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "3600"})
        return httpx.Response(200, json=_feed(_post("ok", text="Recovered")))

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(_config(), client).fetch(SINCE)

    result = asyncio.run(run())
    assert result.status == "success"
    sleep.assert_awaited_once_with(MAX_RETRY_AFTER_SEC)
    assert sleep.await_args.args[0] == 60


@pytest.mark.parametrize(
    "api_base",
    [None, "https://public.api.bsky.app", "https://public.api.bsky.app/"],
)
def test_default_api_base_sends_search_to_api_bsky_app(api_base) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith(SEARCH_POSTS_XRPC):
            return httpx.Response(200, json=_search(_post("s", text="Search hit")))
        return httpx.Response(200, json=_feed(_post("u", text="User hit")))

    kwargs = {}
    if api_base is not None:
        kwargs["api_base"] = api_base
    config = _config(keywords=[_keyword_config()], **kwargs)

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(config, client).fetch(SINCE)

    result = asyncio.run(run())
    assert result.status == "success"
    hosts = {request.url.host for request in requests}
    author = [request for request in requests if request.url.path.endswith(AUTHOR_FEED_XRPC)]
    search = [request for request in requests if request.url.path.endswith(SEARCH_POSTS_XRPC)]
    assert [request.url.scheme + "://" + request.url.host for request in author] == [
        DEFAULT_API_BASE
    ]
    assert [request.url.scheme + "://" + request.url.host for request in search] == [
        SEARCH_API_BASE
    ]
    assert hosts == {"public.api.bsky.app", "api.bsky.app"}
    assert {item.title for item in result.items} == {"User hit", "Search hit"}


def test_custom_api_base_is_used_for_author_feed_and_search() -> None:
    custom = "https://appview.example.test"
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith(SEARCH_POSTS_XRPC):
            return httpx.Response(200, json=_search(_post("s", text="Search hit")))
        return httpx.Response(200, json=_feed(_post("u", text="User hit")))

    config = _config(api_base=custom, keywords=[_keyword_config()])

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(config, client).fetch(SINCE)

    result = asyncio.run(run())
    assert result.status == "success"
    assert result.items
    assert all(str(request.url).startswith(custom + "/") for request in requests)
    assert {request.url.host for request in requests} == {"appview.example.test"}
    paths = {request.url.path.lstrip("/") for request in requests}
    assert AUTHOR_FEED_XRPC in paths
    assert SEARCH_POSTS_XRPC in paths


def test_partial_failure_isolates_one_handle_or_query() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        actor = request.url.params.get("actor")
        query = request.url.params.get("q")
        if actor == "bad.bsky.social":
            return httpx.Response(500, json={"error": "InternalServerError"})
        if query == "failing-query":
            return httpx.Response(503, json={"error": "Unavailable"})
        if actor == "good.bsky.social":
            return httpx.Response(200, json=_feed(_post("ok", text="Healthy user")))
        return httpx.Response(200, json=_search(_post("kw", text="Healthy search")))

    config = _config(
        users=[
            _user_config(handle="good.bsky.social"),
            _user_config(handle="bad.bsky.social"),
        ],
        keywords=[
            _keyword_config(query="ok-query"),
            _keyword_config(query="failing-query"),
        ],
    )

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(config, client).fetch(SINCE)

    result = asyncio.run(run())
    assert result.status == "partial_failure"
    assert result.successful == 2
    titles = {item.title for item in result.items}
    assert titles == {"Healthy user", "Healthy search"}
    assert "bad.bsky.social" in result.failures
    assert "search:failing-query" in result.failures


def test_disabled_source_and_blank_targets_do_not_hit_the_network() -> None:
    client = AsyncMock()
    disabled = BlueskyScraper(_config(enabled=False), client)
    assert asyncio.run(disabled.fetch(SINCE)).items == []
    client.get.assert_not_awaited()

    empty = BlueskyScraper(
        _config(users=[_user_config(enabled=False)], keywords=[_keyword_config(query="  ")]),
        client,
    )
    result = asyncio.run(empty.fetch(SINCE))
    assert result.items == []
    assert result.status == "empty"
    client.get.assert_not_awaited()


def test_title_uses_first_sentence_when_the_first_line_is_long() -> None:
    scraper = BlueskyScraper(_config(), AsyncMock())
    long_line = ("A" * 50) + ". " + ("B" * 50)
    assert scraper._make_title(long_line) == ("A" * 50) + "."
    assert scraper._make_title("One sentence is enough.") == "One sentence is enough."
    assert scraper._make_title("First line\nSecond line") == "First line"


def test_malformed_posts_are_skipped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "feed": [
                    {"post": {"uri": "", "record": {"text": "no id", "createdAt": NOW}}},
                    {"post": _post("good", text="Keep me")},
                    "not-an-object",
                ]
            },
        )

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(_config(), client).fetch(SINCE)

    items = asyncio.run(run()).items
    assert [item.title for item in items] == ["Keep me"]


def test_sub_source_label_uses_handle_or_search_query() -> None:
    user_item = _run_one_item(_post("u1", handle="jay.bsky.social", text="From a user"))
    assert sub_source_label(user_item) == "@jay.bsky.social"

    search_post = _post("s1", handle="news.bsky.social", text="From search")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_search(search_post))

    async def run():
        async with _client(handler) as client:
            scraper = BlueskyScraper(_config(users=[], keywords=[_keyword_config(query="llms")]), client)
            return await scraper.fetch(SINCE)

    search_item = asyncio.run(run()).items[0]
    assert sub_source_label(search_item) == "search:llms"


def _run_one_item(post: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_feed(post))

    async def run():
        async with _client(handler) as client:
            return await BlueskyScraper(_config(), client).fetch(SINCE)

    return asyncio.run(run()).items[0]


def _horizon_config(**sources) -> Config:
    return Config.model_validate(
        {
            "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
            "sources": {
                "hackernews": {"enabled": False},
                "reddit": {"enabled": False},
                "telegram": {"enabled": False},
                **sources,
            },
        }
    )


def test_source_collector_wires_bluesky_scraper() -> None:
    collector = SourceCollector(
        _horizon_config(bluesky={"enabled": True, "users": [{"handle": "bsky.app"}]}),
        Console(file=StringIO()),
        get_icons(),
    )
    scrapers = dict(collector._scrapers(Mock(spec=httpx.AsyncClient)))
    assert list(scrapers) == ["Bluesky"]
    assert isinstance(scrapers["Bluesky"], BlueskyScraper)


def test_data_collector_integration_fetches_through_source_collector(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(API_BASE)
        return httpx.Response(200, json=_feed(_post("col", text="Collector path")))

    original = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return original(*args, **kwargs)

    monkeypatch.setattr("src.scrapers.collector.httpx.AsyncClient", factory)
    collector = SourceCollector(
        _horizon_config(
            bluesky={
                "enabled": True,
                "users": [{"handle": "@jay.bsky.social", "profile": "tech-news"}],
            }
        ),
        Console(file=StringIO()),
        get_icons(),
    )
    report = asyncio.run(collector.fetch(SINCE))
    assert report.status == "success"
    assert [outcome.source_name for outcome in report.outcomes] == ["Bluesky"]
    assert len(report.items) == 1
    assert report.items[0].title == "Collector path"
    assert report.items[0].profile == "tech-news"
    assert "Collector path" in collector.console.file.getvalue() or "Bluesky" in collector.console.file.getvalue()


def test_source_collector_fetch_source_keeps_partial_bluesky_failures() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("actor") == "missing.bsky.social":
            return httpx.Response(404, json={"error": "NotFound"})
        return httpx.Response(200, json=_feed(_post("ok", text="Still here")))

    async def run():
        async with _client(handler) as client:
            collector = SourceCollector(
                _horizon_config(),
                Console(file=StringIO()),
                get_icons(),
            )
            scraper = BlueskyScraper(
                _config(
                    users=[
                        _user_config(handle="jay.bsky.social"),
                        _user_config(handle="missing.bsky.social"),
                    ]
                ),
                client,
            )
            return await collector.fetch_source("Bluesky", scraper, SINCE)

    outcome = asyncio.run(run())
    assert outcome.status == "partial_failure"
    assert [item.title for item in outcome.items] == ["Still here"]
    assert "missing.bsky.social" in outcome.failures
