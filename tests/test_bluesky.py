"""Bluesky AppView contracts, exercised through the scraper's HTTP boundary."""

import asyncio
from datetime import UTC, datetime
from io import StringIO
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError
from rich.console import Console

from src.cli.icons import get_icons
from src.models import BlueskyConfig, Config, SourceType
from src.scrapers.bluesky import BlueskyScraper
from src.scrapers.collector import SourceCollector, sub_source_label

SINCE = datetime(2026, 12, 25, 12, tzinfo=UTC)
USER = {"handle": " @jay.bsky.social "}
SEARCH = {"query": " open source "}


def post(key, text=None, **fields):
    return {
        "uri": f"at://did:plc:jay/app.bsky.feed.post/{key}",
        "author": {"handle": "jay.bsky.social", "displayName": "Jay"},
        "record": {"text": key if text is None else text, "createdAt": "2026-12-26T09:00:00Z"},
        "likeCount": 10,
        "repostCount": 2,
        "replyCount": 1,
        **fields,
    }


def feed(*posts):
    return {"feed": [{"post": p} for p in posts]}


def fetch(handler, *, enabled=True, **settings):
    config = BlueskyConfig(enabled=enabled, **settings)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await BlueskyScraper(config, client).fetch(SINCE)

    return asyncio.run(run())


def test_author_feed_and_keyword_search():
    requests = {}

    def handler(request):
        method = request.url.path.rsplit(".", 1)[-1]
        requests[method] = request.url
        if method == "getAuthorFeed":
            return httpx.Response(200, json=feed(post("abc", "First line\nDetails")))
        return httpx.Response(200, json={"posts": [post("hit")]})

    result = fetch(
        handler,
        users=[USER],
        profile="tech-news",
        keywords=[dict(SEARCH, sort="top", lang="en", fetch_limit=12)],
    )
    assert result.status == "success"
    author, search = result.items
    url = requests["getAuthorFeed"]
    assert url.host == "public.api.bsky.app"
    assert dict(url.params) == {"actor": "jay.bsky.social", "limit": "30", "filter": "posts_no_replies"}
    assert author.source_type == SourceType.BLUESKY
    assert author.id == "bluesky:post:did:plc:jay/app.bsky.feed.post/abc"
    assert str(author.url) == "https://bsky.app/profile/jay.bsky.social/post/abc"
    assert (author.title, author.content, author.author) == ("First line", "First line\nDetails", "Jay")
    assert author.metadata == {
        "handle": "jay.bsky.social",
        "display_name": "Jay",
        "likes": 10,
        "reposts": 2,
        "replies": 1,
    }
    assert sub_source_label(author) == "@jay.bsky.social"
    assert requests["searchPosts"].host == "api.bsky.app"
    assert dict(requests["searchPosts"].params) == {
        "q": "open source",
        "limit": "12",
        "sort": "top",
        "lang": "en",
        "since": "2026-12-25T12:00:00.000Z",
    }
    assert sub_source_label(search) == "search:open source"
    assert search.profile == "tech-news"


@pytest.mark.parametrize("include", [False, True])
def test_author_filters_and_limit(include):
    payload = feed(
        post("old", record={"text": "old", "createdAt": "2026-12-23T00:00:00Z"}),
        post("low", likeCount=1),
        post("reply", record={"text": "reply", "reply": {}, "createdAt": "2026-12-26T09:00:00Z"}),
        post("repost"),
        post("original"),
        post("another"),
        post("over-limit"),
    )
    payload["feed"][3]["reason"] = {"$type": "app.bsky.feed.defs#reasonRepost"}

    def handler(request):
        assert request.url.params["limit"] == "2"
        assert request.url.params["filter"] == ("posts_with_replies" if include else "posts_no_replies")
        return httpx.Response(200, json=payload)

    user = dict(USER, exclude_replies=not include, exclude_reposts=not include, min_likes=5, fetch_limit=2)
    result = fetch(handler, users=[user])
    assert [p.title for p in result.items] == (["reply", "repost"] if include else ["original", "another"])
    if include:
        repost = result.items[1]
        assert repost.metadata["original_published_at"] == repost.published_at.isoformat()
        assert "reposted_at" not in repost.metadata


def paged_feed(requests, pages):
    """Serve pages of posts by cursor, honouring the requested limit."""

    def handler(request):
        params = dict(request.url.params)
        requests.append((params.get("cursor"), params["limit"]))
        page = pages[int(params.get("cursor", 0))]
        if isinstance(page, int):
            return httpx.Response(page)
        payload = feed(*page[: int(params["limit"])])
        number = int(params.get("cursor", 0)) + 1
        if number < len(pages):
            payload["cursor"] = str(number)
        return httpx.Response(200, json=payload)

    return handler


def page_of(name, size=100, day=26):
    return [post(f"{name}{i}", indexedAt=f"2026-12-{day}T09:00:00Z") for i in range(size)]


def test_fetch_limit_above_one_page_follows_the_cursor():
    requests = []
    handler = paged_feed(requests, [page_of("a"), page_of("b"), page_of("c"), page_of("d")])
    result = fetch(handler, users=[dict(USER, fetch_limit=230)])
    assert requests == [(None, "100"), ("1", "100"), ("2", "30")]
    assert [len(result.items), result.items[-1].title] == [230, "c29"]


def test_paging_stops_at_the_collection_window():
    requests = []
    old = [post("old", indexedAt="2026-12-20T09:00:00Z", record={"text": "old", "createdAt": "2026-12-20T09:00:00Z"})]
    handler = paged_feed(requests, [page_of("a", 99) + old, page_of("b")])
    result = fetch(handler, users=[dict(USER, fetch_limit=500)])
    assert (len(requests), len(result.items)) == (1, 99)


def test_failure_on_a_later_page_keeps_the_earlier_ones():
    requests = []
    result = fetch(paged_feed(requests, [page_of("a"), 500]), users=[dict(USER, fetch_limit=200)])
    assert (len(requests), len(result.items), result.status) == (2, 100, "success")


def test_repost_time_decides_the_collection_window():
    old = {"text": "old post", "createdAt": "2026-12-01T00:00:00Z"}
    payload = feed(post("recent-repost", record=old), post("old-repost", record=old))
    for entry, reposted_at in zip(payload["feed"], ["2026-12-26T09:00:00Z", "2026-12-24T09:00:00Z"], strict=True):
        entry["reason"] = {"$type": "app.bsky.feed.defs#reasonRepost", "indexedAt": reposted_at}

    result = fetch(lambda _: httpx.Response(200, json=payload), users=[dict(USER, exclude_reposts=False)])

    item, = result.items
    assert item.id.endswith("/recent-repost")
    assert item.published_at == datetime(2026, 12, 26, 9, tzinfo=UTC)
    assert item.metadata["original_published_at"] == "2026-12-01T00:00:00+00:00"
    assert item.metadata["reposted_at"] == item.published_at.isoformat()


def test_long_post_title_keeps_an_idn_domain_after_a_handle():
    text = "Following @alice.例え.jp " + "x" * 90
    result = fetch(
        lambda _: httpx.Response(200, json=feed(post("idn", text))),
        users=[USER],
    )
    assert result.items[0].title == text[:80]


def test_embeds_and_malformed_posts():
    card = {"external": {"title": "Headline", "description": "Details", "uri": "https://example.com"}}
    quote = {"record": {"record": {"value": {"text": "Quoted post"}}}}
    payload = {
        "posts": [
            None,
            {},
            post("invalid", uri=""),
            post("bad-date", record={"createdAt": "invalid", "text": "bad"}),
            post("card", "", embed=card),
            post("quote", "", embed=quote),
            post("both", "Read this. " + "x" * 90, embed={**quote, "media": card}),
        ]
    }
    result = fetch(lambda _: httpx.Response(200, json=payload), keywords=[SEARCH])
    external, quoted, both = result.items
    assert external.title == "Headline"
    assert external.content == "Headline\nDetails\nhttps://example.com"
    assert quoted.title == "Quoted post"
    assert both.title == "Read this."
    assert both.metadata["external_url"] == "https://example.com"
    assert "Headline" in both.content and "Quoted post" in both.content


def test_facet_links_append_after_original_text():
    # Labels and shortened stubs stay as written; the complete URI is
    # appended only when it is not already in the text or the link card.
    uri = "https://example.com/very/long/path/to/the/full-article?ref=bluesky"
    card_uri = "https://example.com/card"

    def facet(url):
        return {"features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}]}

    label = post("label", "Read Now", embed={"external": {"uri": card_uri, "title": "Card"}})
    label["record"]["facets"] = [
        facet(uri), facet(uri), facet(card_uri), facet("javascript:alert(1)"), facet("https://example.com:bad"), facet("https://:443/item"),
    ]
    existing = post("already", f"See {uri}")
    existing["record"]["facets"] = [facet(uri)]
    payload = {"posts": [label, existing]}

    result = fetch(lambda _: httpx.Response(200, json=payload), keywords=[SEARCH])

    labelled, already = result.items
    assert labelled.title == "Read Now"
    assert labelled.content == f"Read Now\n{uri}\n\nCard\n{card_uri}"
    assert already.content == f"See {uri}"


def test_same_uri_keeps_distinct_profiles_and_prefers_config_order():
    async def handler(request):
        assert str(request.url).startswith("https://custom.example/api/xrpc/")
        if "actor" in request.url.params:
            await asyncio.sleep(0)  # Search completes first.
            return httpx.Response(200, json=feed(post("shared")))
        return httpx.Response(200, json={"posts": [post("shared")]})

    result = fetch(
        handler,
        api_base="https://custom.example/api/",
        users=[USER],
        keywords=[
            dict(SEARCH, profile="auto"),
            {"query": "finance", "profile": ["markets", "tech"]},
            {"query": "other", "profile": ["markets", "tech"]},
        ],
    )
    assert result.successful == 4
    assert [item.profile for item in result.items] == [None, ["markets", "tech"]]
    assert [sub_source_label(item) for item in result.items] == ["@jay.bsky.social", "search:finance"]


@pytest.mark.parametrize("header, waits", [("3", [3]), ("60", [60]), ("99999", [])])
def test_rate_limit_retries_once_within_budget(monkeypatch, header, waits):
    sleep = AsyncMock()
    monkeypatch.setattr("src.scrapers.bluesky.asyncio.sleep", sleep)
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": header}),
            httpx.Response(200, json=feed(post("recovered"))),
        ]
    )
    result = fetch(lambda _: next(responses), users=[USER])
    assert [call.args[0] for call in sleep.await_args_list] == waits
    assert result.status == ("success" if waits else "failure")


def test_invalid_or_disabled_targets():
    with pytest.raises(ValidationError, match="sort"):
        BlueskyConfig(keywords=[dict(SEARCH, sort="invalid")])
    handler = AsyncMock()
    assert fetch(handler, enabled=False, users=[USER]).status == "empty"
    assert (
        fetch(
            handler,
            users=[{"handle": "@"}, dict(USER, enabled=False)],
            keywords=[{"query": " "}, dict(SEARCH, enabled=False)],
        ).status
        == "empty"
    )
    handler.assert_not_called()


def test_collector_preserves_posts_and_reports_failed_targets():
    def handler(request):
        if request.url.params.get("actor") == "jay.bsky.social":
            return httpx.Response(200, json=feed(post("ok")))
        return httpx.Response(404)

    config = Config.model_validate(
        {
            "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
            "sources": {
                "hackernews": {"enabled": False},
                "bluesky": {
                    "enabled": True,
                    "users": [USER, {"handle": "missing.test"}],
                    "keywords": [SEARCH],
                },
            },
        }
    )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            collector = SourceCollector(config, Console(file=StringIO()), get_icons())
            ((name, scraper),) = collector._scrapers(client)
            return await collector.fetch_source(name, scraper, SINCE)

    outcome = asyncio.run(run())
    assert outcome.source_name == "Bluesky"
    assert outcome.status == "partial_failure"
    assert [item.title for item in outcome.items] == ["ok"]
    assert set(outcome.failures) == {"missing.test", "search:open source"}
