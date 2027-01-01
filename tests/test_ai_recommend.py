import asyncio
import json

import pytest

from src.models import AIConfig, AIProvider
from src.setup import ai_recommend, wizard


class _FakeClient:
    def __init__(self, response: str):
        self.response = response

    async def complete(self, **kwargs) -> str:
        return self.response


def _recommend(monkeypatch, response: str):
    monkeypatch.setattr(
        ai_recommend, "create_ai_client", lambda _config: _FakeClient(response)
    )
    config = AIConfig(provider=AIProvider.OLLAMA, model="llama3.1", api_key_env="")
    return asyncio.run(ai_recommend.get_ai_recommendations(config, "AI tools", []))


@pytest.mark.parametrize(
    "response",
    [
        "[]",
        '{"sources": "not a list"}',
        '{"sources": [null, 7]}',
    ],
)
def test_malformed_ai_recommendations_are_ignored(monkeypatch, response):
    assert _recommend(monkeypatch, response) == []


def test_valid_recommendations_survive_malformed_entries(monkeypatch):
    valid = {
        "type": "rss",
        "description": "AI research",
        "config": {"name": "Example", "url": "https://example.com/feed"},
    }
    trending = {"type": "github_trending", "config": {"since": "weekly", "language": "python"}}
    response = json.dumps(
        {
            "sources": [
                valid,
                trending,
                {"type": "unknown", "description": "bad", "config": {}},
                {"type": [], "description": "bad", "config": {}},
                {"type": "rss", "description": "bad", "config": []},
                {"type": "rss", "description": None, "config": {}},
            ]
        }
    )

    assert _recommend(monkeypatch, response) == [
        {**valid, "origin": "ai"},
        {**trending, "origin": "ai"},
    ]


@pytest.mark.parametrize(
    "invalid_entry",
    [
        {"type": "rss", "description": "Missing URL", "config": {"name": "Example"}},
        {"type": "rss", "description": "Missing scheme", "config": {"name": "Example", "url": "example.com/feed"}},
        {"type": "rss", "description": "Bad name", "config": {"name": None, "url": "https://example.com/feed"}},
        {"type": "reddit_subreddit", "description": "Missing sub", "config": {}},
        {"type": "reddit_subreddit", "description": "Blank sub", "config": {"subreddit": "   "}},
        {"type": "reddit_subreddit", "description": "Zero limit", "config": {"subreddit": "python", "fetch_limit": 0}},
        {"type": "reddit_subreddit", "description": "Bad score", "config": {"subreddit": "python", "min_score": "high"}},
        {"type": "telegram", "description": "Missing channel", "config": {}},
        {"type": "telegram", "description": "Blank channel", "config": {"channel": "  "}},
        {"type": "telegram", "description": "Zero limit", "config": {"channel": "news", "fetch_limit": 0}},
        {"type": "github_user", "description": "Missing user", "config": {}},
        {"type": "github_user", "description": "Blank user", "config": {"username": " "}},
        {"type": "github_repo", "description": "Missing repo", "config": {"owner": "openai"}},
        {"type": "github_repo", "description": "Blank owner", "config": {"owner": " ", "repo": "core"}},
        {"type": "github_trending", "description": "Bad language", "config": {"language": ["python"]}},
    ],
)
def test_recommendations_with_unusable_configs_are_dropped(monkeypatch, invalid_entry):
    valid = {
        "type": "rss",
        "description": "Valid feed",
        "config": {"name": "Example", "url": "https://example.com/feed"},
    }
    response = json.dumps({"sources": [invalid_entry, valid]})

    assert _recommend(monkeypatch, response) == [{**valid, "origin": "ai"}]


def test_valid_recommendations_build_a_wizard_config(monkeypatch):
    entries = [
        {"type": "rss", "description": "Blog", "config": {"name": "Blog", "url": "https://example.com/feed"}},
        {"type": "reddit_subreddit", "description": "Python", "config": {"subreddit": "python", "fetch_limit": 10}},
        {"type": "github_user", "description": "Alice", "config": {"username": "alice"}},
        {"type": "github_repo", "description": "Core", "config": {"owner": "acme", "repo": "core"}},
        {"type": "github_trending", "description": "Weekly Python", "config": {"since": "weekly", "language": "python"}},
        {"type": "telegram", "description": "Updates", "config": {"channel": "updates", "fetch_limit": 15}},
    ]
    recommendations = _recommend(monkeypatch, json.dumps({"sources": entries}))
    ai_config = AIConfig(provider=AIProvider.OLLAMA, model="llama3.1", api_key_env="")

    built = wizard.build_config(ai_config, recommendations)

    assert len(recommendations) == len(entries)
    assert [str(feed.url) for feed in built.sources.rss] == ["https://example.com/feed"]
    assert [sub.subreddit for sub in built.sources.reddit.subreddits] == ["python"]
    assert [ch.channel for ch in built.sources.telegram.channels] == ["updates"]
    assert [(src.type, src.username, src.owner, src.repo, src.since) for src in built.sources.github] == [
        ("user_events", "alice", None, None, None),
        ("repo_releases", None, "acme", "core", None),
        ("trending", None, None, None, "weekly"),
    ]
