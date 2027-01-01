from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from io import StringIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError
from rich.console import Console

from src.models import CollectionConfig, Config, ContentFilterConfig, ContentItem, SourceType
from src.orchestrator import HorizonOrchestrator
from src.processing.content_filters import Exclusions
from src.scrapers.collector import FetchReport, SourceFetchOutcome
from src.services.publisher import DigestPublisher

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


@pytest.mark.parametrize("field", ["exclude_domains", "exclude_keywords", "exclude_authors", "unknown"])
def test_reject_blank_or_unknown_filters(field):
    with pytest.raises(ValidationError):
        ContentFilterConfig.model_validate({field: ["  "]})


@pytest.mark.parametrize("domain", ["https://", "http://", "*.spam.com", "not a domain", "https://example.com:99999/"])
def test_invalid_domain(domain):
    with pytest.raises(ValidationError, match="invalid domain"):
        ContentFilterConfig(exclude_domains=[domain])


def test_collect_for_digest_filters_items_before_ai_analysis_and_logs_summary() -> None:
    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {},
        "collection": {
            "time_window_hours": 24,
            "filters": {
                "exclude_keywords": ["spam"],
                "exclude_domains": ["blocked.com"],
                "exclude_authors": ["muted"],
            },
        },
    })
    console = Console(file=StringIO())
    orchestrator = HorizonOrchestrator(config, SimpleNamespace(), console=console)
    keep = make_item("keep", title="Useful news", url="https://example.com/keep")
    keyword_drop = make_item("kw", title="This is SPAM today", url="https://example.com/spam")
    domain_drop = make_item("dom", title="Fine title", url="https://blocked.com/ad")
    author_drop = make_item("auth", title="Also fine", url=str(keep.url), content="Muted source text", author="@Muted")
    secondary = make_item("hn", title="Release notes", url=str(keep.url), content="Notes")
    secondary.source_type = SourceType.HACKERNEWS
    unrelated = make_item("unrelated", url="https://example.com/unrelated")
    muted_release = make_item("muted-release", url=str(unrelated.url), author="@Muted")
    report = FetchReport([
        SourceFetchOutcome(
            "RSS Feeds",
            "success",
            [keep, keyword_drop, domain_drop, author_drop, secondary, unrelated, muted_release],
        )
    ])
    orchestrator.collector.fetch = AsyncMock(return_value=report)
    analyze = AsyncMock(return_value=[])
    orchestrator.analyze_items = analyze
    orchestrator.publisher = Mock(spec=DigestPublisher)
    orchestrator.publisher.publish.return_value = []

    collected_report, filtered = asyncio.run(orchestrator.collect_for_digest(NOW))

    assert collected_report is report
    assert [item.id for item in filtered] == ["keep", "unrelated"]
    assert "Muted source text" not in filtered[0].content
    assert "Notes" in filtered[0].content
    output = console.file.getvalue()
    assert "Merged 1 cross-source duplicates" in output
    assert "before AI analysis" in output
    assert "Filtered 4 items" in output
    assert "domain: 1" in output
    assert "author: 2" in output
    assert "keyword: 1" in output

    asyncio.run(orchestrator.run())
    assert [item.id for item in analyze.await_args.args[0]] == ["keep", "unrelated"]


def test_collect_for_digest_does_not_log_when_nothing_is_filtered() -> None:
    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {},
        "collection": {"filters": {"exclude_keywords": ["spam"]}},
    })
    console = Console(file=StringIO())
    orchestrator = HorizonOrchestrator(config, SimpleNamespace(), console=console)
    keep = make_item("keep", title="Useful news")
    orchestrator.collector.fetch = AsyncMock(
        return_value=FetchReport([SourceFetchOutcome("RSS Feeds", "success", [keep])])
    )

    _, items = asyncio.run(orchestrator.collect_for_digest(NOW))

    assert items == [keep]
    assert "before AI analysis" not in console.file.getvalue()
