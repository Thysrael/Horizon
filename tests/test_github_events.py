import asyncio
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from dotenv import dotenv_values

from src.models import GitHubSourceConfig
from src.scrapers.github import GitHubScraper


def _fetch_pages(handle):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            source = GitHubSourceConfig(type="user_events", username="torvalds")
            scraper = GitHubScraper([source], client)
            return await scraper.fetch(datetime(2026, 11, 1, tzinfo=timezone.utc))

    return asyncio.run(run())


def _fetch_events(events):
    return _fetch_pages(lambda _: httpx.Response(200, json=events))


def _push_event(payload):
    return {
        "id": "1",
        "type": "PushEvent",
        "created_at": "2026-11-02T12:00:00Z",
        "repo": {"name": "torvalds/linux"},
        "payload": payload,
    }


def test_env_example_does_not_send_a_placeholder_token(monkeypatch):
    example = dotenv_values(Path(__file__).resolve().parents[1] / ".env.example")
    monkeypatch.setenv("GITHUB_TOKEN", example.get("GITHUB_TOKEN", ""))

    result = _fetch_pages(
        lambda request: httpx.Response(401 if "Authorization" in request.headers else 200, json=[])
    )

    assert result.status == "empty"


def test_push_event_without_commits_does_not_claim_zero_commits():
    # The public Events API no longer includes "commits" in PushEvent payloads.
    result = _fetch_events([_push_event({
        "before": "aaa111",
        "head": "bbb222",
        "push_id": 123,
        "ref": "refs/heads/master",
        "repository_id": 2325298,
    })])

    assert result.status == "success"
    [item] = result.items
    assert item.title == "torvalds pushed to torvalds/linux (master)"
    assert item.content == ""


def test_push_event_with_commits_keeps_count_and_messages():
    result = _fetch_events([_push_event({
        "ref": "refs/heads/master",
        "commits": [{"message": "first"}, {"message": "second"}],
    })])

    [item] = result.items
    assert item.title == "torvalds pushed 2 commit(s) to torvalds/linux"
    assert item.content == "first\nsecond"
    assert str(item.url) == "https://github.com/torvalds/linux"


def test_user_events_include_following_pages_within_window():
    # Page 1 contains irrelevant events; a tracked event on page 2 is still recent.
    # A repeated ID can occur when new events arrive between page requests.
    recent = _push_event({"ref": "refs/heads/main"})
    page1 = [{**recent, "id": str(i), "type": "IssuesEvent"} for i in range(10, 109)] + [recent]
    boundary = {**recent, "id": "2", "created_at": "2026-11-01T00:00:00Z"}
    stale = {**recent, "id": "3", "created_at": "2026-10-31T23:59:59Z"}
    pages = {1: page1, 2: [recent, stale, boundary]}
    requested = []

    def handle(request):
        page = int(request.url.params.get("page", "1"))
        requested.append((page, request.url.params.get("per_page")))
        headers = {"Link": '<https://api.github.com/users/torvalds/events/public?page=2&per_page=100>; rel="next"'} if page == 1 else {}
        return httpx.Response(200, json=pages[page], headers=headers)

    result = _fetch_pages(handle)
    assert result.status == "success"
    assert [item.id for item in result.items] == ["github:event:1", "github:event:2"]
    assert requested == [(1, "100"), (2, "100")]


def test_user_event_page_limit():
    requested = []

    def handle(request):
        page = int(request.url.params.get("page", "1"))
        requested.append(page)
        # GitHub documents at most 300 events; even an inconsistent Link MUST
        # NOT cause endless requests beyond the documented three 100-event pages.
        headers = {"Link": f'<https://api.github.com/users/torvalds/events/public?page={page + 1}&per_page=100>; rel="next"'}
        return httpx.Response(200, json=[{**_push_event({}), "id": str(page)}], headers=headers)

    result = _fetch_pages(handle)
    assert [item.id for item in result.items] == ["github:event:1", "github:event:2", "github:event:3"]
    assert requested == [1, 2, 3]


def test_user_events_stop_only_after_a_whole_page_is_stale():
    stale = {**_push_event({}), "created_at": "2026-10-31T23:59:59Z"}
    boundary = {**_push_event({}), "type": "IssuesEvent", "created_at": "2026-11-01T00:00:00Z"}
    pages = {1: [stale, boundary], 2: [stale]}
    requested = []

    def handle(request):
        page = int(request.url.params["page"])
        requested.append(page)
        return httpx.Response(200, json=pages[page], headers={
            "Link": f'<https://api.github.com/users/torvalds/events/public?page={page + 1}>; rel="next"',
        })

    result = _fetch_pages(handle)
    assert result.status == "empty"
    assert requested == [1, 2]


@pytest.mark.parametrize("failed_page", [1, 2])
def test_user_event_failure_preserves_completed_pages(failed_page):
    def handle(request):
        if int(request.url.params["page"]) == failed_page:
            return httpx.Response(503)
        return httpx.Response(200, json=[_push_event({})], headers={
            "Link": '<https://api.github.com/users/torvalds/events/public?page=2>; rel="next"',
        })

    result = _fetch_pages(handle)
    assert result.status == ("failure" if failed_page == 1 else "partial_failure")
    assert "503" in result.failures["torvalds"]
    assert [item.id for item in result.items] == ([] if failed_page == 1 else ["github:event:1"])
