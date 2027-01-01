"""Trafilatura-based article extractor."""

import asyncio
import codecs
import logging
from typing import Optional

import httpx
from bs4.dammit import EncodingDetector

from .base import BaseExtractor
from ..models import TrafilaturaExtractorConfig
from ..common.url_security import (
    DEFAULT_MAX_ARTICLE_BYTES,
    ResponseTooLargeError,
    UnsafeURLError,
    safe_request,
)

logger = logging.getLogger(__name__)
MAX_ARTICLE_BYTES = DEFAULT_MAX_ARTICLE_BYTES

ARTICLE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/135.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

# Browsers read these charsets as their larger supersets, and pages rely on it.
_SUPERSETS = {
    "gb2312": "gb18030",
    "big5": "big5hkscs",
    "shift_jis": "cp932",
    "euc_kr": "cp949",
    "iso8859-1": "cp1252",
    "ascii": "utf-8",  # Browsers use cp1252; this stays with the UTF-8 default.
}


def _decode_page(response: httpx.Response) -> str:
    """Decode by byte order mark, else HTTP header, else the charset in the HTML, else UTF-8.

    ``response.text`` only knows the header, which many servers send without a charset.
    """
    content, charset = EncodingDetector.strip_byte_order_mark(response.content)
    charset = charset or response.charset_encoding
    if not charset:
        # The HTML standard wants the declaration in the first 1024 bytes, and the regex gets
        # very slow on crafted pages when it may search more.
        charset = EncodingDetector.find_declared_encoding(content[:1024], is_html=True)
        # A name we could read as ASCII can't mean UTF-16, so any UTF name means UTF-8.
        if charset and charset.startswith("utf"):
            charset = "utf-8"
    try:
        codec = codecs.lookup(charset or "utf-8").name
        return content.decode(_SUPERSETS.get(codec, codec), errors="replace")
    except LookupError:  # Not a text encoding Python knows.
        return response.text


class TrafilaturaExtractor(BaseExtractor):
    def __init__(self, config: TrafilaturaExtractorConfig):
        self._config = config

    async def extract(self, url: str, client: httpx.AsyncClient) -> Optional[str]:
        try:
            import trafilatura
        except ImportError:
            logger.warning("trafilatura is not installed; install with: uv pip install 'trafilatura>=2.4.0'")
            return None

        try:
            response = await safe_request(
                client,
                "GET",
                url,
                headers=ARTICLE_HEADERS,
                max_bytes=MAX_ARTICLE_BYTES,
            )
            response.raise_for_status()
        except (httpx.HTTPError, UnsafeURLError, ResponseTooLargeError) as e:
            logger.warning("Failed to fetch article %s: %s", url, e)
            return None

        def decode_and_extract():
            page = _decode_page(response)
            if "<figure" in page and "<pre" in page:
                # trafilatura removes every <figure> as an image, even around a code block.
                page = trafilatura.load_html(page)
                for figure in page.xpath("//figure[.//pre]"):
                    figure.tag = "div"
            return trafilatura.extract(
                page,
                favor_precision=self._config.favor_precision,
                favor_recall=self._config.favor_recall,
            )

        try:
            text = await asyncio.to_thread(decode_and_extract)
            return text or None
        except Exception as e:
            logger.warning("trafilatura extraction failed for %s: %s", url, e)
            return None
