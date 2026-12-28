from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from io import StringIO
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from rich.console import Console

from src.cli.icons import get_icons
from src.models import (
    SOURCE_REGISTRY, Config, ContentItem, SourceType,
    BlueskyConfig, BlueskyUserConfig, GitHubSourceConfig, HackerNewsConfig,
    MastodonAccountConfig, MastodonConfig, YouTubeChannelConfig, YouTubeConfig,
    RSSSourceConfig, RedditConfig,
    RedditSubredditConfig, TelegramConfig, TelegramChannelConfig, GDELTConfig,
    GoogleNewsConfig,
)
from src.orchestrator import HorizonOrchestrator
from src.scrapers.base import FetchResult
from src.scrapers.collector import FetchReport, SourceCollector, SourceFetchOutcome
from src.scrapers.bluesky import BlueskyScraper
from src.scrapers.github import GitHubScraper
from src.scrapers.mastodon import MastodonScraper
from src.scrapers.youtube import YouTubeScraper
from src.scrapers.hackernews import HackerNewsScraper
from src.scrapers.rss import RSSScraper
from src.scrapers.reddit import RedditScraper
from src.scrapers.telegram import TelegramScraper
from src.scrapers.gdelt import GDELTScraper
from src.scrapers.google_news import GoogleNewsScraper
from src.scrapers.openbb import OpenBBScraper
from src.scrapers.twitter import TwitterScraper
from src.scrapers.twitter_playwright import TwitterPlaywrightScraper
from src.services.publisher import DigestPublisher
from src.storage.manager import StorageManager


SINCE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_item(item_id: str) -> ContentItem:
    return ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=item_id,
        url=f"https://example.com/{item_id}",
        content="content",
        author="tester",
        published_at=SINCE,
    )


def make_config(**sources) -> Config:
    return Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {
            "hackernews": {"enabled": False},
            "reddit": {"enabled": False},
            "telegram": {"enabled": False},
            **sources,
        },
    })


def make_collector(**sources) -> SourceCollector:
    return SourceCollector(make_config(**sources), Console(file=StringIO()), get_icons())


@pytest.fixture
def orchestrator(tmp_path) -> HorizonOrchestrator:
    pipeline = HorizonOrchestrator(
        make_config(), StorageManager(str(tmp_path)), console=Console(file=StringIO())
    )
    pipeline.publisher = Mock(spec=DigestPublisher)
    pipeline.publisher.publish.return_value = []
    return pipeline


@pytest.mark.parametrize("mode,twitter", [("apify", TwitterScraper), ("playwright", TwitterPlaywrightScraper)])
def test_collector_wires_registered_sources(monkeypatch, mode, twitter) -> None:
    monkeypatch.setattr(OpenBBScraper, "_try_import_obb", staticmethod(lambda: None))
    collector = make_collector(
        github=[{"type": "user_events", "username": "test"}],
        hackernews={"enabled": True},
        rss=[{"name": "feed", "url": "https://example.com/feed"}],
        reddit={"subreddits": [{"subreddit": "python"}]},
        telegram={"channels": [{"channel": "updates"}]},
        twitter={"mode": mode, "users": ["example"]},
        bluesky={"enabled": True, "users": [{"handle": "bsky.app"}]},
        mastodon={"enabled": True, "accounts": [{"acct": "alice"}]},
        youtube={"enabled": True, "channels": [{"channel": "UC_x5XG1OV2P6uZZ5FSM9Ttw"}]},
        openbb={"watchlists": [{"name": "tech", "symbols": ["NVDA"]}]},
        gdelt={"enabled": True},
        google_news={"enabled": True},
    )

    scrapers = dict(collector._scrapers(Mock(spec=httpx.AsyncClient)))

    assert len(scrapers) == len(SOURCE_REGISTRY)
    assert [type(scraper) for scraper in scrapers.values()] == [
        GitHubScraper, HackerNewsScraper, RSSScraper, RedditScraper, TelegramScraper,
        twitter, BlueskyScraper, MastodonScraper, YouTubeScraper, OpenBBScraper, GDELTScraper,
        GoogleNewsScraper,
    ]
    assert scrapers["RSS Feeds"]._extractors.get("trafilatura") is not None


def test_unconfigured_sources_do_not_mask_failure_of_only_active_source(monkeypatch) -> None:
    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {
            "github": [{"type": "user_events", "username": "alice", "enabled": False}],
            "rss": [{"name": "off", "url": "https://example.com/feed", "enabled": False}],
        },
    })
    # Defaults enable Hacker News, plus Reddit and Telegram without any targets.
    collector = SourceCollector(config, Console(file=StringIO()), get_icons())
    monkeypatch.setattr(HackerNewsScraper, "fetch", AsyncMock(side_effect=ValueError("unavailable")))

    report = asyncio.run(collector.fetch(SINCE))

    assert report.status == "failure"
    assert [outcome.source_name for outcome in report.outcomes] == ["Hacker News"]


def test_no_active_targets_is_not_an_empty_success() -> None:
    collector = make_collector(
        reddit={"subreddits": [{"subreddit": "python", "enabled": False}]},
        telegram={"channels": [{"channel": "news", "enabled": False}]},
        twitter={"users": ["  "], "keywords": []},
        mastodon={"enabled": True, "accounts": [{"acct": "alice", "enabled": False}]},
        youtube={"enabled": True, "channels": [{"channel": "UC_x5XG1OV2P6uZZ5FSM9Ttw", "enabled": False}]},
        openbb={"watchlists": [{"name": "empty", "symbols": []}]},
        gdelt={"enabled": True, "query": " "},
        google_news={"enabled": True, "query": ""},
    )

    assert not list(collector._scrapers(Mock(spec=httpx.AsyncClient)))


def test_concurrent_fetch_shares_client_and_preserves_registry_order(monkeypatch) -> None:
    collector = make_collector(
        github=[{"type": "user_events", "username": "test"}], hackernews={"enabled": True}
    )
    hn_done = asyncio.Event()
    clients = []

    async def github(self, since):
        clients.append(self.client)
        await hn_done.wait()
        return FetchResult(items=[make_item("github")])

    async def hackernews(self, since):
        clients.append(self.client)
        hn_done.set()
        return FetchResult(items=[make_item("hn")])

    monkeypatch.setattr(GitHubScraper, "fetch", github)
    monkeypatch.setattr(HackerNewsScraper, "fetch", hackernews)
    report = asyncio.run(asyncio.wait_for(collector.fetch(SINCE), timeout=2))

    assert [item.id for item in report.items] == ["github", "hn"]
    assert [outcome.source_name for outcome in report.outcomes] == ["GitHub", "Hacker News"]
    assert clients[0] is clients[1]
    assert clients[0].is_closed


def test_fetch_all_sources_still_returns_items(orchestrator, monkeypatch) -> None:
    items = [make_item("story")]
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "success", items)])
    fetch = AsyncMock(return_value=report)
    monkeypatch.setattr(orchestrator.collector, "fetch", fetch)

    assert asyncio.run(orchestrator.fetch_all_sources(SINCE)) == items
    fetch.assert_awaited_once_with(SINCE)


def test_all_success_empty_has_normal_success_report(monkeypatch) -> None:
    collector = make_collector(github=[{"type": "user_events", "username": "test"}])
    monkeypatch.setattr(GitHubScraper, "fetch", AsyncMock(return_value=FetchResult(successful=1)))

    report = asyncio.run(collector.fetch(SINCE))

    assert report.items == []
    assert report.status == "success"
    assert not report.all_failed
    assert report.to_dict()["empty"] == 1


def test_enabled_ossinsight_is_skipped_with_warning() -> None:
    collector = make_collector(ossinsight={"enabled": True})

    report = asyncio.run(collector.fetch(SINCE))

    assert report.status == "not_attempted"
    assert report.items == []
    assert "OSS Insight API was shut down" in collector.console.file.getvalue()


def test_partial_failure_keeps_items_and_source_names(monkeypatch) -> None:
    collector = make_collector(
        github=[{"type": "user_events", "username": "test"}], hackernews={"enabled": True}
    )
    kept = make_item("kept")
    monkeypatch.setattr(GitHubScraper, "fetch", AsyncMock(return_value=FetchResult(items=[kept])))
    monkeypatch.setattr(HackerNewsScraper, "fetch", AsyncMock(side_effect=ValueError("unavailable")))

    report = asyncio.run(collector.fetch(SINCE))

    assert report.items == [kept]
    assert [outcome.source_name for outcome in report.outcomes] == ["GitHub", "Hacker News"]
    assert report.status == "partial_failure"
    assert report.failed_count == 1
    source_reports = report.to_dict()["sources"]
    assert isinstance(source_reports, list)
    assert source_reports[1]["error"] == "ValueError: unavailable"


def test_brackets_in_source_names_and_errors_are_printed_as_text(orchestrator, monkeypatch) -> None:
    collector = make_collector(
        github=[{"type": "user_events", "username": "test"}], hackernews={"enabled": True}
    )
    items = [make_item("a"), make_item("b")]
    items[0].metadata["feed_name"] = "[/a] Blog"
    items[1].metadata["feed_name"] = "[ml] Blog"
    fetched = FetchResult(items=items, failures={"[/feed]": "bad [/xml]"})
    monkeypatch.setattr(GitHubScraper, "fetch", AsyncMock(return_value=fetched))
    monkeypatch.setattr(HackerNewsScraper, "fetch", AsyncMock(side_effect=ValueError("no [/story]")))

    report = asyncio.run(collector.fetch(SINCE))
    orchestrator._print_selection(items)

    assert report.items == items
    output = collector.console.file.getvalue()
    for text in ("GitHub/[/feed]: bad [/xml]", "ValueError: no [/story]", "[/a] Blog: 1", "[ml] Blog: 1"):
        assert text in output
    selection = orchestrator.console.file.getvalue()
    assert "/[/a] Blog: 1" in selection
    assert "/[ml] Blog: 1" in selection


def test_native_run_raises_when_every_attempted_source_failed(orchestrator, monkeypatch) -> None:
    report = FetchReport(
        [
            SourceFetchOutcome("GitHub", "failure", error="RuntimeError: down"),
            SourceFetchOutcome("RSS Feeds", "failure", error="TimeoutError: slow"),
        ]
    )

    monkeypatch.setattr(orchestrator.collector, "fetch", AsyncMock(return_value=report))

    with pytest.raises(RuntimeError, match="All 2 attempted sources failed.*GitHub.*RSS Feeds") as exc:
        asyncio.run(orchestrator.run())

    output = orchestrator.console.file.getvalue()
    assert "Horizon failed" in output
    assert "Horizon completed" not in output
    orchestrator.publisher.notify_failure.assert_awaited_once_with(exc.value)
    orchestrator.publisher.publish.assert_not_awaited()


def test_native_run_treats_all_success_empty_as_no_content(orchestrator, monkeypatch) -> None:
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "empty")])
    monkeypatch.setattr(orchestrator.collector, "fetch", AsyncMock(return_value=report))

    asyncio.run(orchestrator.run())

    output = orchestrator.console.file.getvalue()
    assert "Horizon completed successfully" in output
    assert "No new content found" in output
    assert "Analysis" not in output
    orchestrator.publisher.notify_failure.assert_not_awaited()
    orchestrator.publisher.publish.assert_not_awaited()


def test_empty_run_with_source_errors_still_reports_warnings(orchestrator, monkeypatch) -> None:
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "partial_failure", failures={"bad": "timeout"})])
    monkeypatch.setattr(orchestrator.collector, "fetch", AsyncMock(return_value=report))

    asyncio.run(orchestrator.run())

    output = orchestrator.console.file.getvalue()
    assert "Horizon completed with warnings" in output
    assert "errors: RSS Feeds" in output
    assert "No new content found" not in output
    orchestrator.publisher.publish.assert_not_awaited()


def test_native_run_reports_source_count_before_deduplication(orchestrator, monkeypatch) -> None:
    story = make_item("story")
    duplicate = story.model_copy(update={"id": "duplicate", "source_type": SourceType.HACKERNEWS})
    report = FetchReport([
        SourceFetchOutcome("RSS Feeds", "success", [story]),
        SourceFetchOutcome("Hacker News", "success", [duplicate]),
    ])
    monkeypatch.setattr(orchestrator.collector, "fetch", AsyncMock(return_value=report))
    analyze = AsyncMock(return_value=[])
    monkeypatch.setattr(orchestrator, "analyze_items", analyze)

    asyncio.run(orchestrator.run())

    assert "2 fetched, 1 after merging" in orchestrator.console.file.getvalue()
    assert len(analyze.await_args.args[0]) == 1
    assert orchestrator.publisher.publish.await_args.kwargs["total_fetched"] == 2


@pytest.mark.parametrize("scraper_type,config,empty_payload", [
    (HackerNewsScraper, HackerNewsConfig(), []),
    (GitHubScraper, [GitHubSourceConfig(type="user_events", username="test")], []),
    (RSSScraper, [RSSSourceConfig(name="feed", url="https://example.com/feed")], "<rss version='2.0'><channel/></rss>"),
    (RedditScraper, RedditConfig(subreddits=[RedditSubredditConfig(subreddit="test")]), {"data": {"children": []}}),
    (TelegramScraper, TelegramConfig(channels=[TelegramChannelConfig(channel="test")]), "<html></html>"),
    (BlueskyScraper, BlueskyConfig(enabled=True, users=[BlueskyUserConfig(handle="bsky.app")]), {"feed": []}),
    (MastodonScraper, MastodonConfig(enabled=True, accounts=[MastodonAccountConfig(acct="alice")]), []),
    (YouTubeScraper, YouTubeConfig(enabled=True, channels=[YouTubeChannelConfig(channel="UC_x5XG1OV2P6uZZ5FSM9Ttw")]), "<feed xmlns='http://www.w3.org/2005/Atom'></feed>"),
    (GDELTScraper, GDELTConfig(enabled=True), {"articles": []}),
    (GoogleNewsScraper, GoogleNewsConfig(enabled=True), "<rss version='2.0'><channel/></rss>"),
])
@pytest.mark.parametrize("status_code", [200, 503])
def test_real_scrapers_distinguish_empty_responses_from_http_failure(scraper_type, config, empty_payload, status_code):
    def handle(request):
        if request.url.path.endswith("/accounts/lookup"):
            if status_code != 200:
                return httpx.Response(status_code, json={"error": "unavailable"})
            return httpx.Response(200, json={"id": "1", "username": "alice", "acct": "alice"})
        if isinstance(empty_payload, str):
            return httpx.Response(status_code, text=empty_payload)
        return httpx.Response(status_code, json=empty_payload)

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await make_collector().fetch_source(
                scraper_type.__name__, scraper_type(config, client), SINCE
            )

    outcome = asyncio.run(fetch())
    report = FetchReport([outcome])
    assert outcome.items == []
    if status_code == 503:
        assert outcome.status == "failure"
        assert outcome.failures
        assert report.status == "failure"
        assert report.all_failed
    else:
        assert outcome.status == "empty"
        assert not outcome.failures
        assert report.status == "success"
        assert not report.all_failed


@pytest.mark.parametrize("has_items", [False, True])
def test_rss_partial_failure_keeps_successful_feed_and_diagnostics(has_items):
    entry = """
    <item><title>Story</title><link>https://example.com/story</link>
    <pubDate>Thu, 01 Jan 2026 12:00:00 GMT</pubDate></item>
    """ if has_items else ""

    def handle(request):
        if request.url.path == "/bad":
            return httpx.Response(503)
        return httpx.Response(200, text=f"<rss version='2.0'><channel>{entry}</channel></rss>")

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            scraper = RSSScraper([
                RSSSourceConfig(name="bad", url="https://example.com/bad"),
                RSSSourceConfig(name="good", url="https://example.com/good"),
            ], client)
            return await make_collector().fetch_source("RSS", scraper, SINCE)

    outcome = asyncio.run(fetch())
    report = FetchReport([outcome])
    assert outcome.status == "partial_failure"
    assert len(outcome.items) == int(has_items)
    assert set(outcome.failures) == {"bad"}
    assert report.status == "partial_failure"
    assert not report.all_failed
    assert report.to_dict()["partial_failure"] == 1


def test_hackernews_reports_failed_story_requests_without_dropping_other_stories():
    def handle(request):
        if request.url.path.endswith("topstories.json"):
            return httpx.Response(200, json=[1, 2])
        if request.url.path.endswith("1.json"):
            return httpx.Response(503)
        return httpx.Response(200, json={
            "id": 2, "title": "Story", "score": 200, "time": SINCE.timestamp(),
            "url": "https://example.com/story",
        })

    async def fetch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await HackerNewsScraper(HackerNewsConfig(), client).fetch(SINCE)

    result = asyncio.run(fetch())
    assert result.status == "partial_failure"
    assert [item.id for item in result.items] == ["hackernews:story:2"]
    assert set(result.failures) == {"story:1"}
