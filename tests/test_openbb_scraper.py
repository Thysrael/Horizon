"""Tests for the OpenBB scraper.

The tests do not require the ``openbb`` package to be installed. We
verify that:

* The scraper short-circuits to [] when the SDK is missing or disabled.
* It correctly maps OpenBB news records into ContentItems.
* It filters out items older than ``since`` and drops duplicates across
  watchlists by URL.
* Malformed OpenBB rows (missing url/date/title) are skipped instead of
  crashing the run.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest

from src.models import OpenBBConfig, OpenBBWatchlist, SourceType
from src.scrapers.openbb import OpenBBScraper


def _cfg(**overrides) -> OpenBBConfig:
    base = {
        "enabled": True,
        "watchlists": [
            OpenBBWatchlist(
                name="megacaps",
                symbols=["AAPL", "NVDA"],
                provider="yfinance",
                fetch_limit=5,
                profile="openbb-profile",
            )
        ],
    }
    base.update(overrides)
    return OpenBBConfig(**base)


def _make_scraper(config: OpenBBConfig, obb: object) -> OpenBBScraper:
    client = httpx.AsyncClient()
    scraper = OpenBBScraper(config, client)
    scraper._obb = obb
    return scraper


_SENTINEL = object()


def _news_row(
    *,
    title: str = "NVDA earnings beat",
    url: str = "https://example.com/nvda-earnings",
    date: object = _SENTINEL,
    author: str | None = "Reporter",
    body: str | None = "Body",
    symbols: object = "NVDA",
) -> SimpleNamespace:
    if date is _SENTINEL:
        date = datetime.now(timezone.utc)
    return SimpleNamespace(
        title=title,
        url=url,
        date=date,
        author=author,
        body=body,
        excerpt=None,
        symbols=symbols,
    )


class TestFetchGuards:
    def test_reports_failure_when_obb_not_installed(self):
        scraper = _make_scraper(_cfg(), obb=None)
        since = datetime.now(timezone.utc) - timedelta(days=1)
        result = asyncio.run(scraper.fetch(since))
        assert result.items == []
        assert result.status == "failure"
        assert "openbb" in result.failures

    def test_returns_empty_when_disabled(self):
        obb = MagicMock()
        scraper = _make_scraper(_cfg(enabled=False), obb=obb)
        since = datetime.now(timezone.utc) - timedelta(days=1)
        assert asyncio.run(scraper.fetch(since)).items == []
        obb.news.company.assert_not_called()

    def test_skips_disabled_watchlist(self):
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(results=[])
        cfg = OpenBBConfig(
            enabled=True,
            watchlists=[
                OpenBBWatchlist(name="off", symbols=["AAPL"], enabled=False),
            ],
        )
        scraper = _make_scraper(cfg, obb=obb)
        since = datetime.now(timezone.utc) - timedelta(days=1)
        assert asyncio.run(scraper.fetch(since)).items == []
        obb.news.company.assert_not_called()

    def test_skips_watchlist_with_no_symbols(self):
        obb = MagicMock()
        cfg = OpenBBConfig(
            enabled=True,
            watchlists=[OpenBBWatchlist(name="empty", symbols=[])],
        )
        scraper = _make_scraper(cfg, obb=obb)
        since = datetime.now(timezone.utc) - timedelta(days=1)
        assert asyncio.run(scraper.fetch(since)).items == []
        obb.news.company.assert_not_called()


class TestMapping:
    def test_maps_single_news_row_into_content_item(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[_news_row(date=now, symbols="NVDA,AAPL")]
        )
        scraper = _make_scraper(_cfg(), obb=obb)
        since = now - timedelta(hours=1)

        result = asyncio.run(scraper.fetch(since)).items

        assert len(result) == 1
        item = result[0]
        assert item.source_type == SourceType.OPENBB
        assert item.title == "NVDA earnings beat"
        assert item.content == "Body"
        assert item.metadata["watchlist"] == "megacaps"
        assert item.metadata["provider"] == "yfinance"
        assert item.metadata["symbols"] == ["NVDA", "AAPL"]
        assert item.id.startswith("openbb:news:")
        assert item.profile == "openbb-profile"

    def test_passes_comma_joined_symbols_to_openbb(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(results=[])
        scraper = _make_scraper(_cfg(), obb=obb)

        asyncio.run(scraper.fetch(now - timedelta(hours=1)))

        call_kwargs = obb.news.company.call_args.kwargs
        assert call_kwargs["symbol"] == "AAPL,NVDA"
        assert call_kwargs["provider"] == "yfinance"
        assert call_kwargs["limit"] == 5

    def test_cleans_watchlist_symbols_before_news_request(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(results=[])
        cfg = _cfg(watchlists=[
            OpenBBWatchlist(
                name="messy",
                symbols=["AAPL ", " nvda", "AAPL"],
                provider="yfinance",
            ),
        ])
        scraper = _make_scraper(cfg, obb=obb)

        asyncio.run(scraper.fetch(now - timedelta(hours=1)))

        assert obb.news.company.call_args.kwargs["symbol"] == "AAPL,NVDA"

    def test_falls_back_to_watchlist_symbols_when_row_has_none(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[_news_row(date=now, symbols="")]
        )
        scraper = _make_scraper(_cfg(), obb=obb)
        result = asyncio.run(scraper.fetch(now - timedelta(hours=1))).items
        assert result[0].metadata["symbols"] == ["AAPL", "NVDA"]

    def test_parses_iso_string_date(self):
        now = datetime.now(timezone.utc)
        iso = now.isoformat().replace("+00:00", "Z")
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[_news_row(date=iso)]
        )
        scraper = _make_scraper(_cfg(), obb=obb)
        result = asyncio.run(scraper.fetch(now - timedelta(hours=1))).items
        assert len(result) == 1
        assert result[0].published_at.tzinfo is not None


class TestFiltering:
    def test_drops_items_older_than_since(self):
        now = datetime.now(timezone.utc)
        old = now - timedelta(days=3)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[_news_row(date=old)]
        )
        scraper = _make_scraper(_cfg(), obb=obb)
        result = asyncio.run(scraper.fetch(now - timedelta(hours=1))).items
        assert result == []

    def test_deduplicates_across_watchlists_by_url(self):
        now = datetime.now(timezone.utc)
        shared_url = "https://finance.yahoo.com/articles/abc"
        cfg = OpenBBConfig(
            enabled=True,
            watchlists=[
                OpenBBWatchlist(name="wl1", symbols=["AAPL"]),
                OpenBBWatchlist(name="wl2", symbols=["MSFT"]),
            ],
        )
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[_news_row(url=shared_url, date=now)]
        )
        scraper = _make_scraper(cfg, obb=obb)
        result = asyncio.run(scraper.fetch(now - timedelta(hours=1))).items
        assert len(result) == 1
        assert result[0].metadata["watchlist"] == "wl1"
        assert obb.news.company.call_count == 2

    def test_handles_empty_results(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(results=[])
        scraper = _make_scraper(_cfg(), obb=obb)
        assert asyncio.run(scraper.fetch(now - timedelta(hours=1))).items == []


class TestResilience:
    def test_malformed_row_missing_url_is_skipped(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[
                _news_row(url="", date=now),
                _news_row(date=now),
            ]
        )
        scraper = _make_scraper(_cfg(), obb=obb)
        result = asyncio.run(scraper.fetch(now - timedelta(hours=1))).items
        assert len(result) == 1

    def test_malformed_row_missing_title_is_skipped(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[_news_row(title="", date=now)]
        )
        scraper = _make_scraper(_cfg(), obb=obb)
        assert asyncio.run(scraper.fetch(now - timedelta(hours=1))).items == []

    def test_malformed_row_missing_date_is_skipped(self):
        now = datetime.now(timezone.utc)
        obb = MagicMock()
        obb.news.company.return_value = SimpleNamespace(
            results=[_news_row(date=None)]
        )
        scraper = _make_scraper(_cfg(), obb=obb)
        assert asyncio.run(scraper.fetch(now - timedelta(hours=1))).items == []

    def test_watchlist_exception_does_not_block_others(self):
        now = datetime.now(timezone.utc)
        cfg = OpenBBConfig(
            enabled=True,
            watchlists=[
                OpenBBWatchlist(name="boom", symbols=["AAPL"]),
                OpenBBWatchlist(name="ok", symbols=["MSFT"]),
            ],
        )
        obb = MagicMock()
        obb.news.company.side_effect = [
            RuntimeError("upstream 500"),
            SimpleNamespace(results=[_news_row(date=now)]),
        ]
        scraper = _make_scraper(cfg, obb=obb)
        result = asyncio.run(scraper.fetch(now - timedelta(hours=1)))
        assert len(result.items) == 1
        assert result.items[0].metadata["watchlist"] == "ok"
        assert result.status == "partial_failure"
        assert set(result.failures) == {"boom"}


class TestStatic:
    @pytest.mark.parametrize("value,expected", [
        ("AAPL,MSFT", ["AAPL", "MSFT"]),
        ("aapl, aapl ,msft", ["AAPL", "MSFT"]),
        (["AAPL", "MSFT"], ["AAPL", "MSFT"]),
        (None, []),
        ("", []),
        (12345, []),
    ])
    def test_parse_symbols(self, value, expected):
        assert OpenBBScraper._parse_symbols(value) == expected

    def test_coerce_url_handles_bogus(self):
        assert OpenBBScraper._coerce_url(None) is None
        assert OpenBBScraper._coerce_url("  ") is None
        assert OpenBBScraper._coerce_url("http://x") == "http://x"


@pytest.mark.parametrize("first,second,expected", [
    ("markets", "technology", 2),
    (["markets", "technology"], ["technology", "markets"], 2),
    (" markets ", "markets", 1),
    (None, "auto", 1),
])
def test_same_url_preserves_distinct_watchlist_profile_routes(first, second, expected):
    obb = MagicMock()
    obb.news.company.return_value = SimpleNamespace(results=[_news_row()])
    config = _cfg(watchlists=[
        OpenBBWatchlist(name="first", symbols=["NVDA"], profile=first),
        OpenBBWatchlist(name="second", symbols=["NVDA"], profile=second),
    ])
    scraper = _make_scraper(config, obb)
    result = asyncio.run(scraper.fetch(datetime.now(timezone.utc) - timedelta(days=1)))
    assert len(result.items) == expected


@pytest.mark.parametrize("invalid_field", ["url", "body", "author", "title"])
@pytest.mark.parametrize("invalid_first", [True, False])
def test_fetch_skips_invalid_row_without_losing_valid_news(
    invalid_field: str, invalid_first: bool
) -> None:
    valid = _news_row()
    invalid = _news_row(url="https://example.com/invalid")
    setattr(invalid, invalid_field, 123)
    if invalid_field == "url":
        invalid.url = "not a URL"
    obb = MagicMock()
    rows = [invalid, valid] if invalid_first else [valid, invalid]
    obb.news.company.return_value = SimpleNamespace(results=rows)
    scraper = _make_scraper(_cfg(), obb)
    try:
        result = asyncio.run(scraper.fetch(datetime.now(timezone.utc) - timedelta(days=1)))
        assert result.status == "success"
        assert len(result.items) == 1
        assert result.items[0].title == valid.title
    finally:
        asyncio.run(scraper.client.aclose())


def _filing(**overrides):
    return SimpleNamespace(**{
        "filing_date": date(2026, 8, 5),
        "report_type": "10-Q",
        "report_url": "https://example.com/q2",
        **overrides,
    })


def _fetch(obb, **settings):
    scraper = _make_scraper(_cfg(**settings), obb)
    try:
        return asyncio.run(scraper.fetch(datetime(2026, 8, 4, 12, tzinfo=timezone.utc)))
    finally:
        asyncio.run(scraper.client.aclose())


def test_filings_are_opt_in():
    obb = MagicMock()
    obb.news.company.return_value.results = []
    result = _fetch(obb)
    assert result.status == "empty"
    obb.equity.fundamental.filings.assert_not_called()


def test_filings_keep_watchlist_route_and_use_filing_date():
    obb = MagicMock()
    obb.news.company.return_value.results = []
    filings = obb.equity.fundamental.filings
    filings.return_value.results = [
        _filing(report_url="not a URL"),
        _filing(filing_date=date(2026, 8, 3), report_url="https://example.com/old"),
        _filing(filing_date="2026-08-04T00:00:00Z", report_url="https://example.com/early"),
        _filing(filing_date=date(2026, 8, 4), report_date=date(2026, 6, 30),
                primary_doc_description="Quarterly report"),
    ]
    result = _fetch(obb, fetch_filings=True)
    assert result.status == "success"
    assert [call.kwargs["symbol"] for call in filings.call_args_list] == ["AAPL", "NVDA"]
    assert all(call.kwargs["provider"] == "sec" for call in filings.call_args_list)
    item, = result.items  # Same URL and route from both symbols.
    assert item.published_at == datetime(2026, 8, 4, tzinfo=timezone.utc)
    assert item.content == "Quarterly report\nReporting period end: 2026-06-30"
    assert "10-Q" in item.title and "AAPL" in item.title
    assert item.metadata["symbols"] == ["AAPL"]
    assert item.metadata["provider"] == "sec"
    assert item.profile == "openbb-profile"


def test_filings_failure_preserves_news_and_other_symbols():
    obb = MagicMock()
    obb.news.company.return_value.results = [_news_row(date="2026-08-05")]
    filings = obb.equity.fundamental.filings
    filings.side_effect = [RuntimeError("filings unavailable"), SimpleNamespace(results=[_filing()])]
    result = _fetch(obb, fetch_filings=True, filings_provider="fmp")
    assert result.status == "partial_failure"
    assert "AAPL" in next(iter(result.failures))
    assert len(result.items) == 2
    assert result.items[1].metadata["symbols"] == ["NVDA"]
    assert filings.call_args.kwargs["provider"] == "fmp"


def test_news_failure_preserves_filings():
    obb = MagicMock()
    obb.news.company.side_effect = RuntimeError("news unavailable")
    obb.equity.fundamental.filings.return_value.results = [
        _filing(filing_date="2026-08-04", report_type="8-K", items="2.02,9.01")
    ]
    result = _fetch(obb, fetch_filings=True)
    assert result.status == "partial_failure"
    assert "megacaps" in result.failures
    item, = result.items
    assert item.content == "Filing items: 2.02,9.01"
