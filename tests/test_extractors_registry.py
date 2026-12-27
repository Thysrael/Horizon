from __future__ import annotations

import pytest
from pydantic import TypeAdapter

from src.extractors import (
    ContextDevExtractor,
    ExtractorRegistry,
    FirecrawlExtractor,
    OutcrawlExtractor,
    SpecStreamExtractor,
    TrafilaturaExtractor,
)
from src.models import (
    ContextDevExtractorConfig,
    ExtractorConfig,
    FirecrawlExtractorConfig,
    OutcrawlExtractorConfig,
    SpecStreamExtractorConfig,
    TrafilaturaExtractorConfig,
)


@pytest.mark.parametrize("name,extractor_type,config_type", [
    ("trafilatura", TrafilaturaExtractor, TrafilaturaExtractorConfig),
    ("firecrawl", FirecrawlExtractor, FirecrawlExtractorConfig),
    ("outcrawl", OutcrawlExtractor, OutcrawlExtractorConfig),
    ("specstream", SpecStreamExtractor, SpecStreamExtractorConfig),
    ("contextdev", ContextDevExtractor, ContextDevExtractorConfig),
])
def test_default_registration(name, extractor_type, config_type):
    extractor = ExtractorRegistry({}).get(name)
    assert isinstance(extractor, extractor_type)
    assert extractor._config == config_type()


@pytest.mark.parametrize("kind,extractor_type,options,main_only", [
    ("firecrawl", FirecrawlExtractor, {}, True),
    ("outcrawl", OutcrawlExtractor, {"only_main_content": False}, False),
    ("specstream", SpecStreamExtractor, {}, None),
    ("contextdev", ContextDevExtractor, {}, None),
])
def test_named_extractor_from_config(kind, extractor_type, options, main_only):
    extractors = TypeAdapter(dict[str, ExtractorConfig]).validate_python(
        {"custom": {"type": kind, "api_key_env": "MY_KEY", **options}}
    )
    named = ExtractorRegistry(extractors).get("custom")
    assert isinstance(named, extractor_type)
    assert named._config.api_key_env == "MY_KEY"
    if main_only is not None:
        assert named._config.only_main_content is main_only


def test_unknown_name_returns_none():
    registry = ExtractorRegistry({})
    assert registry.get("nonexistent") is None


def test_user_config_overrides_default():
    registry = ExtractorRegistry({"trafilatura": TrafilaturaExtractorConfig(favor_precision=True)})
    extractor = registry.get("trafilatura")
    assert isinstance(extractor, TrafilaturaExtractor)
    assert extractor._config.favor_precision is True


def test_named_entry_added_alongside_defaults():
    registry = ExtractorRegistry({"my-ext": TrafilaturaExtractorConfig(favor_recall=True)})
    named = registry.get("my-ext")
    assert isinstance(named, TrafilaturaExtractor)
    assert named._config.favor_recall is True
    assert registry.get("trafilatura") is not None
