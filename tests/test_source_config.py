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
        ({"twitter": {"fetch_limit": -1}}, "fetch_limit"),
        ({"openbb": {"watchlists": [{"name": "watch", "fetch_limit": 0}]}}, "fetch_limit"),
    ],
)
def test_reject_invalid_source_settings(sources, field):
    with pytest.raises(ValidationError, match=field):
        SourcesConfig.model_validate(sources)
