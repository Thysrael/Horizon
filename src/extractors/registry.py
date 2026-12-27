"""Extractor registry."""

from typing import Dict, Optional

from .base import BaseExtractor
from .contextdev import ContextDevExtractor
from .firecrawl import FirecrawlExtractor
from .outcrawl import OutcrawlExtractor
from .specstream import SpecStreamExtractor
from .trafilatura import TrafilaturaExtractor
from ..models import (
    ContextDevExtractorConfig,
    ExtractorConfig,
    ExtractorType,
    FirecrawlExtractorConfig,
    OutcrawlExtractorConfig,
    SpecStreamExtractorConfig,
    TrafilaturaExtractorConfig,
)

_DEFAULTS: Dict[str, ExtractorConfig] = {
    ExtractorType.TRAFILATURA: TrafilaturaExtractorConfig(),
    ExtractorType.FIRECRAWL: FirecrawlExtractorConfig(),
    ExtractorType.OUTCRAWL: OutcrawlExtractorConfig(),
    ExtractorType.SPECSTREAM: SpecStreamExtractorConfig(),
    ExtractorType.CONTEXTDEV: ContextDevExtractorConfig(),
}


def _build(cfg: ExtractorConfig) -> BaseExtractor:
    match cfg:
        case TrafilaturaExtractorConfig():
            return TrafilaturaExtractor(cfg)
        case FirecrawlExtractorConfig():
            return FirecrawlExtractor(cfg)
        case OutcrawlExtractorConfig():
            return OutcrawlExtractor(cfg)
        case SpecStreamExtractorConfig():
            return SpecStreamExtractor(cfg)
        case ContextDevExtractorConfig():
            return ContextDevExtractor(cfg)
        case _:
            raise NotImplementedError(f"Extractor type '{cfg.type}' is not yet implemented")


class ExtractorRegistry:
    def __init__(self, config: Dict[str, ExtractorConfig]):
        self._extractors: Dict[str, BaseExtractor] = {
            name: _build(cfg) for name, cfg in _DEFAULTS.items()
        }
        self._extractors.update({
            name: _build(cfg) for name, cfg in config.items()
        })

    def get(self, name: str) -> Optional[BaseExtractor]:
        return self._extractors.get(name)
