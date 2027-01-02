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


def test_category_is_kept_per_user_and_query():
    def handler(request):
        if "actor" in request.url.params:
            return httpx.Response(200, json=feed(post("abc")))
        return httpx.Response(200, json={"posts": [post("hit")]})

    result = fetch(
        handler,
        users=[dict(USER, category="social")],
        keywords=[dict(SEARCH, category="oss")],
    )
    assert [item.metadata.get("category") for item in result.items] == ["social", "oss"]


@pytest.mark.parametrize("handle", ["handle.invalid", ""])
def test_post_link_uses_did_when_author_has_no_resolvable_handle(handle):
    author = {"did": "did:plc:jay", "handle": handle, "displayName": "Jay"}
    payload = {"posts": [post("abc", author=author)]}
    result = fetch(lambda _: httpx.Response(200, json=payload), keywords=[SEARCH])

    item, = result.items
    assert str(item.url) == "https://bsky.app/profile/did:plc:jay/post/abc"
    assert item.metadata["handle"] == "did:plc:jay"
    assert item.author == "Jay"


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


def test_short_pages_count_returned_posts_before_filtering():
    requests = []

    def handler(request):
        params = request.url.params
        page = len(requests)
        limit = int(params["limit"])
        requests.append((params.get("cursor"), limit))
        posts = [post(f"{page}-{i}") for i in range(60 if page == 0 else limit)]
        if page == 0:
            posts[0]["likeCount"] = 0
        return httpx.Response(200, json={**feed(*posts), "cursor": str(page + 1)})

    result = fetch(handler, users=[dict(USER, fetch_limit=190, min_likes=1)])
    assert requests == [(None, 100), ("1", 100), ("2", 30)]
    assert len(result.items) == 189


@pytest.mark.parametrize("limit,old,expected_calls", [(30, False, 1), (200, True, 1), (200, False, 2)])
def test_paging_stops_at_limit_window_or_http_error(limit, old, expected_calls):
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) > 1:
            return httpx.Response(500)
        posts = [post("recent")]
        if old:
            date = "2026-12-20T09:00:00Z"
            posts.append(post("old", indexedAt=date, record={"text": "old", "createdAt": date}))
        return httpx.Response(200, json={**feed(*posts), "cursor": "next"})

    result = fetch(handler, users=[dict(USER, fetch_limit=limit)])
    assert len(calls) == expected_calls
    assert result.status == "success"
    assert [item.title for item in result.items] == ["recent"]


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


@pytest.mark.parametrize("with_media", [False, True])
def test_quoted_post_names_its_author(with_media):
    view = {"author": {"handle": "bob.example.com"}, "value": {"text": "We will ship it."}}
    embed = {"record": {"record": view}, "media": {}} if with_media else {"record": view}
    payload = {"posts": [post("reply", "I doubt it.", embed=embed)]}

    item, = fetch(lambda _: httpx.Response(200, json=payload), keywords=[SEARCH]).items

    assert item.title == "I doubt it."
    assert item.content == "I doubt it.\n\nQuoted post by @bob.example.com:\nWe will ship it."


def test_image_descriptions_keep_posts_without_text():
    images = {"images": [{"alt": "Chart: 3x faster"}, {"alt": ""}, {"alt": "Table of results"}]}
    payload = {
        "posts": [
            post("images", "", embed=images),
            post("video", "", embed={"alt": "Demo of the robot. " + "x" * 90}),
            post("text", "Our results", embed={"record": {}, "media": images}),
            post("quote", "", embed={"record": {"record": {"value": {"text": "Quoted post"}}}, "media": images}),
            post("no-description", "", embed={"images": [{"alt": ""}]}),
        ]
    }
    result = fetch(lambda _: httpx.Response(200, json=payload), keywords=[SEARCH])
    assert [(item.title, item.content) for item in result.items] == [
        ("Chart: 3x faster", "Chart: 3x faster\nTable of results"),
        ("Demo of the robot.", "Demo of the robot. " + "x" * 90),
        ("Our results", "Our results\n\nMedia description:\nChart: 3x faster\nTable of results"),
        ("Quoted post", "Quoted post:\nQuoted post\n\nMedia description:\nChart: 3x faster\nTable of results"),
    ]


def test_gallery_descriptions_keep_image_only_posts_and_follow_quoted_text():
    gallery = {
        "$type": "app.bsky.embed.gallery#view",
        "items": [{"alt": "Training costs"}, {"alt": ""}, {"alt": "Inference costs"}],
    }
    quote = {
        "$type": "app.bsky.embed.recordWithMedia#view",
        "record": {"record": {"value": {"text": "Model benchmarks"}}},
        "media": gallery,
    }
    payload = feed(
        post("gallery", "", embed=gallery),
        post("quote", "", embed=quote),
        post("blank", "", embed={**gallery, "items": [{"alt": " "}]}),
    )

    result = fetch(lambda _: httpx.Response(200, json=payload), users=[USER])

    assert [(item.title, item.content) for item in result.items] == [
        ("Training costs", "Training costs\nInference costs"),
        ("Model benchmarks", "Quoted post:\nModel benchmarks\n\nMedia description:\nTraining costs\nInference costs"),
    ]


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


@pytest.mark.parametrize("suffix, append", [
    ("3", True),
    ("?view=all", True),
    (".", False),
    ("）后文", False),
    ("」です", False),
    ("；另外", False),
    ("的说明", False),
    ("을 참고", False),
    ("**", False),
])
def test_facet_link_must_match_a_complete_url(suffix, append):
    uri = "https://example.com/issues/12"
    text = f"Compare #12 with {uri}{suffix}"
    item = post("compare", text)
    item["record"]["facets"] = [{
        "index": {"byteStart": 8, "byteEnd": 11},
        "features": [{"$type": "app.bsky.richtext.facet#link", "uri": uri}],
    }]

    result = fetch(lambda _: httpx.Response(200, json={"posts": [item]}), keywords=[SEARCH])

    assert result.items[0].content == (f"{text}\n{uri}" if append else text)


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
def test_rate_limit_retries_once_within_budget(scraper_sleep, header, waits):
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": header}),
            httpx.Response(200, json=feed(post("recovered"))),
        ]
    )
    result = fetch(lambda _: next(responses), users=[USER])
    assert [call.args[0] for call in scraper_sleep.await_args_list] == waits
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
