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


def lookup():
    return httpx.Response(200, json={"id": "42"})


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
            return lookup()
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

    same = MastodonAccountConfig(acct="bob@Hachyderm.io", instance="hachyderm.io")
    assert same.resolve("mastodon.social") == ("bob", "hachyderm.io")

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
        status("french", language="fr"),
        status("reply", in_reply_to_id="99"),
        status("boost", content="", reblog=status("other", "boost")),
        status("original"), status("another"), status("over-limit"),
    ]

    def handler(request):
        if request.url.path.endswith("/accounts/lookup"):
            return lookup()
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


def test_card_only_post_shortens_title_but_preserves_content():
    headline = "Release notes. " + "x" * 90
    payload = [status("card", "", card={"title": headline, "url": "https://example.com"})]
    result = fetch(lambda _: httpx.Response(200, json=payload), hashtags=[HASHTAG])
    item, = result.items
    assert item.title == "Release notes."
    assert headline in item.content


def test_media_descriptions_keep_posts_without_text():
    media = [{"description": "Chart: 3x faster"}, {"description": None}, {"description": "Table of results"}]
    payload = [
        status("images", "", media_attachments=media),
        status("text", "Our results", media_attachments=media),
        status("long", "", media_attachments=[{"description": "x" * 90}]),
        status("no-description", "", media_attachments=[{"description": None}]),
    ]
    result = fetch(lambda _: httpx.Response(200, json=payload), hashtags=[HASHTAG])
    assert [(item.title, item.content) for item in result.items] == [
        ("Chart: 3x faster", "Chart: 3x faster\nTable of results"),
        ("Our results", "Our results\n\nMedia description:\nChart: 3x faster\nTable of results"),
        ("x" * 80, "x" * 90),
    ]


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

    result = fetch(lambda _: httpx.Response(200, json=payload), hashtags=[HASHTAG])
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


def test_same_status_keeps_distinct_profiles_and_prefers_config_order():
    shared = status("shared")

    async def handler(request):
        if request.url.path.endswith("/accounts/lookup"):
            return lookup()
        if request.url.path.endswith("/statuses"):
            await asyncio.sleep(0)
            return httpx.Response(200, json=[shared])
        return httpx.Response(200, json=[shared])

    result = fetch(
        handler,
        accounts=[ACCOUNT],
        hashtags=[
            dict(HASHTAG, profile="auto"),
            {"tag": "finance", "profile": ["markets", "tech"]},
            {"tag": "other", "profile": ["markets", "tech"]},
        ],
    )
    assert result.successful == 4
    assert [item.profile for item in result.items] == [None, ["markets", "tech"]]
    assert [sub_source_label(item) for item in result.items] == [
        "@alice@mastodon.social",
        "#finance@mastodon.social",
    ]


@pytest.mark.parametrize("exclude_replies", [True, False])
def test_account_filters_replies_inside_boosts(exclude_replies):
    payload = [
        status("boost-1", "", reblog=status("reply", in_reply_to_id="99")),
        status("boost-2", "", reblog=status("original")),
    ]

    def handler(request):
        if request.url.path.endswith("/accounts/lookup"):
            return lookup()
        return httpx.Response(200, json=payload)

    account = dict(ACCOUNT, exclude_reblogs=False, exclude_replies=exclude_replies)
    result = fetch(handler, accounts=[account])
    assert [item.title for item in result.items] == (
        ["original"] if exclude_replies else ["reply", "original"]
    )


def test_quoted_status_is_kept_with_its_author():
    quoted = status(
        "10", "There is a poll plugin.", url="https://graz.social/@linos/10",
        spoiler_text="WordPress", account={"acct": "linos@graz.social"},
    )
    # Mastodon adds this first line for apps that cannot show quotes.
    link = '<p class="quote-inline">RE: <a href="https://graz.social/@linos/10">https://graz.social/@linos/10</a></p>'
    shown = {"state": "accepted", "quoted_status": quoted}
    posts = [
        status("1", link + "<p>Congratulations!</p>", quote=shown),
        status("2", link, quote=shown),
        status("3", link + "<p>Gone.</p>", quote={"state": "revoked", "quoted_status": quoted}),
        status("4", link.replace("/10", "/101"), quote=shown),
    ]

    result = fetch(lambda _: httpx.Response(200, json=posts), hashtags=[HASHTAG])
    comment, only_quote, revoked, other_link = result.items

    quote = "Quoted post by @linos@graz.social:\nCW: WordPress\n\nThere is a poll plugin."
    assert (comment.title, comment.content) == ("Congratulations!", f"Congratulations!\n\n{quote}")
    assert (only_quote.title, only_quote.content) == ("CW: WordPress", quote)
    assert revoked.content == "RE: https://graz.social/@linos/10\n\nGone."
    assert other_link.content.startswith("RE: https://graz.social/@linos/101\n")


def test_boost_uses_reblogged_status_when_own_content_is_empty():
    original = status(
        "orig-99", "Boosted post body", created_at="2026-01-01T00:00:00Z",
        favourites_count=50, reblogs_count=12, replies_count=4,
        url="https://fosstodon.org/@bob/orig-99",
        account={"acct": "bob@fosstodon.org", "display_name": "Bob"},
        card={"title": "Release notes", "description": "What's new", "url": "https://example.com/notes"},
    )
    boost = status("boost-1", content="", language="", favourites_count=0, reblog=original)

    def handler(request):
        if request.url.path.endswith("/accounts/lookup"):
            return lookup()
        return httpx.Response(200, json=[boost])

    result = fetch(
        handler,
        accounts=[dict(ACCOUNT, exclude_reblogs=False, min_favourites=5, language="en")],
    )
    item, = result.items
    assert item.title == "Boosted post body"
    assert item.content == "Boosted post body\n\nRelease notes\nWhat's new\nhttps://example.com/notes"
    assert item.id == "mastodon:status:mastodon.social/orig-99"
    assert str(item.url) == "https://fosstodon.org/@bob/orig-99"
    assert item.author == "Bob"
    assert item.published_at == datetime(2026, 12, 26, 9, tzinfo=UTC)
    assert item.metadata["original_published_at"] == "2026-01-01T00:00:00+00:00"
    assert item.metadata["reposted_at"] == item.published_at.isoformat()
    assert item.metadata["acct"] == "bob@fosstodon.org"
    assert sub_source_label(item) == "@bob@fosstodon.org"
    assert item.metadata["favourites"] == 50
    assert item.metadata["reblogs"] == 12
    assert item.metadata["replies"] == 4
    assert item.metadata["language"] == "en"
    assert item.metadata["card_url"] == "https://example.com/notes"


@pytest.mark.parametrize("header, delay", [("3", 3), ("Wed, 21 Oct 2015 07:28:00 GMT", 0), ("300", None)])
def test_rate_limit_respects_budget(scraper_sleep, header, delay):
    responses = iter([
        httpx.Response(429, headers={"Retry-After": header}),
        lookup(),
        httpx.Response(200, json=[status("recovered")]),
    ])
    result = fetch(lambda _: next(responses), accounts=[ACCOUNT])
    if delay is None:
        scraper_sleep.assert_not_awaited()
        assert result.status == "failure"
        assert "429" in result.failures["@alice@mastodon.social"]
    else:
        scraper_sleep.assert_awaited_once_with(delay)
        assert [item.title for item in result.items] == ["recovered"]


def test_invalid_or_disabled_targets():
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
                return lookup()
            return httpx.Response(404)
        if request.url.path.endswith("/statuses"):
            return httpx.Response(200, json=[status("ok")])
        return httpx.Response(404)

    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {
            "hackernews": {"enabled": False},
            "mastodon": {"enabled": True, "accounts": [ACCOUNT, {"acct": "missing"}], "hashtags": [HASHTAG]},
        },
    })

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


def test_remote_account_is_looked_up_by_full_address_on_the_selected_instance():
    lookups = []

    def handler(request):
        if request.url.path.endswith("/lookup"):
            lookups.append((request.url.host, request.url.params["acct"]))
            return httpx.Response(404)
        raise AssertionError(request.url)

    servers = ["fosstodon.org", "mastodon.social"]
    result = fetch(handler, accounts=[{"acct": "@bob@Remote.example", "instance": server} for server in servers])
    assert lookups == [(server, "bob@remote.example") for server in servers]
    assert list(result.failures) == [f"@bob@remote.example via {server}" for server in servers]
