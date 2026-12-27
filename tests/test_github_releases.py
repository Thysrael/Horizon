import asyncio
from datetime import datetime, timezone

import httpx

from src.models import GitHubSourceConfig
from src.scrapers.github import GitHubScraper


def test_release_without_author_does_not_fail_repo_fetch():
    base = {
        "draft": False,
        "published_at": "2026-11-01T12:00:00Z",
        "body": "Notes",
    }
    releases = [
        {
            **base,
            "id": 1,
            "tag_name": "v1",
            "html_url": "https://github.com/org/repo/releases/tag/v1",
            "author": None,
        },
        {
            **base,
            "id": 2,
            "tag_name": "v2",
            "html_url": "https://github.com/org/repo/releases/tag/v2",
            "author": {"login": "maintainer"},
        },
        {
            **base,
            "id": 3,
            "tag_name": "v3",
            "html_url": "https://github.com/org/repo/releases/tag/v3",
            "author": {},
        },
    ]

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=releases))
        ) as client:
            scraper = GitHubScraper(
                [GitHubSourceConfig(type="repo_releases", owner="org", repo="repo")],
                client,
            )
            return await scraper.fetch(datetime(2026, 10, 31, tzinfo=timezone.utc))

    result = asyncio.run(run())
    assert result.status == "success"
    assert [(item.title, item.author) for item in result.items] == [
        ("org/repo released v1", None),
        ("org/repo released v2", "maintainer"),
        ("org/repo released v3", None),
    ]
