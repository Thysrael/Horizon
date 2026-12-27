"""Mastodon public API contracts, exercised through the scraper's HTTP boundary."""

import asyncio
from datetime import UTC, datetime
from io import StringIO
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError
from rich.console import Console

from src.cli.icons import get_icons
from src.models import (
    Config,
    MastodonAccountConfig,
    MastodonConfig,
    MastodonHashtagConfig,
    SourceType,
)
from src.scrapers.collector import SourceCollector, sub_source_label
from src.scrapers.mastodon import MastodonScraper

SINCE = datetime(2026, 12, 25, 12, tzinfo=UTC)
ACCOUNT = {"acct": " @alice@https://mastodon.social/ "}
HASHTAG = {"tag": " #fediverse "}


def status(key, content=None, **fields):
    body = key if content is None else content
    html = body if str(body).lstrip().startswith("<") else f"<p>{body}</p>"
    return {
        "id": key,
        "created_at": "2026-12-26T09:00:00Z",
        "in_reply_to_id": None,
        "spoiler_text": "",
        "language": "en",
        "uri": f"https://mastodon.social/users/alice/statuses/{key}",
        "url": f"https://mastodon.social/@alice/{key}",
        "replies_count": 1,
        "reblogs_count": 2,
        "favourites_count": 10,
        "content": html,
        "reblog": None,
        "account": {
            "id": "1",
            "username": "alice",
            "acct": "alice",
            "display_name": "Alice",
        },
        **fields,
    }


def lookup(username="alice", account_id="42"):
    return {"id": account_id, "username": username, "acct": username, "display_name": "Alice"}


def fetch(handler, *, enabled=True, **settings):
    config = MastodonConfig(enabled=enabled, **settings)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await MastodonScraper(config, client).fetch(SINCE)

    return asyncio.run(run())


def test_account_lookup_and_hashtag_timeline():
    requests = {}

    def handler(request):
        path = request.url.path
        requests[path] = request.url
        if path.endswith("/accounts/lookup"):
            assert request.url.params["acct"] == "alice"
            return httpx.Response(200, json=lookup())
        if path.endswith("/statuses"):
            return httpx.Response(
                200, json=[status("abc", "<p>First line</p><p>Details</p>")]
            )
        if path.endswith("/timelines/tag/fediverse"):
            return httpx.Response(200, json=[status("hit")])
        return httpx.Response(404)

    result = fetch(
        handler,
        accounts=[dict(ACCOUNT, category="social", profile="tech-news")],
        hashtags=[dict(HASHTAG, local=True, fetch_limit=12, language="en")],
    )
    assert result.status == "success"
    author, tagged = result.items
    lookup_url = requests["/api/v1/accounts/lookup"]
    assert lookup_url.host == "mastodon.social"
    statuses_url = requests["/api/v1/accounts/42/statuses"]
    assert dict(statuses_url.params) == {
        "limit": "40",
        "exclude_replies": "true",
        "exclude_reblogs": "true",
    }
    assert author.source_type == SourceType.MASTODON
    assert author.id == "mastodon:status:mastodon.social/abc"
    assert str(author.url) == "https://mastodon.social/@alice/abc"
    assert (author.title, author.content, author.author) == (
        "First line",
        "First line\n\nDetails",
        "Alice",
    )
    assert author.metadata == {
        "instance": "mastodon.social",
        "acct": "alice",
        "display_name": "Alice",
        "favourites": 10,
        "reblogs": 2,
        "replies": 1,
        "language": "en",
        "category": "social",
    }
    assert author.profile == "tech-news"
    assert sub_source_label(author) == "@alice@mastodon.social"
    tag_url = requests["/api/v1/timelines/tag/fediverse"]
    assert tag_url.host == "mastodon.social"
    assert dict(tag_url.params) == {"limit": "12", "local": "true"}
    assert tagged.metadata["hashtag"] == "fediverse"
    assert sub_source_label(tagged) == "#fediverse@mastodon.social"


def test_handle_and_instance_normalization():
    account = MastodonAccountConfig(acct=" @Alice@https://Fosstodon.org/ ")
    assert (account.acct, account.instance) == ("Alice", "fosstodon.org")
    assert account.resolve("mastodon.social") == ("Alice", "fosstodon.org")

    local = MastodonAccountConfig(acct="bob", instance="https://hachyderm.io/")
    assert local.resolve("mastodon.social") == ("bob", "hachyderm.io")

    defaulted = MastodonAccountConfig(acct="@carol")
    assert defaulted.instance is None
    assert defaulted.resolve("mastodon.social") == ("carol", "mastodon.social")

    config = MastodonConfig(default_instance="https://mastodon.social/")
    assert config.default_instance == "mastodon.social"

    tag = MastodonHashtagConfig(tag=" #OpenSource ", instance="https://mastodon.social")
    assert (tag.tag, tag.instance) == ("OpenSource", "mastodon.social")

    with pytest.raises(ValidationError, match="default_instance"):
        MastodonConfig(default_instance="")
    with pytest.raises(ValidationError, match="instance"):
        MastodonAccountConfig(acct="alice", instance="not a host")
    with pytest.raises(ValidationError, match="instance"):
        MastodonHashtagConfig(tag="news", instance="https://mastodon.social/path")
    with pytest.raises(ValidationError, match="fetch_limit"):
        MastodonAccountConfig(acct="alice", fetch_limit=0)
    with pytest.raises(ValidationError, match="fetch_limit"):
        MastodonHashtagConfig(tag="news", fetch_limit=41)


@pytest.mark.parametrize("include", [False, True])
def test_account_filters_and_limit(include):
    payload = [
        status("old", created_at="2026-12-23T00:00:00Z"),
        status("low", favourites_count=1),
        status("reply", in_reply_to_id="99"),
        status("boost", reblog={"id": "other"}),
        status("original"),
        status("another"),
        status("over-limit"),
        status("french", language="fr"),
    ]

    def handler(request):
        if request.url.path.endswith("/accounts/lookup"):
            return httpx.Response(200, json=lookup())
        assert request.url.params["limit"] == "2"
        assert request.url.params["exclude_replies"] == ("false" if include else "true")
        assert request.url.params["exclude_reblogs"] == ("false" if include else "true")
        return httpx.Response(200, json=payload)

    account = dict(
        ACCOUNT,
        exclude_replies=not include,
        exclude_reblogs=not include,
        min_favourites=5,
        fetch_limit=2,
        language="en",
    )
    result = fetch(handler, accounts=[account])
    assert [item.title for item in result.items] == (
        ["reply", "boost"] if include else ["original", "another"]
    )


def test_html_cards_polls_spoiler_and_malformed_statuses():
    payload = [
        None,
        {},
        status("invalid", url="", uri=""),
        status("bad-date", created_at="invalid"),
        status(
            "rich",
            content="<p>Hello<br>world</p><p>Second</p>",
            spoiler_text="Sensitive",
            card={
                "title": "Headline",
                "description": "Details",
                "url": "https://example.com/story",
            },
            poll={"options": [{"title": "Yes"}, {"title": "No"}]},
        ),
        status(
            "via-uri",
            content="<p>Via uri</p>",
            url="",
            uri="https://mastodon.social/@alice/via-uri",
        ),
        status(
            "embed",
            content="",
            card={"title": "Link title", "description": "", "url": "https://example.com"},
        ),
    ]

    def handler(request):
        if request.url.path.endswith("/timelines/tag/fediverse"):
            return httpx.Response(200, json=payload)
        return httpx.Response(404)

    result = fetch(handler, hashtags=[HASHTAG])
    rich, via_uri, embed = result.items
    assert rich.title == "Hello"
    assert rich.content == (
        "CW: Sensitive\n\nHello\nworld\n\nSecond\n\n"
        "Headline\nDetails\nhttps://example.com/story\n\nYes\nNo"
    )
    assert rich.metadata["card_url"] == "https://example.com/story"
    assert str(via_uri.url) == "https://mastodon.social/@alice/via-uri"
    assert embed.title == "Link title"
    assert embed.content == "Link title\nhttps://example.com"


def test_uri_fallback_and_same_url_dedupes_across_targets():
    shared = status("shared")

    async def handler(request):
        if request.url.path.endswith("/accounts/lookup"):
            return httpx.Response(200, json=lookup())
        if request.url.path.endswith("/statuses"):
            await asyncio.sleep(0)
            return httpx.Response(200, json=[shared])
        return httpx.Response(200, json=[shared, status("only-tag")])

    result = fetch(
        handler,
        accounts=[ACCOUNT],
        hashtags=[HASHTAG, {"tag": "other", "instance": "https://fosstodon.org/"}],
    )
    assert result.successful == 3
    assert [item.title for item in result.items] == ["shared", "only-tag"]
    assert [sub_source_label(item) for item in result.items] == [
        "@alice@mastodon.social",
        "#fediverse@mastodon.social",
    ]


@pytest.mark.parametrize(
    "header, delay",
    [("3", 3), ("99999", 60), ("Wed, 21 Oct 2015 07:28:00 GMT", 0)],
)
def test_rate_limit_retries_once(monkeypatch, header, delay):
    sleep = AsyncMock()
    monkeypatch.setattr("src.scrapers.mastodon.asyncio.sleep", sleep)
    responses = iter(
        [
            httpx.Response(429, headers={"Retry-After": header}),
            httpx.Response(200, json=lookup()),
            httpx.Response(200, json=[status("recovered")]),
        ]
    )
    result = fetch(lambda _: next(responses), accounts=[ACCOUNT])
    sleep.assert_awaited_once_with(delay)
    assert result.status == "success"
    assert [item.title for item in result.items] == ["recovered"]


def test_invalid_or_disabled_targets():
    with pytest.raises(ValidationError, match="fetch_limit"):
        MastodonConfig(hashtags=[dict(HASHTAG, fetch_limit=0)])
    handler = AsyncMock()
    assert fetch(handler, enabled=False, accounts=[ACCOUNT]).status == "empty"
    assert (
        fetch(
            handler,
            accounts=[{"acct": "@"}, dict(ACCOUNT, enabled=False)],
            hashtags=[{"tag": " # "}, dict(HASHTAG, enabled=False)],
        ).status
        == "empty"
    )
    handler.assert_not_called()


def test_collector_preserves_posts_and_reports_failed_targets():
    def handler(request):
        if request.url.path.endswith("/accounts/lookup"):
            if request.url.params.get("acct") == "alice":
                return httpx.Response(200, json=lookup())
            return httpx.Response(404)
        if request.url.path.endswith("/statuses"):
            return httpx.Response(200, json=[status("ok")])
        return httpx.Response(404)

    config = Config.model_validate(
        {
            "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
            "sources": {
                "hackernews": {"enabled": False},
                "mastodon": {
                    "enabled": True,
                    "accounts": [ACCOUNT, {"acct": "missing"}],
                    "hashtags": [HASHTAG],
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
    assert outcome.source_name == "Mastodon"
    assert outcome.status == "partial_failure"
    assert [item.title for item in outcome.items] == ["ok"]
    assert set(outcome.failures) == {"@missing@mastodon.social", "#fediverse@mastodon.social"}
