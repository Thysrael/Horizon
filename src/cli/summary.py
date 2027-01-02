"""End-of-run feedback for the Horizon CLI."""

from time import monotonic
from typing import TYPE_CHECKING

from rich.console import Console
from rich.table import Table
from rich.text import Text

from ..ai.tokens import get_usage_snapshot

if TYPE_CHECKING:
    from ..scrapers.collector import FetchReport
    from ..services.publisher import PublishedDigest


class RunSummary:
    """Keep only the rows for stages reached during this run."""

    def __init__(self, console: Console, icons: dict[str, str]):
        self.console = console
        self.icons = icons
        self.started = monotonic()
        self.rows = Table.grid(padding=(0, 2))
        self.rows.add_column(no_wrap=True, style="bold")
        self.rows.add_column()
        self.has_warnings = False

    def add(self, stage: str, detail: str, *, warning: bool = False) -> None:
        self.rows.add_row(Text(stage), Text(detail, style="yellow" if warning else ""))
        self.has_warnings |= warning

    def collection(self, report: "FetchReport", merged_count: int) -> None:
        if not report.outcomes:
            self.add("Collection", "No active sources", warning=True)
            return
        errors = report.sources_with_errors
        detail = f"{report.total_fetched:,} fetched, {merged_count:,} after merging"
        if not report.total_fetched and not errors:
            detail = "No new content found"
        if errors:
            detail += f"; errors: {', '.join(errors)}"
        self.add("Collection", detail, warning=bool(errors))

    def batch(self, stage: str, succeeded: int, total: int, *, partial: int = 0) -> None:
        failed = total - succeeded - partial
        middle = f"{partial:,} partial, " if partial else ""
        detail = f"{succeeded:,} succeeded, {middle}{failed:,} failed" if total else "Skipped"
        self.add(stage, detail, warning=succeeded < total)

    def publication(self, digests: list["PublishedDigest"]) -> None:
        if not digests:
            self.add("Publication", "No output languages configured", warning=True)
            return
        detail = "Saved locally: " + ", ".join(d.language.upper() for d in digests)
        missing = [d.language.upper() for d in digests if d.pages_saved is False]
        if missing:
            detail += f"; Pages copy failed: {', '.join(missing)}"
        self.add("Publication", detail, warning=bool(missing))

        for digest in digests:
            if not digest.deliveries:
                continue
            results = []
            incomplete = False
            for channel, count in digest.deliveries.items():
                if count is None:
                    status = "failed"
                    incomplete = True
                else:
                    status = f"{count.sent}/{count.expected}" if count.expected else "skipped"
                    incomplete |= count.sent < count.expected
                results.append(f"{channel} {status}")
            self.add(f"Delivery {digest.language.upper()}", ", ".join(results), warning=incomplete)

    def finish(self, error: Exception | None = None) -> None:
        elapsed = monotonic() - self.started
        if error is not None:
            icon, color, status = "error", "red", "failed"
            self.rows.add_row("Error", Text(str(error), style="red"))
        elif self.has_warnings:
            icon, color, status = "warning", "yellow", "completed with warnings"
        else:
            icon, color, status = "success", "green", "completed successfully"

        self._add_tokens()
        self.console.print(f"\n{self.icons[icon]} Horizon {status} ({elapsed:.1f}s)", style=f"bold {color}")
        self.console.print(self.rows)

    def _add_tokens(self) -> None:
        usage = get_usage_snapshot()
        if not usage.total_tokens:
            return
        totals = f"{usage.total_tokens:,} (in: {usage.total_input_tokens:,}, out: {usage.total_output_tokens:,})"
        if len(usage.per_provider) == 1:
            self.add("Tokens", f"{totals} via {next(iter(usage.per_provider))}")
            return
        self.add("Tokens", totals)
        for provider, counts in sorted(usage.per_provider.items()):
            self.add(f"  {provider}", f"{counts.total:,} (in: {counts.input_tokens:,}, out: {counts.output_tokens:,})")
