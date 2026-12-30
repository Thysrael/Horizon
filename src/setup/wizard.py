"""Interactive setup wizard for Horizon configuration."""

import argparse
import os
import shlex
import sys
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table
from rich.text import Text

from ..cli.arguments import add_data_dir_arguments, add_log_level_argument
from ..cli.logging import configure_logging
from ..models import (
    AIConfig,
    AIProvider,
    AI_PROVIDER_DEFAULTS,
    CollectionConfig,
    Config,
    DigestConfig,
    GitHubSourceConfig,
    HackerNewsConfig,
    ProcessingConfig,
    ProfileSettingsConfig,
    RSSSourceConfig,
    RedditConfig,
    RedditSubredditConfig,
    RedditUserConfig,
    SourcesConfig,
    TelegramChannelConfig,
    TelegramConfig,
)
from ..storage.manager import ConfigError, StorageManager
from .presets import load_presets, match_sources


console = Console(stderr=True)


def print_banner():
    """Print the setup wizard banner."""
    banner = r"""
[bold blue]
  _    _            _
 | |  | |          (_)
 | |__| | ___  _ __ _ ___  ___  _ __
 |  __  |/ _ \| '__| |_  / / _ \| '_ \
 | |  | | (_) | |  | |/ / | (_) | | | |
 |_|  |_|\___/|_|  |_/___| \___/|_| |_|
[/bold blue]
[cyan]  Setup Wizard — Configure your information sources[/cyan]
    """
    console.print(banner)


def configure_ai() -> Optional[AIConfig]:
    """Step 1: Configure AI provider.

    Returns:
        AIConfig if configured, None if user skips.
    """
    console.print("\n[bold]Step 1: AI Configuration[/bold]\n")

    providers = [p.value for p in AIProvider]
    console.print(f"Available providers: {', '.join(providers)}")
    provider = Prompt.ask(
        "AI provider",
        choices=providers,
        default="openai",
        console=console,
    )
    provider_enum = AIProvider(provider)

    provider_defaults = AI_PROVIDER_DEFAULTS.get(provider_enum, {})
    chatgpt_account = azure_endpoint_env = api_version = None
    if provider_enum == AIProvider.OPENAI_CHATGPT:
        from ..ai.chatgpt_auth import ChatGPTAuth, MANAGE_USAGE_URL
        auth = ChatGPTAuth()
        session = auth.status()
        if not session.get("plan_usage"):
            console.print("Continue with ChatGPT in your browser.")
            session = auth.sign_in(
                enable_plan=session.get("connected", False),
                show_url=lambda url: console.print(url, markup=False, soft_wrap=True),
            )
        chatgpt_account = session["client_id"]
        catalog = auth.models(chatgpt_account)
        if not catalog:
            raise ValueError("No models are available for this ChatGPT account.")
        for entry in catalog:
            console.print(f"  {entry['slug']}: {entry['display_name']}", markup=False)
        model = Prompt.ask(
            "ChatGPT model", choices=[entry["slug"] for entry in catalog],
            default=catalog[0]["slug"], console=console,
        )
        base_url, api_key_env = "", ""
        console.print(f"Using ChatGPT plan. Manage usage: {MANAGE_USAGE_URL}")
    else:
        model = Prompt.ask(
            "Model name", default=provider_defaults.get("model", ""), console=console
        )
        if provider_enum == AIProvider.AZURE:
            base_url_prompt = None
        elif provider_enum == AIProvider.OLLAMA:
            base_url_prompt = "Ollama base URL (leave empty for http://localhost:11434)"
        elif provider_enum == AIProvider.LITELLM:
            base_url_prompt = "LiteLLM proxy URL (leave empty to call the provider directly)"
        else:
            base_url_prompt = "Base URL (leave empty for default)"
        base_url = Prompt.ask(base_url_prompt, default="", console=console) if base_url_prompt else ""
        api_key_env = Prompt.ask(
            "API key environment variable name",
            default=provider_defaults.get("api_key_env", "API_KEY"), console=console,
        )
        if provider_enum == AIProvider.AZURE:
            azure_endpoint_env = Prompt.ask(
                "Azure endpoint environment variable name",
                default=provider_defaults["azure_endpoint_env"], console=console,
            )
            api_version = Prompt.ask(
                "Azure API version", default=provider_defaults["api_version"], console=console
            )

    # Check if the key is actually set
    if api_key_env and not os.getenv(api_key_env):
        console.print(
            f"⚠  {api_key_env} is not set in environment or .env file.", style="yellow", markup=False
        )
        console.print("   AI features (smart recommendations) will be skipped.")
        console.print(f"   Add it to your .env file later: {api_key_env}=your_key_here\n", markup=False)

    if azure_endpoint_env and not os.getenv(azure_endpoint_env):
        console.print(
            f"⚠  {azure_endpoint_env} is not set in environment or .env file.\n"
            f"   Add it to your .env file: {azure_endpoint_env}=https://your-resource.openai.azure.com\n",
            style="yellow", markup=False,
        )

    languages = Prompt.ask(
        "Output languages (comma-separated)",
        default="zh,en",
        console=console,
    )
    lang_list = [l.strip() for l in languages.split(",") if l.strip()]

    return AIConfig(
        provider=provider_enum,
        model=model,
        base_url=base_url or None,
        api_key_env=api_key_env,
        chatgpt_account=chatgpt_account,
        azure_endpoint_env=azure_endpoint_env,
        api_version=api_version,
        temperature=0.3,
        max_tokens=8192,
        languages=lang_list,
    )


def _ai_recommendations_available(ai_config: AIConfig) -> bool:
    if ai_config.provider == AIProvider.OPENAI_CHATGPT:
        from ..ai.chatgpt_auth import ChatGPTAuth
        return ChatGPTAuth().status(ai_config.chatgpt_account)["plan_usage"]
    if ai_config.provider == AIProvider.OLLAMA:
        return True
    if ai_config.provider == AIProvider.LITELLM and not ai_config.api_key_env:
        # LiteLLM falls back to the upstream provider's own credentials.
        return True
    return bool(ai_config.api_key_env and os.getenv(ai_config.api_key_env))


def get_interests() -> str:
    """Step 2: Get user's interest description.

    Returns:
        Free-form interest string.
    """
    console.print("\n[bold]Step 2: Describe Your Interests[/bold]\n")
    console.print(
        "Describe what topics you'd like to follow. "
        "You can use Chinese, English, or both.\n"
        "[dim]Examples: \"LLM inference\", \"具身智能\", \"Rust systems programming\", "
        "\"web security\", \"开源工具\"[/dim]\n"
    )
    interests = Prompt.ask("Your interests", console=console)
    return interests


def select_sources(
    preset_sources: List[Dict],
    ai_sources: List[Dict],
) -> List[Dict]:
    """Step 5: Interactive source selection with a rich table.

    Args:
        preset_sources: Sources matched from presets.
        ai_sources: Sources recommended by AI.

    Returns:
        List of selected source dicts.
    """
    all_sources = preset_sources + ai_sources
    if not all_sources:
        console.print("[yellow]No sources matched your interests.[/yellow]")
        return []

    # Display the recommendation table
    console.print("\n[bold]Step 3: Review Recommended Sources[/bold]\n")

    table = Table(show_header=True, header_style="bold")
    table.add_column("#", justify="right", style="dim", width=3)
    table.add_column("Type", width=12)
    table.add_column("Description", min_width=30)
    table.add_column("Origin", width=8)
    table.add_column("Enabled", justify="center", width=7)

    enabled = [True] * len(all_sources)

    for i, src in enumerate(all_sources):
        origin_style = "green" if src.get("origin") == "preset" else "cyan"
        table.add_row(
            str(i + 1),
            Text(src.get("type") or "?"),
            Text(src.get("description") or ""),
            Text(src.get("origin") or "?", style=origin_style),
            "✓",
        )

    console.print(table)

    # Let user toggle
    console.print(
        "\n[dim]Enter numbers to toggle off/on (e.g. '3 5 7'), or press Enter to accept all:[/dim]"
    )
    toggle_input = Prompt.ask("Toggle", default="", console=console).strip()

    if toggle_input:
        for num_str in toggle_input.split():
            try:
                idx = int(num_str) - 1
                if 0 <= idx < len(enabled):
                    enabled[idx] = not enabled[idx]
            except ValueError:
                pass

    selected = [src for src, on in zip(all_sources, enabled) if on]
    console.print(f"\n[green]✓ {len(selected)} sources selected[/green]")
    return selected


def build_config(
    ai_config: AIConfig,
    selected_sources: List[Dict],
) -> Config:
    """Step 6: Assemble the final Config object.

    Args:
        ai_config: AI configuration.
        selected_sources: List of selected source dicts.

    Returns:
        Complete Config object.
    """
    github_sources = []
    rss_sources = []
    reddit_subreddits = []
    reddit_users = []
    telegram_channels = []
    hn_enabled = False

    for src in selected_sources:
        src_type = src.get("type", "")
        cfg = src.get("config", {})

        if src_type == "github_user":
            github_sources.append(GitHubSourceConfig(
                type="user_events",
                username=cfg.get("username", ""),
                enabled=True,
            ))
        elif src_type == "github_repo":
            github_sources.append(GitHubSourceConfig(
                type="repo_releases",
                owner=cfg.get("owner", ""),
                repo=cfg.get("repo", ""),
                enabled=True,
            ))
        elif src_type == "github_trending":
            github_sources.append(GitHubSourceConfig(
                type="trending",
                since=cfg.get("since"),
                language=cfg.get("language"),
                spoken_language=cfg.get("spoken_language"),
                enabled=True,
                category=cfg.get("category", ""),
            ))
        elif src_type == "rss":
            rss_sources.append(RSSSourceConfig(
                name=cfg.get("name", ""),
                url=cfg.get("url", ""),
                enabled=True,
                category=cfg.get("category", ""),
            ))
        elif src_type == "reddit_subreddit":
            reddit_subreddits.append(RedditSubredditConfig(
                subreddit=cfg.get("subreddit", ""),
                sort=cfg.get("sort", "hot"),
                fetch_limit=cfg.get("fetch_limit", 15),
                min_score=cfg.get("min_score", 50),
            ))
        elif src_type == "reddit_user":
            reddit_users.append(RedditUserConfig(
                username=cfg.get("username", ""),
            ))
        elif src_type == "telegram":
            telegram_channels.append(TelegramChannelConfig(
                channel=cfg.get("channel", ""),
                fetch_limit=cfg.get("fetch_limit", 20),
            ))
        elif src_type == "hackernews":
            hn_enabled = True

    reddit_config = RedditConfig(
        enabled=bool(reddit_subreddits or reddit_users),
        subreddits=reddit_subreddits,
        users=reddit_users,
        fetch_comments=10,
    )

    telegram_config = TelegramConfig(
        enabled=bool(telegram_channels),
        channels=telegram_channels,
    )

    sources = SourcesConfig(
        github=github_sources,
        hackernews=HackerNewsConfig(enabled=hn_enabled),
        rss=rss_sources,
        reddit=reddit_config,
        telegram=telegram_config,
    )

    collection = CollectionConfig(time_window_hours=24)

    return Config(
        ai=ai_config,
        sources=sources,
        collection=collection,
        digest=DigestConfig(
            profile_order=["tech-news", "tech-blog", "finance-news"]
        ),
        processing=ProcessingConfig(
            profile_settings={
                "tech-news": ProfileSettingsConfig(threshold=7.0),
                "tech-blog": ProfileSettingsConfig(
                    threshold=4.0, topic_dedup=False
                ),
                "finance-news": ProfileSettingsConfig(threshold=7.0),
                "ai-creator": ProfileSettingsConfig(threshold=7.0),
                "flightsim-news": ProfileSettingsConfig(threshold=7.0),
                "science-news": ProfileSettingsConfig(threshold=7.0),
            }
        ),
    )


def merge_configs(new_config: Config, existing_config: Config) -> Config:
    """Merge new config into existing config, deduplicating sources.

    Rules:
    - ai: use the newly selected provider settings
    - collection / digest: preserve existing values because the wizard does not prompt for them
    - sources: preserve all existing routes and append only new targets

    Args:
        new_config: Newly generated config.
        existing_config: Existing config to merge into.

    Returns:
        Merged Config object.
    """
    merged = existing_config.model_copy(deep=True)
    merged.ai = new_config.ai.model_copy(deep=True)

    target, incoming = merged.sources, new_config.sources
    _append_new(target.github, incoming.github, _gh_key)
    _append_new(target.rss, incoming.rss, lambda feed: str(feed.url))
    reddit_subreddits_added = _append_new(
        target.reddit.subreddits, incoming.reddit.subreddits, lambda sub: sub.subreddit
    )
    reddit_users_added = _append_new(
        target.reddit.users, incoming.reddit.users, lambda user: user.username
    )
    telegram_added = _append_new(
        target.telegram.channels, incoming.telegram.channels, lambda channel: channel.channel
    )
    if incoming.hackernews.enabled:
        target.hackernews.enabled = True
    if (reddit_subreddits_added or reddit_users_added) and incoming.reddit.enabled:
        target.reddit.enabled = True
    if telegram_added and incoming.telegram.enabled:
        target.telegram.enabled = True
    return merged


def _append_new(existing, additions, key) -> bool:
    """Existing targets may intentionally appear under multiple profiles."""
    seen = {key(source) for source in existing}
    added = False
    for source in additions:
        source_key = key(source)
        if source_key not in seen:
            existing.append(source.model_copy(deep=True))
            seen.add(source_key)
            added = True
    return added


def _gh_key(src: GitHubSourceConfig) -> tuple[str | None, ...]:
    """Generate unique key for a GitHub source."""
    if src.type == "user_events":
        return src.type, src.username
    if src.type == "trending":
        return src.type, *src.trending_filters()
    return src.type, src.owner, src.repo


def main():
    """Main entry point for the setup wizard."""
    parser = argparse.ArgumentParser(description="Horizon setup wizard")
    add_data_dir_arguments(parser)
    add_log_level_argument(parser)
    args = parser.parse_args()

    configure_logging(console, level=args.log_level)

    print_banner()

    try:
        load_dotenv()
    except (OSError, UnicodeError) as exc:
        console.print(f"Cannot read .env: {exc}", style="red", markup=False)
        sys.exit(1)
    storage = StorageManager(data_dir=args.data_dir, config_path=args.config)
    try:
        existing = storage.load_config()
    except FileNotFoundError:
        existing = None
    except (ConfigError, OSError, UnicodeError) as exc:
        console.print(f"Cannot read the existing configuration: {exc}", style="red", markup=False)
        console.print(f"Fix or move {storage.config_path}, then run the wizard again.", markup=False)
        sys.exit(1)

    # Step 1: AI configuration
    try:
        ai_config = configure_ai()
    except (RuntimeError, ValueError, OSError) as exc:
        console.print(f"AI configuration failed: {exc}", markup=False)
        sys.exit(1)
    if ai_config is None:
        console.print("[red]Setup cancelled.[/red]")
        sys.exit(0)

    # Step 2: Interest description
    interests = get_interests()

    # Step 3: Preset library matching
    console.print("\n[dim]Fetching preset source library...[/dim]")
    try:
        presets_path = Path(args.data_dir) / "presets.json"
        if not presets_path.exists():
            presets_path = Path("data/presets.json")
        presets = load_presets(presets_path=str(presets_path), prefer_api=True)
        offline = os.environ.get("HORIZON_OFFLINE", "").lower() in ("1", "true", "yes")
        if offline:
            console.print("[dim]Using local presets (offline mode)[/dim]")
        elif presets.get("origin") == "api":
            console.print("[dim]Loaded preset sources from API[/dim]")
        else:
            console.print("[yellow]Could not load presets from the API. Using local presets.[/yellow]")
    except FileNotFoundError:
        console.print("[yellow]Could not fetch presets (offline and no local file).[/yellow]")
        console.print("[yellow]Skipping preset matching.[/yellow]")
        presets = {"domains": []}

    matched_sources = match_sources(interests, presets)
    preset_sources = [src for src, _ in matched_sources]

    if matched_sources:
        console.print(f"[green]Found {len(preset_sources)} matching sources[/green]")
    else:
        console.print("[yellow]No preset sources matched — AI will try to recommend.[/yellow]")

    # Step 4: AI recommendations (optional)
    ai_sources = []
    ai_available = _ai_recommendations_available(ai_config)

    if ai_available:
        if Confirm.ask(
            "\nAsk AI for additional source recommendations?",
            default=True,
            console=console,
        ):
            console.print("[dim]Asking AI for recommendations...[/dim]")
            from ..ai.client import safe_error_detail
            from .ai_recommend import get_ai_recommendations_sync

            try:
                ai_sources = get_ai_recommendations_sync(ai_config, interests, preset_sources)
            except Exception as exc:
                # Recommendations are optional, so setup continues without them.
                console.print(f"[yellow]AI recommendations failed: {safe_error_detail(exc)}[/yellow]")
            else:
                if ai_sources:
                    console.print(f"[green]AI recommended {len(ai_sources)} additional sources[/green]")
                else:
                    console.print("[yellow]AI returned no additional recommendations.[/yellow]")
    else:
        console.print(
            f"\nSkipping AI recommendations ({ai_config.api_key_env} not set)", style="dim", markup=False
        )

    # Step 5: Interactive source selection
    selected = select_sources(preset_sources, ai_sources)

    # Step 6: Build config
    config = build_config(ai_config, selected)

    # Merge with existing config if present
    if existing is not None and Confirm.ask(
        "\nExisting config.json found. Merge new sources into it?",
        default=True,
        console=console,
    ):
        config = merge_configs(config, existing)
        if not selected:
            console.print("[yellow]No sources selected. Keeping the existing HackerNews setting.[/yellow]")
    elif not selected:
        config.sources.hackernews.enabled = True
        console.print("[yellow]No sources selected. Adding HackerNews as default.[/yellow]")

    # Save
    path = storage.save_config(config, backup=True)

    # Summary
    command = ["horizon"]
    if args.data_dir != parser.get_default("data_dir"):
        command += ["--data-dir", args.data_dir]
    if args.config:
        command += ["--config", args.config]
    console.print(Panel(
        Text.assemble(
            (f"✓ Configuration saved to {path}\n\n", "green"),
            f"  AI:      {ai_config.provider.value} / {ai_config.model}\n",
            f"  Sources: {_count_sources(config)} total\n",
            f"  Profile: {config.processing.default_profile}\n\n",
            "Run ", (shlex.join(command), "bold cyan"), " to start aggregating!",
        ),
        title="Setup Complete",
        border_style="green",
    ))


def _count_sources(config: Config) -> int:
    """Count total number of enabled sources."""
    return sum(config.sources.enabled_target_counts().values())
