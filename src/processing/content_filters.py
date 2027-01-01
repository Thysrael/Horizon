"""Exclude source items before AI scoring without mutating collected data."""

import re
from collections import Counter

from ..common.links import filter_domain
from ..models import ContentFilterConfig, ContentItem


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


class Exclusions:
    """Compiled rules for one filter configuration."""

    def __init__(self, config: ContentFilterConfig):
        self.domains = set(config.exclude_domains)
        self.authors = {name.lstrip("@").casefold() for name in config.exclude_authors}
        self.keywords = _KeywordMatcher(config.exclude_keywords) if config.exclude_keywords else None

    def reason(self, item: ContentItem) -> str | None:
        if self.domains:
            for url in (str(item.url), item.metadata.get("external_url"), item.metadata.get("card_url")):
                host = filter_domain(url)
                if host and any(host == domain or host.endswith("." + domain) for domain in self.domains):
                    return "domain"
        if item.author and item.author.strip().lstrip("@").casefold() in self.authors:
            return "author"
        if self.keywords and self.keywords.matches(item):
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
