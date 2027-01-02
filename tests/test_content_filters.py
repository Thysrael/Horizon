from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from io import StringIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError
from rich.console import Console

from src.models import CollectionConfig, Config, ContentFilterConfig, ContentItem, SourceType, TwitterConfig
from src.orchestrator import HorizonOrchestrator
from src.processing.content_filters import Exclusions
from src.scrapers.collector import FetchReport, SourceFetchOutcome
from src.scrapers.twitter import TwitterScraper

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_item(item_id="one", *, title="A post", url="https://example.com/post", content="Post body", **kwargs):
    return ContentItem(
        id=item_id, source_type=SourceType.RSS, title=title, url=url,
        content=content, published_at=NOW, **kwargs,
    )


def test_filters_default_to_off():
    items = [make_item()]
    for config in (CollectionConfig(time_window_hours=36), CollectionConfig(filters={})):
        kept, reasons = Exclusions(config.filters).apply(items)
        assert kept is items and not reasons


@pytest.mark.parametrize(("keyword", "text", "matches"), [
    ("ai", "said", False),
    ("ai", "email", False),
    ("ai", "AI", True),
    ("ai", "AI-powered", True),
    ("ai", "学AI技術", True),
    ("ai", "あAIい", True),
    ("ai", "AI_tools", False),
    ("gpt", "GPT4", False),
    ("api", "APIs", False),
    ("模型", "大模型进展", True),
    ("c++", "using C++.", True),
    ("c++", "abc++", False),
    (".net", "(.NET)", True),
    (".net", ".network", False),
    ("machine learning", "機械Machine Learning!", True),
    ("machine learning", "machine learnings", False),
    ("straße", "HauptSTRASSEn", True),
])
def test_keyword_matching(keyword, text, matches):
    rules = Exclusions(ContentFilterConfig(exclude_keywords=[keyword]))
    assert rules.reason(make_item(content=text)) == ("keyword" if matches else None)


def test_filters_preserve_order_and_count_each_exclusion_once():
    rules = Exclusions(ContentFilterConfig(exclude_authors=[" @alice "], exclude_keywords=[" spam "]))
    first, last = make_item(title="sp", content="am"), make_item(author="bob")
    kept, reasons = rules.apply([
        make_item(author="Alice", title="spam"), first, make_item(author="@ALICE"),
        make_item(title="SPAM"), make_item(content="Contains Spam"), last,
    ])
    assert kept == [first, last]
    assert reasons == {"author": 2, "keyword": 2}


@pytest.mark.parametrize(("source", "metadata", "muted", "matches"), [
    ("bluesky", {"handle": "alice.example.com"}, "@Alice.example.com", True),
    ("bluesky", {"handle": "alice.example.com"}, "Alice Doe", True),
    ("bluesky", {"handle": "alice.example.com"}, "example.com", False),
    ("mastodon", {"acct": "alice", "instance": "mastodon.social"}, "@alice", True),
    ("mastodon", {"acct": "alice", "instance": "mastodon.social"}, "@alice@mastodon.social", True),
    ("mastodon", {"acct": "alice@fosstodon.org", "instance": "mastodon.social"}, "alice@fosstodon.org", True),
    ("mastodon", {"acct": "alice@fosstodon.org", "instance": "mastodon.social"}, "@alice@mastodon.social", False),
    ("twitter", {"screen_name": "alice_dev"}, "@Alice_Dev", True),
    ("twitter", {"screen_name": "@alice_dev"}, "alice_dev", True),
    ("twitter", {"screen_name": "alice_dev"}, "Alice Doe", True),
    ("twitter", {"screen_name": "alice_dev"}, "@bob", False),
    ("twitter", {"screen_name": 123}, "@alice_dev", False),
    # Merging copies missing metadata from the other posts about the same link.
    ("rss", {"handle": "alice.example.com", "acct": "alice", "screen_name": "alice"}, "@alice", False),
])
def test_author_matches_the_display_name_or_the_handle(source, metadata, muted, matches):
    item = make_item(author="Alice Doe", metadata=metadata)
    item.source_type = SourceType(source)
    rules = Exclusions(ContentFilterConfig(exclude_authors=[muted]))
    assert rules.reason(item) == ("author" if matches else None)


def test_twitter_apify_tweet_matches_exclude_authors_by_screen_name():
    scraper = TwitterScraper(TwitterConfig(enabled=True, users=["karpathy"]), http_client=None)
    item = scraper._parse_item(
        {
            "id_str": "123456",
            "created_at": "Thu Jan 01 12:00:00 +0000 2026",
            "full_text": "New post on LLMs",
            "user": {"screen_name": "karpathy", "name": "Andrej Karpathy"},
        },
        since=NOW,
    )
    assert item is not None
    assert item.author == "Andrej Karpathy"
    assert Exclusions(ContentFilterConfig(exclude_authors=["@karpathy"])).reason(item) == "author"
    assert Exclusions(ContentFilterConfig(exclude_authors=["Andrej Karpathy"])).reason(item) == "author"
    assert Exclusions(ContentFilterConfig(exclude_authors=["@someone_else"])).reason(item) is None


@pytest.mark.parametrize(
    ("url", "should_drop"),
    [
        ("https://spam.com/ad", True),
        ("https://sub.spam.com/ad", True),
        ("https://deep.sub.spam.com/ad", True),
        ("https://www.spam.com/ad", True),
        ("https://notspam.com/ad", False),
        ("https://spam.com.evil.net/ad", False),
        ("https://example.com/ok", False),
    ],
)
def test_domain_boundary(url, should_drop):
    rules = Exclusions(ContentFilterConfig(exclude_domains=["spam.com"]))
    assert rules.reason(make_item(url=url)) == ("domain" if should_drop else None)


@pytest.mark.parametrize(
    "configured",
    [
        "https://www.Spam.com:8080/ads?q=1",
        "http://spam.com/path",
        "www.spam.com",
        ".spam.com",
        "spam.com.",
        "spam.com:443",
        "HTTPS://WWW.SPAM.COM/foo",
    ],
)
def test_domain_normalization(configured):
    filters = ContentFilterConfig(exclude_domains=[configured])
    assert filters.exclude_domains == ["spam.com"]
    assert Exclusions(filters).reason(make_item(url="https://offers.spam.com/x")) == "domain"


@pytest.mark.parametrize("configured", ["www.bücher.example", "xn--bcher-kva.example"])
def test_international_domain_matches_article_and_social_links(configured):
    rules = Exclusions(ContentFilterConfig(exclude_domains=[configured]))
    # ContentItem.url is a Pydantic HttpUrl, but social card URLs stay as strings.
    url = "https://news.bücher.example/story"
    assert rules.reason(make_item(url=url)) == "domain"
    for key in ("card_url", "external_url"):
        assert rules.reason(make_item(metadata={key: url})) == "domain"
        assert rules.reason(make_item(metadata={key: "https://bücher.example.net/"})) is None


def test_domain_case_mapping_matches_article_urls():
    rules = Exclusions(ContentFilterConfig(exclude_domains=["www.ΟΣ.123test.gr:443"]))
    assert rules.reason(make_item(url="https://ΟΣ.123test.gr/")) == "domain"
    assert rules.reason(make_item(url="https://ος.123test.gr/")) is None


def test_domain_matching_keeps_sharp_s_distinct_from_double_s():
    rules = Exclusions(ContentFilterConfig(exclude_domains=["faß.example"]))
    assert rules.reason(make_item(url="https://faß.example/")) == "domain"
    assert rules.reason(make_item(url="https://fass.example/")) is None


@pytest.mark.parametrize("domain", [r"bücher.example\path", "a\u200d.example"])
def test_invalid_international_domain_is_rejected_in_config_and_ignored_in_cards(domain):
    with pytest.raises(ValidationError, match="invalid domain"):
        ContentFilterConfig(exclude_domains=[domain])
    rules = Exclusions(ContentFilterConfig(exclude_domains=["xn--bcher-kva.example"]))
    assert rules.reason(make_item(metadata={"card_url": f"https://{domain}/"})) is None


@pytest.mark.parametrize(
    ("metadata_key", "metadata_url"),
    [
        ("external_url", "https://www.spam.com/embed"),
        ("card_url", "https://sub.spam.com/card"),
        ("external_url", "spam.com/bare"),
        ("card_url", "http://spam.com:8080/promo"),
    ],
)
def test_metadata_domains(metadata_key, metadata_url):
    rules = Exclusions(ContentFilterConfig(exclude_domains=["spam.com"]))
    assert rules.reason(make_item(metadata={metadata_key: metadata_url})) == "domain"
    assert rules.reason(make_item(metadata={metadata_key: [metadata_url]})) is None


@pytest.mark.parametrize("field", ["exclude_domains", "exclude_keywords", "exclude_authors"])
def test_reject_blank_filters(field):
    with pytest.raises(ValidationError):
        ContentFilterConfig.model_validate({field: ["  "]})


def test_reject_allowlist_instead_of_silently_ignoring_it():
    with pytest.raises(ValidationError, match="include_keywords"):
        CollectionConfig(filters={"include_keywords": ["AI"]})


@pytest.mark.parametrize("domain", ["https://", "http://", "*.spam.com", "not a domain", "https://example.com:99999/"])
def test_invalid_domain(domain):
    with pytest.raises(ValidationError, match="invalid domain"):
        ContentFilterConfig(exclude_domains=[domain])


def _pipeline(items, *, global_rules=None, tech_rules=None):
    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {},
        "collection": {"filters": global_rules or {}},
        "processing": {"profile_settings": {"tech-news": {"filters": tech_rules}}},
    })
    orchestrator = HorizonOrchestrator(config, SimpleNamespace(), console=Console(file=StringIO(), width=160))
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "success", items)])
    orchestrator.collector.fetch = AsyncMock(return_value=report)
    orchestrator.ai_client = AsyncMock()
    return orchestrator


def test_global_and_pinned_exclusions_precede_url_merge():
    items = [
        make_item("keep", profile="tech-news"),
        make_item("extra", profile="tech-news", content="Notes"),
        make_item("muted", profile="tech-news", author="@Muted", content="Private commentary"),
        make_item("finance", profile="finance-news", author="@Muted"),
        make_item("spam", profile="finance-news", title="SPAM"),
        make_item("ad", profile="auto", metadata={"card_url": "https://ads.blocked.com/x"}),
    ]
    pipeline = _pipeline(
        items, global_rules={"exclude_keywords": ["spam"], "exclude_domains": ["blocked.com"]},
        tech_rules={"exclude_authors": ["muted"]},
    )
    report, kept = asyncio.run(pipeline.collect_for_digest(NOW))
    assert report.total_fetched == 6
    assert [item.id for item in kept] == ["keep", "finance"]
    assert "Private commentary" not in kept[0].content and "Notes" in kept[0].content
    output = pipeline.console.file.getvalue()
    assert "Merged 1 cross-source duplicates" in output
    assert "Filtered 3 items" in output
    assert all(f"{reason}: 1" in output for reason in ("domain", "author", "keyword"))


@pytest.mark.parametrize("route", [None, "auto", ["tech-news", "finance-news"]])
def test_profile_rules_run_after_classification_but_before_scoring(route):
    pipeline = _pipeline(
        [make_item(profile=route), make_item("other", profile=route, content="NFT")],
        tech_rules={"exclude_keywords": ["NFT"]},
    )
    _, merged = asyncio.run(pipeline.collect_for_digest(NOW))
    assert len(merged) == 1 and "NFT" in merged[0].content
    assert "before AI analysis" not in pipeline.console.file.getvalue()
    pipeline.ai_client.complete.return_value = '{"profile":"tech-news","confidence":1,"reason":"tech"}'
    assert asyncio.run(pipeline.analyze_items(merged)) == []
    pipeline.ai_client.complete.assert_awaited_once()


def test_fully_excluded_collection_does_not_start_ai_or_publication():
    pipeline = _pipeline([make_item(profile="tech-news")], tech_rules={"exclude_domains": ["example.com"]})
    asyncio.run(pipeline.run())
    pipeline.ai_client.complete.assert_not_awaited()
    assert "No new content found" not in pipeline.console.file.getvalue()
