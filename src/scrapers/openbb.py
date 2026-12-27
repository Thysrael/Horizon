"""OpenBB Platform scraper.

Pulls company news (and optionally filings) from the OpenBB SDK and maps
them into ContentItem instances so the rest of the Horizon pipeline
(deduplication, AI scoring, enrichment, summarization) treats them the
same way as RSS or Hacker News items.

The `openbb` package is declared as an optional dependency in
pyproject.toml. If it is not installed the scraper reports a source failure;
other sources can still contribute to the digest.

Design notes:

* One ``news.company()`` call per watchlist. Grouping tickers by provider
  keeps request counts low (the OpenBB multi-symbol form does the
  fan-out internally for providers that support it).
* Filings fetches are optional and off by default; SEC filings are free
  but noisy for non-investors.
* ``obb`` is synchronous, so we wrap calls in ``asyncio.to_thread`` to
  keep the orchestrator's event loop responsive.
* Provider credentials (FMP/Benzinga/Polygon/Intrinio/...) are read by
  the OpenBB SDK from its own settings/environment and are not passed
  through Horizon.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, time, timezone
from typing import Any, Iterable, List, Optional

import httpx
from pydantic import ValidationError

from .base import BaseScraper, FetchResult
from ..models import ContentItem, OpenBBConfig, OpenBBWatchlist, SourceType, profile_route_key

logger = logging.getLogger(__name__)


class OpenBBScraper(BaseScraper):
    """Scraper backed by the OpenBB Platform Python SDK."""

    SOURCE_TYPE = SourceType.OPENBB

    def __init__(self, config: OpenBBConfig, http_client: httpx.AsyncClient):
        """Initialize the scraper.

        Args:
            config: OpenBB source configuration.
            http_client: Shared httpx client (unused here; kept for the
                BaseScraper contract).
        """
        super().__init__({"openbb": config}, http_client)
        self.openbb_config = config
        self._obb = self._try_import_obb()

    @staticmethod
    def _try_import_obb() -> Optional[Any]:
        """Try to import the OpenBB App, returning None if not installed.

        Importing ``openbb`` is expensive (loads every registered
        extension), so we do it once at construction time. If the user
        did not install the ``openbb`` optional extra, fetch() reports the
        missing dependency in its result.
        """
        try:
            from openbb import obb
            return obb
        except ImportError:
            logger.warning(
                "OpenBB source is enabled but the 'openbb' package is not "
                "installed. Install it with: "
                "uv pip install --only-binary=:all: openbb"
            )
            return None

    async def fetch(self, since: datetime) -> FetchResult:
        """Fetch items from all enabled OpenBB watchlists.

        Args:
            since: Only return items published strictly after this time.

        Returns:
            Deduplicated items and per-watchlist failures.
        """
        result = FetchResult()
        if not self.openbb_config.enabled:
            return result
        if not self._obb:
            result.fail("openbb", ImportError("Install the openbb extra to enable this source"))
            return result

        since_utc = self._ensure_utc(since)
        seen_urls: set[tuple[str, object]] = set()
        for watchlist in self.openbb_config.watchlists:
            if not watchlist.enabled or not watchlist.symbols:
                continue
            await result.collect(watchlist.name, self._fetch_watchlist(watchlist, since_utc))
            if self.openbb_config.fetch_filings:
                # The filings endpoint takes one symbol. Keep failures independent
                # so a missing ticker cannot discard news or another ticker's filings.
                for symbol in self._parse_symbols(watchlist.symbols):
                    await result.collect(
                        f"{watchlist.name}/filings/{symbol}",
                        self._fetch_filings(watchlist, symbol, since_utc),
                    )
        unique = []
        for item in result.items:
            url_key = (str(item.url), profile_route_key(item.profile))
            if url_key not in seen_urls:
                seen_urls.add(url_key)
                unique.append(item)
        result.items = unique
        return result

    async def _fetch_watchlist(
        self,
        watchlist: OpenBBWatchlist,
        since_utc: datetime,
    ) -> List[ContentItem]:
        """Fetch news for one watchlist via ``obb.news.company()``."""
        symbols_param = ",".join(watchlist.symbols)
        response = await asyncio.to_thread(
            self._obb.news.company,
            symbol=symbols_param,
            limit=watchlist.fetch_limit,
            provider=watchlist.provider,
        )
        results = getattr(response, "results", None) or []
        items: List[ContentItem] = []
        for raw in results:
            item = self._raw_to_item(raw, watchlist, since_utc)
            if item is not None:
                items.append(item)
        return items

    async def _fetch_filings(
        self, watchlist: OpenBBWatchlist, symbol: str, since_utc: datetime
    ) -> List[ContentItem]:
        provider = self.openbb_config.filings_provider
        response = await asyncio.to_thread(
            self._obb.equity.fundamental.filings,
            symbol=symbol,
            provider=provider,
            limit=watchlist.fetch_limit,
        )
        items = []
        for row in getattr(response, "results", None) or []:
            url = self._coerce_url(getattr(row, "report_url", None))
            published = self._filing_time(getattr(row, "filing_date", None), since_utc)
            if not url or published is None:
                continue
            form = getattr(row, "report_type", None) or "filing"
            metadata = {"watchlist": watchlist.name, "provider": provider, "symbols": [symbol]}
            if watchlist.category is not None:
                metadata["category"] = watchlist.category
            try:
                items.append(ContentItem(
                    id=self._generate_id("openbb", "filing", self._derive_native_id(url, published)),
                    source_type=self.SOURCE_TYPE,
                    title=f"{symbol} {form} ({published.date()})",
                    url=url,
                    content=self._filing_content(row),
                    author=symbol,
                    published_at=published,
                    profile=watchlist.profile,
                    metadata=metadata,
                ))
            except ValidationError as exc:
                logger.warning("Skipping invalid OpenBB filing %s: %s", url, exc)
        return items

    @classmethod
    def _filing_time(cls, filed: Any, since: datetime) -> Optional[datetime]:
        """Keep overlapping filing days; midnight is for display and stable IDs only."""
        if isinstance(filed, str):
            try:
                filed = date.fromisoformat(filed)
            except ValueError:
                pass  # May be a full timestamp.
        if isinstance(filed, date) and not isinstance(filed, datetime):
            if filed < since.date():
                return None
            return datetime.combine(filed, time.min, tzinfo=timezone.utc)
        published = cls._coerce_datetime(filed)
        return published if published and published > since else None

    @staticmethod
    def _filing_content(row: Any) -> Optional[str]:
        parts = []
        if description := getattr(row, "primary_doc_description", None):
            parts.append(str(description))
        # The fiscal period end is context, not the publication date.
        if period := getattr(row, "report_date", None):
            parts.append(f"Reporting period end: {period}")
        if items := getattr(row, "items", None):
            parts.append(f"Filing items: {items}")
        return "\n".join(parts) or None

    def _raw_to_item(
        self,
        raw: Any,
        watchlist: OpenBBWatchlist,
        since_utc: datetime,
    ) -> Optional[ContentItem]:
        """Map one OpenBB news record into a ContentItem.

        Returns None when the record is too old, has no URL, or fails
        validation. OpenBB returns Pydantic models, so we read attributes
        directly and defensively.
        """
        url = self._coerce_url(getattr(raw, "url", None))
        if not url:
            return None

        published = self._coerce_datetime(getattr(raw, "date", None))
        if published is None or published <= since_utc:
            return None

        title = getattr(raw, "title", None)
        if not isinstance(title, str) or not title.strip():
            return None
        title = title.strip()

        body = getattr(raw, "body", None) or getattr(raw, "excerpt", None)
        author = getattr(raw, "author", None)
        raw_symbols = getattr(raw, "symbols", None) or ""
        symbols = self._parse_symbols(raw_symbols) or list(watchlist.symbols)

        native_id = self._derive_native_id(url, published)
        meta = {
            "watchlist": watchlist.name,
            "provider": watchlist.provider,
            "symbols": symbols,
            "category": watchlist.category,
        }

        try:
            return ContentItem(
                id=self._generate_id("openbb", "news", native_id),
                source_type=self.SOURCE_TYPE,
                title=title,
                url=url,
                content=body,
                author=author or (symbols[0] if symbols else None),
                published_at=published,
                profile=watchlist.profile,
                metadata={k: v for k, v in meta.items() if v is not None},
            )
        except ValidationError as exc:
            logger.warning("Skipping invalid OpenBB article %s: %s", url, exc)
            return None

    @staticmethod
    def _ensure_utc(moment: datetime) -> datetime:
        if moment.tzinfo is None:
            return moment.replace(tzinfo=timezone.utc)
        return moment.astimezone(timezone.utc)

    @staticmethod
    def _coerce_datetime(value: Any) -> Optional[datetime]:
        """Normalize whatever OpenBB returns for `date` into aware UTC."""
        if value is None:
            return None
        if isinstance(value, datetime):
            dt = value
        elif isinstance(value, str):
            try:
                dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
        else:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    @staticmethod
    def _coerce_url(value: Any) -> Optional[str]:
        if not value:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _parse_symbols(raw_symbols: Any) -> List[str]:
        if isinstance(raw_symbols, str):
            parts: Iterable[str] = raw_symbols.split(",")
        elif isinstance(raw_symbols, (list, tuple, set)):
            parts = raw_symbols
        else:
            return []
        cleaned = [str(p).strip().upper() for p in parts if str(p).strip()]
        seen: set[str] = set()
        unique: List[str] = []
        for sym in cleaned:
            if sym in seen:
                continue
            seen.add(sym)
            unique.append(sym)
        return unique

    @staticmethod
    def _derive_native_id(url: str, published: datetime) -> str:
        """Build a stable id from url + timestamp to survive URL mirrors."""
        return f"{published.strftime('%Y%m%dT%H%M%S')}::{url}"
