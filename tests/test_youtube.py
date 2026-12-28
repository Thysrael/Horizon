"""Tests for the YouTube source scraper (public Atom feed + optional Apify)."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from pydantic import ValidationError

from src.models import (
    SourceType,
    YouTubeChannelConfig,
    YouTubeConfig,
    YouTubeKeywordConfig,
    extract_youtube_channel_id,
)
from src.scrapers.collector import sub_source_label
from src.scrapers.youtube import YouTubeScraper


CHANNEL_ID = "UC_x5XG1OV2P6uZZ5FSM9Ttw"
CHANNEL_ID_2 = "UC2eYZa60xK0l7hM7h1n7Q2A"


def _atom_feed(entries: list[dict], title: str = "Google for Developers") -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"'
        ' xmlns:media="http://search.yahoo.com/mrss/"'
        ' xmlns="http://www.w3.org/2005/Atom">',
        f"  <title>{title}</title>",
    ]
    for e in entries:
        parts.append("  <entry>")
        parts.append(f"    <id>yt:video:{e['video_id']}</id>")
        parts.append(f"    <yt:videoId>{e['video_id']}</yt:videoId>")
        parts.append(f"    <title>{e['title']}</title>")
        parts.append(f"    <link rel=\"alternate\" href=\"{e.get('url', 'https://www.youtube.com/watch?v=' + e['video_id'])}\"/>")
        parts.append(f"    <author><name>{e.get('author', title)}</name></author>")
        parts.append(f"    <published>{e['published']}</published>")
        parts.append("    <media:group>")
        parts.append(f"      <media:description>{e.get('description', '')}</media:description>")
        parts.append("      <media:community>")
        parts.append(f"        <media:starRating count=\"{e.get('likes', 0)}\" average=\"5.00\" min=\"1\" max=\"5\"/>")
        parts.append(f"        <media:statistics views=\"{e.get('views', 0)}\"/>")
        parts.append("      </media:community>")
        parts.append("    </media:group>")
        parts.append("  </entry>")
    parts.append("</feed>")
    return "\n".join(parts)


def _run_fetch(config: YouTubeConfig, handler, since: datetime):
    async def _go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await YouTubeScraper(config, client).fetch(since)

    return asyncio.run(_go())


def test_extract_youtube_channel_id():
    assert extract_youtube_channel_id(CHANNEL_ID) == CHANNEL_ID
    assert extract_youtube_channel_id(f"https://www.youtube.com/channel/{CHANNEL_ID}/videos") == CHANNEL_ID
    assert extract_youtube_channel_id("@AndrejKarpathy") is None
    assert extract_youtube_channel_id("https://www.youtube.com/@AndrejKarpathy") is None


def test_channel_config_rejects_feed_mode_for_handle():
    with pytest.raises(ValidationError, match="UC"):
        YouTubeChannelConfig(channel="@AndrejKarpathy", mode="feed")


def test_public_atom_feed_requires_no_apify_token(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    now = datetime.now(timezone.utc)
    recent = (now - timedelta(hours=2)).isoformat()
    old = (now - timedelta(hours=48)).isoformat()

    xml = _atom_feed([
        {
            "video_id": "abc12345678",
            "title": "Recent AI Release",
            "published": recent,
            "description": "Walkthrough of the new release.",
            "views": 12500,
            "likes": 430,
        },
        {
            "video_id": "low12345678",
            "title": "Low View Clip",
            "published": recent,
            "views": 50,
        },
        {
            "video_id": "old12345678",
            "title": "Old Video",
            "published": old,
            "views": 99000,
        },
    ])

    seen_urls = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.url.host == "www.youtube.com"
        assert request.url.params["channel_id"] == CHANNEL_ID
        return httpx.Response(200, text=xml)

    config = YouTubeConfig(
        enabled=True,
        channels=[
            YouTubeChannelConfig(
                channel=f"https://www.youtube.com/channel/{CHANNEL_ID}",
                min_views=100,
                category="video",
                profile="tech-news",
            )
        ],
    )
    result = _run_fetch(config, handler, now - timedelta(hours=24))

    assert result.status == "success"
    assert len(seen_urls) == 1
    assert len(result.items) == 1
    item = result.items[0]
    assert item.id == "youtube:video:abc12345678"
    assert item.source_type == SourceType.YOUTUBE
    assert item.title == "Recent AI Release"
    assert item.metadata["views"] == 12500
    assert item.metadata["likes"] == 430
    assert item.metadata["source_mode"] == "feed"
    assert item.metadata["category"] == "video"
    assert item.profile == "tech-news"
    assert sub_source_label(item) == "Google for Developers"


def test_public_atom_feed_retries_on_429(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    now = datetime.now(timezone.utc)
    attempts = 0
    xml = _atom_feed([{
        "video_id": "ret12345678",
        "title": "Recovered Video",
        "published": (now - timedelta(hours=1)).isoformat(),
        "views": 1000,
    }])

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, text=xml)

    config = YouTubeConfig(
        enabled=True,
        channels=[YouTubeChannelConfig(channel=CHANNEL_ID)],
    )
    result = _run_fetch(config, handler, now - timedelta(hours=24))

    assert attempts == 2
    assert result.status == "success"
    assert len(result.items) == 1


def test_public_atom_feed_per_target_isolation(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    now = datetime.now(timezone.utc)
    xml = _atom_feed([{
        "video_id": "ok112345678",
        "title": "Healthy Channel Video",
        "published": (now - timedelta(hours=1)).isoformat(),
        "views": 300,
    }])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["channel_id"] == CHANNEL_ID_2:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(200, text=xml)

    config = YouTubeConfig(
        enabled=True,
        channels=[
            YouTubeChannelConfig(channel=CHANNEL_ID),
            YouTubeChannelConfig(channel=CHANNEL_ID_2),
        ],
    )
    result = _run_fetch(config, handler, now - timedelta(hours=24))

    assert result.status == "partial_failure"
    assert f"channel:{CHANNEL_ID_2}" in result.failures
    assert len(result.items) == 1
    assert result.items[0].id == "youtube:video:ok112345678"


def test_apify_handle_channel_and_keyword_search_with_dedup(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    now = datetime.now(timezone.utc)
    recent = (now - timedelta(hours=3)).isoformat()
    payloads: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and "/acts/" in path and path.endswith("/runs"):
            actor = path.split("/acts/")[1].split("/runs")[0]
            body = json.loads(request.content.decode())
            payloads.append((actor, body))
            run_id = "run_ch" if "channel" in actor else "run_kw"
            ds_id = "ds_ch" if "channel" in actor else "ds_kw"
            return httpx.Response(201, json={"data": {"id": run_id, "defaultDatasetId": ds_id}})
        if "/actor-runs/" in path:
            return httpx.Response(200, json={"data": {"status": "SUCCEEDED"}})
        if "/datasets/ds_ch/items" in path:
            return httpx.Response(200, json=[
                {
                    "videoId": "shared12345",
                    "videoUrl": "https://www.youtube.com/watch?v=shared12345",
                    "title": "Deep Dive into LLMs",
                    "description": "Full walkthrough.",
                    "publishedAt": recent,
                    "viewCount": 50000,
                    "likeCount": 2400,
                    "commentCount": 180,
                    "durationSeconds": 1800,
                    "channelId": "UCkarpathy",
                    "channelName": "Andrej Karpathy",
                    "isShort": False,
                },
            ])
        if "/datasets/ds_kw/items" in path:
            return httpx.Response(200, json=[
                {
                    "type": "video",
                    "videoId": "shared12345",
                    "url": "https://www.youtube.com/watch?v=shared12345",
                    "title": "Deep Dive into LLMs",
                    "publishedAt": recent,
                    "viewCount": 50000,
                    "channelName": "Andrej Karpathy",
                    "isShort": False,
                },
                {
                    "type": "video",
                    "videoId": "short123456",
                    "url": "https://www.youtube.com/shorts/short123456",
                    "title": "Quick Short",
                    "publishedAt": recent,
                    "viewCount": 9000,
                    "channelName": "Creator",
                    "isShort": True,
                },
                {
                    "type": "video",
                    "videoId": "unique12345",
                    "url": "https://www.youtube.com/watch?v=unique12345",
                    "title": "Agentic Workflows Benchmark",
                    "description": "New benchmark results.",
                    "publishedAt": recent,
                    "viewCount": 8200,
                    "durationSeconds": 620,
                    "channelName": "AI Engineering",
                    "isShort": False,
                },
            ])
        pytest.fail(f"Unexpected request: {request.method} {request.url}")

    config = YouTubeConfig(
        enabled=True,
        channels=[
            YouTubeChannelConfig(
                channel="@AndrejKarpathy",
                fetch_limit=10,
                min_views=1000,
                profile="tech-news",
            )
        ],
        keywords=[
            YouTubeKeywordConfig(
                query="AI agents",
                fetch_limit=15,
                min_views=500,
                exclude_shorts=True,
                profile="tech-news",
            )
        ],
    )

    since = now - timedelta(hours=24)
    result = _run_fetch(config, handler, since)

    assert result.status == "success"
    assert len(payloads) == 2

    ch_actor, ch_body = payloads[0]
    assert ch_actor == "khadinakbar~youtube-channel-videos-scraper"
    assert ch_body["channelUrls"] == ["@AndrejKarpathy"]
    assert ch_body["sortBy"] == "latest"
    assert ch_body["publishedAfter"] == since.strftime("%Y-%m-%d")
    assert ch_body["minViews"] == 1000

    kw_actor, kw_body = payloads[1]
    assert kw_actor == "khadinakbar~youtube-search-scraper"
    assert kw_body["searchQueries"] == ["AI agents"]
    assert kw_body["resultType"] == "video"
    assert kw_body["excludeShorts"] is True
    assert kw_body["minViews"] == 500

    assert [item.id for item in result.items] == [
        "youtube:video:shared12345",
        "youtube:video:unique12345",
    ]
    assert result.items[0].metadata["comments"] == 180
    assert result.items[0].metadata["duration_seconds"] == 1800
    assert sub_source_label(result.items[1]) == "search:AI agents"


def test_apify_failed_run_reports_failure(monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "test_token")
    now = datetime.now(timezone.utc)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/runs"):
            return httpx.Response(201, json={"data": {"id": "run_bad", "defaultDatasetId": "ds_bad"}})
        if "/actor-runs/run_bad" in request.url.path:
            return httpx.Response(200, json={"data": {"status": "FAILED"}})
        pytest.fail(f"Unexpected request: {request.method} {request.url}")

    config = YouTubeConfig(
        enabled=True,
        keywords=[YouTubeKeywordConfig(query="AI agents")],
    )
    result = _run_fetch(config, handler, now - timedelta(hours=24))

    assert result.status == "failure"
    assert "search:AI agents" in result.failures
    assert result.items == []


def test_missing_apify_token_preserves_public_feed_items(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    now = datetime.now(timezone.utc)
    xml = _atom_feed([{
        "video_id": "pub12345678",
        "title": "Public Feed Video",
        "published": (now - timedelta(hours=1)).isoformat(),
        "views": 500,
    }])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.youtube.com":
            return httpx.Response(200, text=xml)
        pytest.fail(f"Unexpected Apify call without token: {request.url}")

    config = YouTubeConfig(
        enabled=True,
        channels=[YouTubeChannelConfig(channel=CHANNEL_ID)],
        keywords=[YouTubeKeywordConfig(query="AI agents")],
    )
    result = _run_fetch(config, handler, now - timedelta(hours=24))

    assert result.status == "partial_failure"
    assert "credentials" in result.failures
    assert len(result.items) == 1
    assert result.items[0].id == "youtube:video:pub12345678"


def test_disabled_youtube_returns_empty(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("Disabled scraper must not make HTTP calls")

    config = YouTubeConfig(
        enabled=False,
        channels=[YouTubeChannelConfig(channel=CHANNEL_ID)],
    )
    result = _run_fetch(config, handler, datetime.now(timezone.utc))

    assert result.status == "empty"
    assert result.items == []
