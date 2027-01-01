"""Deterministic mute/allowlist filters applied before AI analysis."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..models import CollectionFilterConfig, ContentItem


_METADATA_URL_KEYS = ("external_url", "card_url")
_DROP_REASON_ORDER = ("domain", "author", "keyword", "not_included")


@dataclass
class ContentFilterResult:
    """Items kept after mute/allowlist matching, with drop counts by reason."""

    items: list[ContentItem]
    dropped_count: int
    dropped_by_reason: dict[str, int]


class _KeywordMatcher:
    """Match ASCII keywords at ASCII word edges and other keywords as folded substrings."""

    def __init__(self, keywords: list[str]) -> None:
        self.words = [
            re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)", re.ASCII | re.IGNORECASE)
            for word in keywords if word.isascii()
        ]
        self.substrings = [word.casefold() for word in keywords if not word.isascii()]

    def matches(self, item: ContentItem) -> bool:
        for text in (item.title, item.content or ""):
            if any(pattern.search(text) for pattern in self.words):
                return True
            if self.substrings:
                folded = text.casefold()
                if any(word in folded for word in self.substrings):
                    return True
        return False


def apply_content_filters(
    items: list[ContentItem],
    filters: CollectionFilterConfig,
) -> ContentFilterResult:
    """Apply both stages to items that need no cross-source merging."""
    excluded = apply_exclusions(items, filters)
    if not filters.include_keywords:
        return excluded
    included = apply_inclusions([(item, [item]) for item in excluded.items], filters)
    return ContentFilterResult(
        included.items,
        excluded.dropped_count + included.dropped_count,
        excluded.dropped_by_reason | included.dropped_by_reason,
    )


def apply_exclusions(items: list[ContentItem], filters: CollectionFilterConfig) -> ContentFilterResult:
    """Remove muted source items before cross-source merging."""
    if not (filters.exclude_domains or filters.exclude_authors or filters.exclude_keywords):
        return ContentFilterResult(items, 0, {})
    exclude_keywords = _KeywordMatcher(filters.exclude_keywords)
    exclude_domains = list(filters.exclude_domains)
    exclude_authors = {
        author.strip().lstrip("@").casefold()
        for author in filters.exclude_authors
        if author.strip().lstrip("@")
    }

    kept: list[ContentItem] = []
    dropped_by_reason: dict[str, int] = {}
    for item in items:
        reason = _drop_reason(
            item,
            exclude_domains=exclude_domains,
            exclude_authors=exclude_authors,
            exclude_keywords=exclude_keywords,
        )
        if reason is None:
            kept.append(item)
            continue
        dropped_by_reason[reason] = dropped_by_reason.get(reason, 0) + 1

    ordered_reasons = {
        reason: dropped_by_reason[reason]
        for reason in _DROP_REASON_ORDER
        if reason in dropped_by_reason
    }
    return ContentFilterResult(
        items=kept,
        dropped_count=len(items) - len(kept),
        dropped_by_reason=ordered_reasons,
    )


def _drop_reason(
    item: ContentItem,
    *,
    exclude_domains: list[str],
    exclude_authors: set[str],
    exclude_keywords: _KeywordMatcher,
) -> str | None:
    if exclude_domains and _item_matches_domain(item, exclude_domains):
        return "domain"
    if exclude_authors and _item_matches_author(item, exclude_authors):
        return "author"
    if exclude_keywords.matches(item):
        return "keyword"
    return None


def _item_matches_domain(item: ContentItem, blocked_domains: list[str]) -> bool:
    for host in _item_hosts(item):
        for blocked in blocked_domains:
            if host == blocked or host.endswith("." + blocked):
                return True
    return False


def _item_hosts(item: ContentItem) -> list[str]:
    hosts: list[str] = []
    seen: set[str] = set()
    candidates: list[object] = [str(item.url)]
    for key in _METADATA_URL_KEYS:
        candidates.append(item.metadata.get(key))
    for raw in candidates:
        if not isinstance(raw, str):
            continue
        host = _hostname_from_url(raw)
        if host and host not in seen:
            seen.add(host)
            hosts.append(host)
    return hosts


def _hostname_from_url(url: str) -> str | None:
    text = url.strip()
    if not text:
        return None
    try:
        parsed = urlsplit(text if "://" in text else f"//{text.lstrip('/')}")
        host = parsed.hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:].strip(".")
    return host or None


def _item_matches_author(item: ContentItem, blocked_authors: set[str]) -> bool:
    if item.author is None:
        return False
    author = item.author.strip().lstrip("@").casefold()
    return bool(author) and author in blocked_authors


def apply_inclusions(
    groups: list[tuple[ContentItem, list[ContentItem]]], filters: CollectionFilterConfig
) -> ContentFilterResult:
    """Keep merged stories when any contributing title or body matches the allowlist."""
    if not filters.include_keywords:
        return ContentFilterResult([story for story, _ in groups], 0, {})
    matcher = _KeywordMatcher(filters.include_keywords)
    kept = [story for story, sources in groups if any(matcher.matches(item) for item in sources)]
    dropped = len(groups) - len(kept)
    return ContentFilterResult(kept, dropped, {"not_included": dropped} if dropped else {})
