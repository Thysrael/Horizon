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


def _recommend(monkeypatch, response: str, existing=None):
    monkeypatch.setattr(
        ai_recommend, "create_ai_client", lambda _config: _FakeClient(response)
    )
    config = AIConfig(provider=AIProvider.OLLAMA, model="llama3.1", api_key_env="")
    return asyncio.run(ai_recommend.get_ai_recommendations(config, "AI tools", existing or []))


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


def test_recommendations_only_count_additional_routes(monkeypatch):
    url = "https://example.com/feed"
    preset = {"type": "rss", "config": {"name": "Blog", "url": url}}
    alias = {"type": "rss", "config": {"name": "Alias", "url": url}}
    routed = {"type": "rss", "config": {**alias["config"], "profile": ["tech-news", "tech-blog"]}}
    response = json.dumps({"sources": [alias, routed, routed]})

    assert _recommend(monkeypatch, response, [preset]) == [{**routed, "origin": "ai"}]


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
                {"type": "reddit_user", "config": {"username": "preset-only"}},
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


@pytest.mark.parametrize("source_type, config", [
    ("rss", {"name": "Example"}),
    ("rss", {"name": "Example", "url": "example.com/feed"}),
    ("rss", {"name": None, "url": "https://example.com/feed"}),
    ("reddit_subreddit", {}),
    ("reddit_subreddit", {"subreddit": "   "}),
    ("reddit_subreddit", {"subreddit": "python", "fetch_limit": 0}),
    ("reddit_subreddit", {"subreddit": "python", "min_score": "high"}),
    ("telegram", {}),
    ("telegram", {"channel": "  "}),
    ("telegram", {"channel": "news", "fetch_limit": 0}),
    ("github_user", {}),
    ("github_user", {"username": " "}),
    ("github_repo", {"owner": "openai"}),
    ("github_repo", {"owner": " ", "repo": "core"}),
    ("github_trending", {"language": ["python"]}),
])
def test_recommendations_with_unusable_configs_are_dropped(monkeypatch, source_type, config):
    invalid_entry = {"type": source_type, "config": config}
    valid = {"type": "rss", "config": {"name": "Example", "url": "https://example.com/feed"}}
    response = json.dumps({"sources": [invalid_entry, valid]})

    assert _recommend(monkeypatch, response) == [{**valid, "origin": "ai"}]


def test_valid_recommendations_build_a_wizard_config(monkeypatch):
    entries = [
        {"type": "rss", "description": "Blog", "config": {"name": "Blog", "url": "https://example.com/feed"}},
        {"type": "reddit_subreddit", "description": "Python", "config": {"subreddit": "python", "fetch_limit": 10}},
        {"type": "github_user", "description": "Alice", "config": {"username": " alice "}},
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
