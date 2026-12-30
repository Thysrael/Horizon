import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from src.models import GitHubSourceConfig
from src.processing.deduplication import merge_cross_source_duplicates
from src.scrapers.github import GitHubScraper

TRENDING_HTML = """
<html><body>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/Thysrael/Horizon">Thysrael /Horizon</a>
  </h2>
  <p class="col-9 color-fg-muted my-1 pr-4">Your own AI-powered news radar.</p>
  <div class="f6 color-fg-muted mt-2">
    <span itemprop="programmingLanguage">Python</span>
    <a href="/Thysrael/Horizon/stargazers" class="m-2 Link--muted">17,976</a>
    <span class="d-inline-block float-sm-right">1,026 stars today</span>
  </div>
</article>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/justone">no-slash</a>
  </h2>
  <p>Skipped: href without owner/repo.</p>
</article>
<article class="Box-row">
  <p>Skipped: no repository link.</p>
</article>
</body></html>
"""

TRENDING_HTML_WEEKLY = TRENDING_HTML.replace("stars today", "stars this week")


def _fetch_charts(sources, handler):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            scraper = GitHubScraper(sources, client)
            return await scraper.fetch(datetime(2026, 12, 25, tzinfo=timezone.utc))

    return asyncio.run(run())


def _fetch(source, html=TRENDING_HTML):
    """Fetch one trending source; returns (result, captured request URLs)."""
    captured = []

    def handler(request):
        captured.append(str(request.url))
        return httpx.Response(200, text=html)

    return _fetch_charts([source], handler), captured


def test_trending_reports_each_failed_chart_and_keeps_successful_items():
    sources = [
        GitHubSourceConfig(type="trending"),
        GitHubSourceConfig(type="trending", since="weekly"),
        GitHubSourceConfig(type="trending", since=" WEEKLY ", language="Python"),
        GitHubSourceConfig(type="trending", since="weekly", language="python", spoken_language="zh"),
        GitHubSourceConfig(type="trending", since="monthly"),
    ]

    def handler(request):
        if request.url.params["since"] == "monthly":
            return httpx.Response(200, text=TRENDING_HTML.replace("stars today", "stars this month"))
        if "spoken_language_code" in request.url.params:
            return httpx.Response(429)
        return httpx.Response(503)

    result = _fetch_charts(sources, handler)

    assert result.status == "partial_failure"
    assert result.successful == 1
    [item] = result.items
    assert item.metadata["trending_period"] == "monthly"
    assert set(result.failures) == {
        "trending", "trending:weekly", "trending:weekly:lang=python",
        "trending:weekly:lang=python:spoken=zh",
    }
    assert "503" in result.failures["trending"]
    assert "429" in result.failures["trending:weekly:lang=python:spoken=zh"]


def test_trending_item_is_parsed():
    result, urls = _fetch(
        GitHubSourceConfig(type="trending", category="github-trending")
    )

    assert urls == ["https://github.com/trending?since=daily"]
    assert result.status == "success"
    [item] = result.items
    assert item.title == "Thysrael/Horizon"
    assert str(item.url) == "https://github.com/Thysrael/Horizon"
    assert item.author == "Thysrael"
    # IDs are date-scoped so a repository trending on consecutive days
    # re-enters the digest instead of being deduplicated away.
    assert item.id.startswith("github:trending:")
    assert item.id.endswith(":Thysrael/Horizon")
    assert "Your own AI-powered news radar." in item.content
    assert "Python" in item.content
    assert "17,976" in item.content
    assert "1,026 stars today" in item.content
    assert item.metadata["language"] == "Python"
    assert item.metadata["stars_total"] == "17,976"
    # Period-neutral star count plus the selected chart period.
    assert item.metadata["stars_period"] == 1026
    assert item.metadata["trending_period"] == "daily"
    # Category passes through to metadata like the other GitHub sources.
    assert item.metadata["category"] == "github-trending"


@pytest.mark.parametrize("heading", [
    "It looks like we don’t\n have  any trending repositories for APL.",
    "No trending repositories",
])
def test_trending_empty_chart_is_successful(heading):
    html = f'<main><h2 class="blankslate-heading">{heading}</h2></main>'
    result, _ = _fetch(GitHubSourceConfig(type="trending", language="apl"), html)
    assert result.status == "empty"
    assert result.successful == 1
    assert not result.failures


@pytest.mark.parametrize("html", [
    "",
    "<html><body>Unavailable</body></html>",
    '<article class="Box-row"><h2>Missing link</h2></article>',
    '<article class="Box-row"><h2><a href="/org/repo/issues">Issues</a></h2></article>',
    '<article class="Box-row"><h2><a href="https://example.com/">Site</a></h2></article>',
    '<main><h2 class="blankslate-heading">Sign in</h2></main>',
], ids=["blank", "error", "missing-link", "extra-path", "external", "login"])
def test_trending_reports_unrecognized_pages(html):
    result, _ = _fetch(GitHubSourceConfig(type="trending"), html)
    assert result.status == "failure"
    assert result.successful == 0
    assert "Invalid GitHub Trending page" in result.failures["trending"]


def test_trending_filtered_weekly_request():
    source = GitHubSourceConfig(
        type="trending", since="weekly", language="python", spoken_language="zh",
    )
    result, urls = _fetch(source, TRENDING_HTML_WEEKLY)

    assert urls == [
        "https://github.com/trending/python?since=weekly&spoken_language_code=zh"
    ]
    [item] = result.items
    assert "(weekly)" in item.content
    assert "1,026 stars this week" in item.content
    assert item.metadata["stars_period"] == 1026
    assert item.metadata["trending_period"] == "weekly"


def test_trending_unknown_since_falls_back_to_daily():
    result, urls = _fetch(GitHubSourceConfig(type="trending", since="yearly"))

    assert urls == ["https://github.com/trending?since=daily"]
    [item] = result.items
    assert item.metadata["trending_period"] == "daily"


def test_same_repo_on_two_charts_merges_into_one_item():
    # A repository appearing on the daily and the weekly chart must show up
    # only once in the same digest (cross-source merge by URL + profile).
    daily_result, _ = _fetch(GitHubSourceConfig(type="trending", since="daily"))
    weekly_result, _ = _fetch(
        GitHubSourceConfig(type="trending", since="weekly"), TRENDING_HTML_WEEKLY
    )

    merged = merge_cross_source_duplicates(
        list(daily_result.items) + list(weekly_result.items)
    )

    assert len(merged) == 1
    [item] = merged
    assert item.title == "Thysrael/Horizon"
    assert item.metadata["stars_period"] == 1026
    assert item.metadata["merged_sources"] == ["github"]


def _watch_event(event_id: str, username: str, profile: str = "tech-news"):
    return GitHubScraper([], None)._parse_event(
        {
            "type": "WatchEvent",
            "id": event_id,
            "created_at": "2026-12-01T10:00:00Z",
            "repo": {"name": "example/tool"},
        },
        GitHubSourceConfig(type="user_events", username=username, profile=profile),
    )


def test_star_parser_keeps_the_starring_username_in_metadata():
    item = _watch_event("1", "alice")

    assert item.metadata["github_starred_by"] == ["alice"]


def test_merged_stars_keep_both_starring_usernames_in_either_order():
    alice = _watch_event("1", "alice")
    bob = _watch_event("2", "bob")

    forward = merge_cross_source_duplicates([alice, bob])
    backward = merge_cross_source_duplicates([bob, alice])

    assert len(forward) == len(backward) == 1
    assert sorted(forward[0].metadata["github_starred_by"]) == ["alice", "bob"]
    assert sorted(backward[0].metadata["github_starred_by"]) == ["alice", "bob"]


def test_repeated_star_counts_once_and_a_push_never_joins_the_star_list():
    push = GitHubScraper([], None)._parse_event(
        {
            "type": "PushEvent",
            "id": "3",
            "created_at": "2026-12-01T11:00:00Z",
            "repo": {"name": "example/tool"},
            "payload": {"ref": "refs/heads/main"},
        },
        GitHubSourceConfig(type="user_events", username="carol", profile="tech-news"),
    )

    merged = merge_cross_source_duplicates(
        [push, _watch_event("4", "alice"), _watch_event("5", "alice")]
    )

    assert len(merged) == 1
    # The push is the richest item, so it stays primary, but its author
    # never enters the star list and a repeated star is not counted twice.
    assert merged[0].author == "carol"
    assert merged[0].metadata["github_starred_by"] == ["alice"]


def test_star_actors_stay_within_their_profile_route():
    alice = _watch_event("6", "alice", profile="tech-news")
    bob = _watch_event("7", "bob", profile="research")

    merged = merge_cross_source_duplicates([alice, bob])

    assert len(merged) == 2
    by_profile = {str(item.profile): item for item in merged}
    assert by_profile["tech-news"].metadata["github_starred_by"] == ["alice"]
    assert by_profile["research"].metadata["github_starred_by"] == ["bob"]


def test_only_the_star_list_is_merged_across_duplicates():
    from src.models import ContentItem, SourceType

    first = ContentItem(
        id="github:event:8",
        source_type=SourceType.GITHUB,
        title="alice starred example/tool",
        url="https://github.com/example/tool",
        author="alice",
        published_at=datetime(2026, 12, 30, tzinfo=timezone.utc),
        metadata={"github_starred_by": ["alice"], "labels": ["one"]},
    )
    second = ContentItem(
        id="github:event:9",
        source_type=SourceType.GITHUB,
        title="bob starred example/tool",
        url="https://github.com/example/tool",
        author="bob",
        published_at=datetime(2026, 12, 30, tzinfo=timezone.utc),
        metadata={"github_starred_by": ["bob"], "labels": ["two"]},
    )

    merged = merge_cross_source_duplicates([first, second])

    assert len(merged) == 1
    assert sorted(merged[0].metadata["github_starred_by"]) == ["alice", "bob"]
    # Other list fields keep the primary item's value.
    assert merged[0].metadata["labels"] == ["one"]
