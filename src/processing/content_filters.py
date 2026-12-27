"""Deterministic mute/allowlist filters applied before AI analysis."""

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


def apply_content_filters(
    items: list[ContentItem],
    filters: CollectionFilterConfig,
) -> ContentFilterResult:
    """Drop noisy items by domain, author, or keyword before scoring.

    Exclude rules always win over ``include_keywords``. Input order is preserved.
    An empty filter config is a no-op.
    """
    if not (
        filters.exclude_keywords
        or filters.exclude_domains
        or filters.exclude_authors
        or filters.include_keywords
    ):
        return ContentFilterResult(items=items, dropped_count=0, dropped_by_reason={})

    exclude_keywords = [keyword.casefold() for keyword in filters.exclude_keywords]
    include_keywords = [keyword.casefold() for keyword in filters.include_keywords]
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
            include_keywords=include_keywords,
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
    exclude_keywords: list[str],
    include_keywords: list[str],
) -> str | None:
    if exclude_domains and _item_matches_domain(item, exclude_domains):
        return "domain"
    if exclude_authors and _item_matches_author(item, exclude_authors):
        return "author"
    if exclude_keywords and _item_matches_keywords(item, exclude_keywords):
        return "keyword"
    if include_keywords and not _item_matches_keywords(item, include_keywords):
        return "not_included"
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


def _item_matches_keywords(item: ContentItem, keywords: list[str]) -> bool:
    title = item.title.casefold()
    body = (item.content or "").casefold()
    return any(keyword in title or keyword in body for keyword in keywords)
