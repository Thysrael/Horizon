"""Tests for RunSummary stage rollup and warning paths (src/cli/summary.py)."""

from io import StringIO
from datetime import datetime, timezone

import pytest
from rich.console import Console

from src.ai.tokens import get_usage_snapshot, record_usage, reset_usage
from src.cli.summary import RunSummary
from src.models import ContentItem, SourceType
from src.scrapers.collector import FetchReport, SourceFetchOutcome
from src.services.publisher import DeliveryCount, PublishedDigest

ICONS = {"error": "x", "warning": "!", "success": "+"}


def _item(index: int) -> ContentItem:
    return ContentItem(
        id=f"rss:test:{index}",
        source_type=SourceType.RSS,
        title=f"Item {index}",
        url=f"https://example.com/{index}",
        published_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def captured():
    console = Console(record=True, file=StringIO(), width=200)
    summary = RunSummary(console, ICONS)
    return summary, lambda: console.export_text()


@pytest.fixture(autouse=True)
def _clean_usage():
    reset_usage()
    yield
    reset_usage()


def test_collection_counts_outcomes_and_merged_items(captured):
    summary, text = captured
    report = FetchReport(
        [
            SourceFetchOutcome("RSS Feeds", "success", [_item(0), _item(1), _item(2)]),
            SourceFetchOutcome("Hacker News", "success", [_item(3)]),
        ]
    )
    summary.collection(report, merged_count=3)
    summary.finish()
    out = text()
    assert "Collection" in out
    assert "4 fetched, 3 after merging" in out
    assert "completed successfully" in out


def test_collection_without_outcomes_warns(captured):
    summary, text = captured
    summary.collection(FetchReport(), merged_count=0)
    summary.finish()
    out = text()
    assert "No active sources" in out
    assert summary.has_warnings
    assert "completed with warnings" in out


def test_collection_reports_source_errors_as_warning(captured):
    summary, text = captured
    report = FetchReport(
        [
            SourceFetchOutcome("RSS Feeds", "success", [_item(0)]),
            SourceFetchOutcome("Telegram", "partial_failure", error="timeout"),
        ]
    )
    summary.collection(report, merged_count=1)
    summary.finish()
    out = text()
    assert "errors: Telegram" in out
    assert summary.has_warnings
    assert "completed with warnings" in out


def test_collection_without_new_content(captured):
    summary, text = captured
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "empty")])
    summary.collection(report, merged_count=0)
    summary.finish()
    assert "No new content found" in text()


def test_batch_counts_failures_as_warning(captured):
    summary, text = captured
    summary.batch("Analysis", succeeded=3, total=5)
    summary.finish()
    out = text()
    assert "Analysis" in out
    assert "3 succeeded, 2 failed" in out
    assert summary.has_warnings
    assert "completed with warnings" in out


def test_batch_all_succeeded_is_not_a_warning(captured):
    summary, text = captured
    summary.batch("Enrichment", succeeded=4, total=4)
    summary.finish()
    assert summary.has_warnings is False


def test_batch_with_zero_total_is_skipped(captured):
    summary, text = captured
    summary.batch("Analysis", succeeded=0, total=0)
    summary.finish()
    assert "Skipped" in text()
    assert summary.has_warnings is False


def test_publication_warns_when_pages_copy_fails(captured):
    summary, text = captured
    summary.publication([PublishedDigest("en", pages_saved=False)])
    summary.finish()
    out = text()
    assert "Saved locally: EN" in out
    assert "Pages copy failed: EN" in out
    assert summary.has_warnings
    assert "completed with warnings" in out


def test_publication_without_digests_warns(captured):
    summary, text = captured
    summary.publication([])
    summary.finish()
    assert "No output languages configured" in text()


def test_delivery_reports_sent_and_expected(captured):
    summary, text = captured
    summary.publication(
        [
            PublishedDigest(
                "en",
                pages_saved=True,
                deliveries={"Email": DeliveryCount(sent=2, expected=3)},
            )
        ]
    )
    summary.finish()
    out = text()
    assert "Delivery EN" in out
    assert "Email 2/3" in out
    assert summary.has_warnings
    assert "completed with warnings" in out


def test_delivery_complete_is_not_a_warning(captured):
    summary, text = captured
    summary.publication(
        [
            PublishedDigest(
                "en",
                pages_saved=True,
                deliveries={"Email": DeliveryCount(sent=3, expected=3)},
            )
        ]
    )
    summary.finish()
    assert "Email 3/3" in text()
    assert summary.has_warnings is False


def test_delivery_without_recipients_is_skipped(captured):
    summary, text = captured
    summary.publication(
        [
            PublishedDigest(
                "en",
                pages_saved=True,
                deliveries={"Email": DeliveryCount(sent=0, expected=0)},
            )
        ]
    )
    summary.finish()
    assert "Email skipped" in text()


def test_finish_with_error_prints_error_row(captured):
    summary, text = captured
    summary.finish(error=RuntimeError("collection blew up"))
    out = text()
    assert "Error" in out
    assert "collection blew up" in out
    assert "Horizon failed" in out


def test_finish_without_usage_omits_token_rows(captured):
    summary, text = captured
    summary.finish()
    assert "Tokens" not in text()


def test_add_tokens_single_provider_names_it(captured):
    summary, text = captured
    record_usage("openai", input_tokens=120, output_tokens=30)
    summary.finish()
    out = text()
    assert "Tokens" in out
    assert "150 (in: 120, out: 30) via openai" in out


def test_add_tokens_multiple_providers_listed(captured):
    summary, text = captured
    record_usage("openai", input_tokens=120, output_tokens=30)
    record_usage("anthropic", input_tokens=50, output_tokens=10)
    assert len(get_usage_snapshot().per_provider) == 2
    summary.finish()
    out = text()
    assert "Tokens" in out
    assert "210 (in: 170, out: 40)" in out
    assert "  anthropic" in out
    assert "60 (in: 50, out: 10)" in out
    assert "  openai" in out
    assert "150 (in: 120, out: 30)" in out
