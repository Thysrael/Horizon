from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from io import StringIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError
from rich.console import Console

from src.models import (
    CollectionConfig,
    CollectionFilterConfig,
    Config,
    ContentItem,
    SourceType,
)
from src.orchestrator import HorizonOrchestrator
from src.processing.content_filters import apply_content_filters
from src.scrapers.collector import FetchReport, SourceFetchOutcome
from src.services.publisher import DigestPublisher


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def make_item(
    item_id: str = "rss:feed:1",
    *,
    title: str = "A post",
    url: str = "https://example.com/post",
    content: str | None = "Post body",
    author: str | None = "tester",
    metadata: dict | None = None,
) -> ContentItem:
    return ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=title,
        url=url,
        content=content,
        author=author,
        published_at=NOW,
        metadata=metadata or {},
    )


def make_filters(**overrides) -> CollectionFilterConfig:
    return CollectionFilterConfig(**overrides)


def test_default_and_empty_config_is_a_noop() -> None:
    items = [make_item("one"), make_item("two", url="https://example.com/two")]
    empty = CollectionFilterConfig()
    defaulted = CollectionConfig().filters

    for filters in (empty, defaulted, make_filters(
        exclude_keywords=[],
        exclude_domains=[],
        exclude_authors=[],
        include_keywords=[],
    )):
        result = apply_content_filters(items, filters)
        assert result.items is items
        assert result.dropped_count == 0
        assert result.dropped_by_reason == {}


def test_exclude_keywords_title_content_case_and_non_match() -> None:
    title_hit = make_item("title", title="Weekly SPAM roundup")
    content_hit = make_item("content", title="Weekly notes", content="Please ignore this Spam blast")
    miss = make_item("keep", title="Useful news", content="Nothing muted here")
    filters = make_filters(exclude_keywords=["spam"])

    result = apply_content_filters([title_hit, miss, content_hit], filters)

    assert [item.id for item in result.items] == ["keep"]
    assert result.dropped_count == 2
    assert result.dropped_by_reason == {"keyword": 2}


@pytest.mark.parametrize(("keyword", "text", "matches"), [
    ("ai", "said", False),
    ("ai", "email", False),
    ("ai", "AI", True),
    ("ai", "AI-powered", True),
    ("ai", "学AI技術", True),
    ("ai", "あAIい", True),
    ("ai", "AI_tools", False),
    ("c++", "using C++.", True),
    ("c++", "abc++", False),
    (".net", "(.NET)", True),
    (".net", ".network", False),
    ("machine learning", "機械Machine Learning!", True),
    ("machine learning", "machine learnings", False),
    ("straße", "HauptSTRASSEn", True),
])
def test_keyword_matching(keyword: str, text: str, matches: bool) -> None:
    item = make_item(content=text)
    excluded = apply_content_filters([item], make_filters(exclude_keywords=[keyword]))
    included = apply_content_filters([item], make_filters(include_keywords=[keyword]))
    assert excluded.items == ([] if matches else [item])
    assert included.items == ([item] if matches else [])


def test_exclude_keywords_does_not_match_across_title_content_boundary() -> None:
    item = make_item("split", title="sp", content="am news")
    result = apply_content_filters([item], make_filters(exclude_keywords=["spam"]))
    assert result.items == [item]
    assert result.dropped_count == 0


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
def test_exclude_domains_exact_subdomain_www_and_suffix(url: str, should_drop: bool) -> None:
    item = make_item("story", url=url)
    result = apply_content_filters([item], make_filters(exclude_domains=["spam.com"]))
    assert result.dropped_count == int(should_drop)
    if should_drop:
        assert result.items == []
        assert result.dropped_by_reason == {"domain": 1}
    else:
        assert result.items == [item]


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
def test_exclude_domains_normalizes_scheme_path_port_and_www(configured: str) -> None:
    filters = make_filters(exclude_domains=[configured])
    assert filters.exclude_domains == ["spam.com"]
    result = apply_content_filters(
        [make_item("ad", url="https://offers.spam.com/x")],
        filters,
    )
    assert result.dropped_by_reason == {"domain": 1}


@pytest.mark.parametrize(
    ("metadata_key", "metadata_url"),
    [
        ("external_url", "https://www.spam.com/embed"),
        ("card_url", "https://sub.spam.com/card"),
        ("external_url", "spam.com/bare"),
        ("card_url", "http://spam.com:8080/promo"),
    ],
)
def test_exclude_domains_matches_metadata_external_and_card_urls(
    metadata_key: str, metadata_url: str
) -> None:
    item = make_item(
        "embed",
        url="https://example.com/post",
        metadata={metadata_key: metadata_url},
    )
    result = apply_content_filters([item], make_filters(exclude_domains=["spam.com"]))
    assert result.items == []
    assert result.dropped_by_reason == {"domain": 1}


def test_exclude_domains_ignores_non_string_metadata_urls() -> None:
    item = make_item(
        "keep",
        url="https://example.com/post",
        metadata={"external_url": ["https://spam.com"], "card_url": None},
    )
    result = apply_content_filters([item], make_filters(exclude_domains=["spam.com"]))
    assert result.items == [item]


def test_exclude_authors_case_at_prefix_and_missing_author() -> None:
    alice = make_item("alice", author="Alice")
    handle = make_item("handle", author="@ALICE")
    bob = make_item("bob", author="bob")
    missing = make_item("none", author=None)
    filters = make_filters(exclude_authors=["@alice"])

    result = apply_content_filters([alice, handle, bob, missing], filters)

    assert [item.id for item in result.items] == ["bob", "none"]
    assert result.dropped_count == 2
    assert result.dropped_by_reason == {"author": 2}


def test_include_keywords_keeps_matches_and_drops_non_matches() -> None:
    keep_title = make_item("title", title="Python 3.14 released")
    keep_body = make_item("body", title="Language news", content="The python steering council")
    dropped = make_item("other", title="Rust nightly", content="Borrow checker")
    filters = make_filters(include_keywords=["PYTHON"])

    result = apply_content_filters([keep_title, dropped, keep_body], filters)

    assert [item.id for item in result.items] == ["title", "body"]
    assert result.dropped_by_reason == {"not_included": 1}


def test_exclude_takes_precedence_over_include() -> None:
    muted = make_item("muted", title="Python spam tutorial", content="Buy followers")
    kept = make_item("kept", title="Python release", content="What's new")
    unrelated = make_item("unrelated", title="Celebrity gossip")
    filters = make_filters(include_keywords=["python"], exclude_keywords=["spam"])

    result = apply_content_filters([muted, kept, unrelated], filters)

    assert [item.id for item in result.items] == ["kept"]
    assert result.dropped_by_reason == {"keyword": 1, "not_included": 1}


def test_filter_result_preserves_input_order() -> None:
    first = make_item("first", title="Keep me")
    muted = make_item("muted", title="contains spam")
    third = make_item("third", title="Also keep")
    result = apply_content_filters([first, muted, third], make_filters(exclude_keywords=["spam"]))
    assert [item.id for item in result.items] == ["first", "third"]
    assert result.items[0] is first
    assert result.items[1] is third


@pytest.mark.parametrize(
    ("field", "payload"),
    [
        ("exclude_keywords", ["ok", "  "]),
        ("exclude_keywords", [""]),
        ("include_keywords", ["   "]),
        ("exclude_authors", [""]),
        ("exclude_domains", [""]),
        ("exclude_domains", ["   "]),
    ],
)
def test_config_rejects_blank_entries(field: str, payload: list[str]) -> None:
    with pytest.raises(ValidationError, match="non-empty"):
        CollectionFilterConfig.model_validate({field: payload})


@pytest.mark.parametrize(
    "domain",
    ["https://", "http://", "*.spam.com", "not a domain", "https://example.com:99999/"],
)
def test_config_rejects_invalid_domains(domain: str) -> None:
    with pytest.raises(ValidationError, match="invalid domain"):
        CollectionFilterConfig.model_validate({"exclude_domains": [domain]})


def test_config_rejects_unknown_keys_under_extra_forbid() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        CollectionFilterConfig.model_validate({"exclude_keywords": [], "unknown": []})

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        CollectionConfig.model_validate({"time_window_hours": 24, "mute": {}})


def test_config_strips_keyword_and_author_whitespace() -> None:
    filters = make_filters(exclude_keywords=["  spam  "], exclude_authors=["  Alice  "])
    assert filters.exclude_keywords == ["spam"]
    assert filters.exclude_authors == ["Alice"]


def test_existing_collection_config_without_filters_is_unchanged() -> None:
    config = CollectionConfig.model_validate({"time_window_hours": 36})
    assert config.time_window_hours == 36
    assert config.filters == CollectionFilterConfig()
    assert config.filters.exclude_keywords == []
    assert config.filters.exclude_domains == []
    assert config.filters.exclude_authors == []
    assert config.filters.include_keywords == []


def test_collect_for_digest_filters_items_before_ai_analysis_and_logs_summary() -> None:
    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {},
        "collection": {
            "time_window_hours": 24,
            "filters": {
                "exclude_keywords": ["spam"],
                "include_keywords": ["release"],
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
    muted_release = make_item(
        "muted-release", url=str(unrelated.url), title="Release announcement", author="@Muted",
    )
    muted_release.source_type = SourceType.HACKERNEWS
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
    assert [item.id for item in filtered] == ["keep"]
    assert "Muted source text" not in filtered[0].content
    assert "Notes" in filtered[0].content
    output = console.file.getvalue()
    assert "Merged 1 cross-source duplicates" in output
    assert "not_included: 1" in output
    assert "before AI analysis" in output
    assert "Filtered 5 items" in output
    assert "domain: 1" in output
    assert "author: 2" in output
    assert "keyword: 1" in output

    asyncio.run(orchestrator.run())
    assert [item.id for item in analyze.await_args.args[0]] == ["keep"]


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
