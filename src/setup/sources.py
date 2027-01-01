"""Build and validate individual source configs from setup entries."""

from collections.abc import Mapping
from typing import Any

from ..models import (
    GitHubSourceConfig,
    RSSSourceConfig,
    RedditSubredditConfig,
    RedditUserConfig,
    TelegramChannelConfig,
)

SetupSourceConfig = (
    GitHubSourceConfig
    | RSSSourceConfig
    | RedditSubredditConfig
    | RedditUserConfig
    | TelegramChannelConfig
)

SETUP_SOURCE_TYPES = frozenset({
    "github_user",
    "github_repo",
    "github_trending",
    "rss",
    "reddit_subreddit",
    "reddit_user",
    "telegram",
})


def _required_text(cfg: Mapping[str, Any], key: str) -> str:
    value = cfg.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"missing or empty {key}")
    return value


def build_source_config(src_type: str, cfg: Mapping[str, Any]) -> SetupSourceConfig:
    """Validate and construct one source config model for a setup entry."""
    if not isinstance(cfg, Mapping):
        raise ValueError("source config must be a mapping")

    if src_type == "github_user":
        return GitHubSourceConfig(
            type="user_events",
            username=_required_text(cfg, "username"),
            enabled=True,
        )
    if src_type == "github_repo":
        return GitHubSourceConfig(
            type="repo_releases",
            owner=_required_text(cfg, "owner"),
            repo=_required_text(cfg, "repo"),
            enabled=True,
        )
    if src_type == "github_trending":
        return GitHubSourceConfig(
            type="trending",
            since=cfg.get("since"),
            language=cfg.get("language"),
            spoken_language=cfg.get("spoken_language"),
            enabled=True,
            category=cfg.get("category", ""),
        )
    if src_type == "rss":
        return RSSSourceConfig(
            name=cfg.get("name", ""),
            url=cfg.get("url", ""),
            enabled=True,
            category=cfg.get("category", ""),
        )
    if src_type == "reddit_subreddit":
        return RedditSubredditConfig(
            subreddit=_required_text(cfg, "subreddit"),
            sort=cfg.get("sort", "hot"),
            fetch_limit=cfg.get("fetch_limit", 15),
            min_score=cfg.get("min_score", 50),
        )
    if src_type == "reddit_user":
        return RedditUserConfig(
            username=_required_text(cfg, "username"),
        )
    if src_type == "telegram":
        return TelegramChannelConfig(
            channel=_required_text(cfg, "channel"),
            fetch_limit=cfg.get("fetch_limit", 20),
        )
    raise ValueError(f"Unsupported setup source type: {src_type!r}")
