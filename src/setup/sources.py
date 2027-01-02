"""Build and validate individual source configs from setup entries."""

import json
from collections.abc import Mapping
from typing import Any

from ..models import (
    GitHubSourceConfig,
    RSSSourceConfig,
    RedditSubredditConfig,
    RedditUserConfig,
    TelegramChannelConfig,
    profile_route_key,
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
    return value.strip()


def build_source_config(src_type: str, cfg: Mapping[str, Any]) -> SetupSourceConfig:
    """Validate and construct one source config model for a setup entry."""
    if not isinstance(cfg, Mapping):
        raise ValueError("source config must be a mapping")

    profile = cfg.get("profile")
    if src_type == "github_user":
        return GitHubSourceConfig(type="user_events", username=_required_text(cfg, "username"), profile=profile)
    if src_type == "github_repo":
        return GitHubSourceConfig(
            type="repo_releases",
            owner=_required_text(cfg, "owner"),
            repo=_required_text(cfg, "repo"),
            profile=profile,
        )
    if src_type == "github_trending":
        return GitHubSourceConfig(
            type="trending",
            since=cfg.get("since"),
            language=cfg.get("language"),
            spoken_language=cfg.get("spoken_language"),
            category=cfg.get("category", ""),
            profile=profile,
        )
    if src_type == "rss":
        return RSSSourceConfig(
            name=cfg.get("name", ""), url=cfg.get("url", ""), category=cfg.get("category", ""), profile=profile
        )
    if src_type == "reddit_subreddit":
        return RedditSubredditConfig(
            subreddit=_required_text(cfg, "subreddit"),
            sort=cfg.get("sort", "hot"),
            time_filter=cfg.get("time_filter", "day"),
            fetch_limit=cfg.get("fetch_limit", 15),
            min_score=cfg.get("min_score", 50),
            profile=profile,
        )
    if src_type == "reddit_user":
        return RedditUserConfig(username=_required_text(cfg, "username"), sort=cfg.get("sort", "new"), profile=profile)
    if src_type == "telegram":
        return TelegramChannelConfig(
            channel=_required_text(cfg, "channel"),
            fetch_limit=cfg.get("fetch_limit", 20),
            profile=profile,
        )
    raise ValueError(f"Unsupported setup source type: {src_type!r}")


def source_target(source: SetupSourceConfig) -> tuple:
    """Identify targets that merge must leave to the user's existing configuration."""
    if isinstance(source, GitHubSourceConfig):
        if source.type == "user_events":
            return source.type, source.username
        if source.type == "trending":
            return source.type, *source.trending_filters()
        return source.type, source.owner, source.repo
    if isinstance(source, RSSSourceConfig):
        return "rss", str(source.url)
    if isinstance(source, RedditSubredditConfig):
        return "reddit_subreddit", source.subreddit
    if isinstance(source, RedditUserConfig):
        return "reddit_user", source.username
    return "telegram", source.channel


def source_key(source: dict | SetupSourceConfig) -> tuple:
    """Compare setup entries and built configs by effective feed and profile route."""
    if isinstance(source, dict):
        kind, config = source.get("type", ""), source.get("config", {})
        if kind == "hackernews":
            return (kind,)
        try:
            source = build_source_config(kind, config)
        except ValueError:
            # An unknown or incomplete preset should not prevent reviewing the others.
            return kind, json.dumps(config, sort_keys=True)

    key = source_target(source), profile_route_key(source.profile)
    if isinstance(source, RedditSubredditConfig) and source.sort in ("top", "controversial"):
        return *key, source.sort, source.time_filter
    if isinstance(source, (RedditSubredditConfig, RedditUserConfig)):
        return *key, source.sort
    return key


def unique_sources(sources):
    """Keep the first occurrence of each route in input order."""
    unique = {}
    for source in sources:
        unique.setdefault(source_key(source), source)
    return list(unique.values())
