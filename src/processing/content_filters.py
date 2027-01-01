"""Exclude source items before AI scoring without mutating collected data."""

from collections import Counter

from ..common.keywords import keyword_pattern
from ..common.links import filter_domain
from ..models import ContentFilterConfig, ContentItem


class Exclusions:
    """Compiled rules for one filter configuration."""

    def __init__(self, config: ContentFilterConfig):
        self.domains = set(config.exclude_domains)
        self.authors = {name.lstrip("@").casefold() for name in config.exclude_authors}
        self.keywords = [keyword_pattern(term) for term in config.exclude_keywords]

    def reason(self, item: ContentItem) -> str | None:
        if self.domains:
            for url in (str(item.url), item.metadata.get("external_url"), item.metadata.get("card_url")):
                host = filter_domain(url)
                if host and any(host == domain or host.endswith("." + domain) for domain in self.domains):
                    return "domain"
        if item.author and item.author.strip().lstrip("@").casefold() in self.authors:
            return "author"
        if self.keywords:
            for text in (item.title, item.content or ""):
                folded = text.casefold()
                if any(pattern.search(folded) for pattern in self.keywords):
                    return "keyword"
        return None

    def apply(self, items: list[ContentItem]) -> tuple[list[ContentItem], Counter[str]]:
        reasons: Counter[str] = Counter()
        if not (self.domains or self.authors or self.keywords):
            return items, reasons
        kept = []
        for item in items:
            if reason := self.reason(item):
                reasons[reason] += 1
            else:
                kept.append(item)
        return kept, reasons
