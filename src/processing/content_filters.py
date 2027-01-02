"""Exclude source items before AI scoring without mutating collected data."""

from collections import Counter

from ..common.keywords import keyword_pattern
from ..common.links import filter_domain
from ..models import ContentFilterConfig, ContentItem, SourceType, profile_route_key


def pinned_profile(item: ContentItem) -> str | None:
    """Candidate lists and automatic routes must wait for the classifier."""
    route = profile_route_key(item.profile)
    return route if isinstance(route, str) and route != "auto" else None


def _author_names(item: ContentItem) -> set[str]:
    """Bluesky, Mastodon, and Twitter items can keep the handle apart from the display name."""
    names = [item.author]
    # Merging can copy metadata from another source, so read only the item's own keys.
    if item.source_type == SourceType.BLUESKY:
        names.append(item.metadata.get("handle"))
    elif item.source_type == SourceType.MASTODON and (acct := item.metadata.get("acct")):
        # The API leaves the domain out for accounts on the queried instance.
        names += [acct, acct if "@" in acct else f"{acct}@{item.metadata.get('instance')}"]
    elif item.source_type == SourceType.TWITTER:
        names.append(item.metadata.get("screen_name"))
    return {name.strip().lstrip("@").casefold() for name in names if isinstance(name, str) and name}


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
                # Probe only complete label suffixes, regardless of the size of the blocklist.
                while host:
                    if host in self.domains:
                        return "domain"
                    host = host.partition(".")[2]
        if self.authors and not self.authors.isdisjoint(_author_names(item)):
            return "author"
        if self.keywords:
            for text in (item.title, item.content or ""):
                folded = text.casefold()
                if any(pattern.search(folded) for pattern in self.keywords):
                    return "keyword"
        return None

    def apply(
        self, items: list[ContentItem], profiles: dict[str, "Exclusions"] | None = None,
    ) -> tuple[list[ContentItem], Counter[str]]:
        """Apply global rules first, then any known profile's rules, before URL merging."""
        reasons: Counter[str] = Counter()
        if not (self.domains or self.authors or self.keywords or profiles):
            return items, reasons
        kept = []
        for item in items:
            reason = self.reason(item)
            if not reason and profiles and (profile := pinned_profile(item)):
                if rules := profiles.get(profile):
                    reason = rules.reason(item)
            if reason:
                reasons[reason] += 1
            else:
                kept.append(item)
        return kept, reasons
