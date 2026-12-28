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
        ({"youtube": {"channels": [{"channel": "UC_x5XG1OV2P6uZZ5FSM9Ttw", "fetch_limit": 0}]}}, "fetch_limit"),
        ({"youtube": {"channels": [{"channel": "@handle", "mode": "feed"}]}}, "UC"),
        ({"youtube": {"keywords": [{"query": "   "}]}}, "query"),
    ],
)
def test_reject_invalid_source_settings(sources, field):
    with pytest.raises(ValidationError, match=field):
        SourcesConfig.model_validate(sources)
