import pytest
from pydantic import ValidationError

from src.models import SourcesConfig


@pytest.mark.parametrize(
    "sources, field",
    [
        ({"telegram": {"channels": [{"channel": "news", "fetch_limit": 0}]}}, "fetch_limit"),
        ({"hackernews": {"fetch_top_stories": -1}}, "fetch_top_stories"),
        ({"twitter": {"mode": "playwrit"}}, "mode"),
        ({"mastodon": {"accounts": [{"acct": "alice", "fetch_limit": 0}]}}, "fetch_limit"),
        ({"mastodon": {"default_instance": ""}}, "default_instance"),
        ({"reddit": {"subreddits": [{"subreddit": "python", "fetch_limit": -1}]}}, "fetch_limit"),
        ({"reddit": {"users": [{"username": "spez", "fetch_limit": 0}]}}, "fetch_limit"),
        ({"reddit": {"keywords": [{"query": "  "}]}}, "query"),
        ({"reddit": {"provider": "redlitsen"}}, "provider"),
        ({"reddit": {"fetch_comments": -1}}, "fetch_comments"),
        ({"twitter": {"fetch_limit": -1}}, "fetch_limit"),
        ({"openbb": {"watchlists": [{"name": "watch", "fetch_limit": 0}]}}, "fetch_limit"),
    ],
)
def test_reject_invalid_source_settings(sources, field):
    with pytest.raises(ValidationError, match=field):
        SourcesConfig.model_validate(sources)


def test_profile_filter_preserves_routes_overrides_and_disabled_targets():
    sources = SourcesConfig.model_validate({
        "github": [{"type": "trending", "profile": "other"}],
        "rss": [
            {"name": "shared", "url": "https://example.org", "profile": ["other", " news "]},
            {"name": "auto", "url": "https://example.com", "profile": "auto"},
        ],
        "bluesky": {
            "enabled": True, "profile": "news",
            "users": [{"handle": "a"}, {"handle": "b", "profile": "other"}],
            "keywords": [{"query": "ai", "profile": "auto"}],
        },
        "telegram": {"channels": [{"channel": "muted", "profile": "news", "enabled": False}]},
        "twitter": {"users": ["alice"], "keywords": ["topic"], "profile": "news"},
        "google_news": {"enabled": True, "profile": "other"},
    })
    original = sources.model_dump()
    selected = sources.for_profile("news")
    assert selected.enabled_target_counts() == {"rss": 1, "bluesky": 1, "twitter": 2}
    assert selected.rss[0].profile == ["other", " news "]
    assert [u.handle for u in selected.bluesky.users] == ["a"]
    assert sources.for_profile("news", include_unrouted=True).enabled_target_counts() == {
        "rss": 2, "bluesky": 2, "twitter": 2, "hackernews": 1,
    }
    assert sources.model_dump() == original
