"""CLI entry point for Horizon."""

import argparse
import asyncio
import shlex
import sys
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console
from rich.markup import escape

from . import __version__
from .cli.arguments import add_data_dir_arguments, add_log_level_argument
from .cli.icons import get_icons
from .cli.logging import configure_logging
from .models import AIProvider, configured_models
from .orchestrator import HorizonOrchestrator
from .processing.collection_window import collection_hours
from .storage.manager import ConfigError, StorageManager


console = Console(stderr=True)


def print_banner():
    """Print the application banner."""
    banner = r"""
[bold blue]
  _    _            _
 | |  | |          (_)
 | |__| | ___  _ __ _ ___  ___  _ __
 |  __  |/ _ \| '__| |_  / / _ \| '_ \
 | |  | | (_) | |  | |/ / | (_) | | | |
 |_|  |_|\___/|_|  |_/___| \___/|_| |_|
[/bold blue]
[cyan]  AI-Driven Information Aggregation System[/cyan]
    """
    console.print(banner)


def _hours_argument(value: str) -> int:
    """Parse the CLI override. Positivity is checked later, once, with the config value."""
    try:
        return int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from exc


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(description="Horizon - AI-Driven Information Aggregation System")
    parser.add_argument("--version", action="version", version=f"Horizon {__version__}")
    parser.add_argument("--hours", type=_hours_argument, help="Force fetch from last N hours")
    parser.add_argument(
        "-p", "--profile", metavar="ID", help="Run one processing profile and save a local-only briefing",
    )
    parser.add_argument(
        "--include-unrouted", action="store_true",
        help="With --profile, also fetch sources using automatic routing",
    )
    add_data_dir_arguments(parser)
    add_log_level_argument(parser)
    args = parser.parse_args()
    if args.include_unrouted and not args.profile:
        parser.error("--include-unrouted requires --profile")

    configure_logging(console, level=args.log_level)
    print_banner()
    icons = get_icons()

    try:
        # Load environment variables from .env file
        load_dotenv()

        data_dir = Path(args.data_dir)

        # Initialize storage manager
        storage = StorageManager(data_dir=str(data_dir), config_path=args.config)

        # Load configuration
        try:
            config = storage.load_config()
        except FileNotFoundError:
            console.print(
                f"[bold red]{icons['error']} Configuration file not found![/bold red]\n"
            )
            console.print(f"Expected config: [cyan]{escape(str(storage.config_path))}[/cyan]\n")

            example_path = data_dir / "config.example.json"
            if not example_path.exists():
                example_path = Path("data/config.example.json")
            if example_path.exists():
                target_parent = storage.config_path.parent
                if target_parent != Path("."):
                    console.print(
                        f"Create the destination directory:\n"
                        f"  [cyan]mkdir -p {escape(shlex.quote(str(target_parent)))}[/cyan]\n"
                    )
                console.print(
                    f"Copy the example config and edit it:\n"
                    f"  [cyan]cp {escape(shlex.quote(str(example_path)))} "
                    f"{escape(shlex.quote(str(storage.config_path)))}[/cyan]\n"
                )
            if args.config is None and data_dir == Path("data"):
                console.print(
                    "Or run [bold cyan]uv run horizon-wizard[/bold cyan] to launch the interactive setup wizard.\n"
                )
            sys.exit(1)
        except (ConfigError, OSError, UnicodeError) as e:
            console.print(
                f"{icons['error']} Error loading configuration: {e}", style="bold red", markup=False
            )
            sys.exit(1)

        icons = get_icons(config.display.icon_style)
        if any(m.provider == AIProvider.OPENAI_CHATGPT for m in configured_models(config.ai)):
            from .ai.chatgpt_auth import MANAGE_USAGE_URL
            console.print(f"Using ChatGPT plan. Manage usage: {MANAGE_USAGE_URL}")

        # Config value and CLI override meet here. The orchestrator receives the int.
        try:
            window = collection_hours(config.collection.time_window_hours, args.hours)
        except ValueError as exc:
            console.print(f"{icons['error']} {exc}", style="bold red", markup=False)
            sys.exit(2)

        try:
            orchestrator = HorizonOrchestrator(
                config, storage, console=console, profile=args.profile, include_unrouted=args.include_unrouted,
            )
        except ValueError as exc:
            if args.profile is None:
                raise
            parser.error(str(exc))
        asyncio.run(orchestrator.run(force_hours=window))

    except KeyboardInterrupt:
        console.print(f"\n[yellow]{icons['warning']} Interrupted by user[/yellow]")
        sys.exit(130)
    except Exception as e:
        console.print(f"\n{icons['error']} Fatal error: {e}", style="bold red", markup=False)
        console.print_exception()
        sys.exit(1)


if __name__ == "__main__":
    main()
