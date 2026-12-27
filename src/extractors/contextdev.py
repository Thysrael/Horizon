"""Fresh Markdown for public RSS articles via Context.dev Scrape."""

import logging
import os
from typing import Optional

import httpx

from .base import BaseExtractor
from ..common.url_security import validate_http_url
from ..models import ContextDevExtractorConfig

logger = logging.getLogger(__name__)

CONTEXTDEV_SCRAPE_URL = "https://api.context.dev/v1/web/scrape"
_SCRAPE_TIMEOUT_MS = 30_000


class ContextDevExtractor(BaseExtractor):
    def __init__(self, config: ContextDevExtractorConfig):
        self._config = config

    async def extract(self, url: str, client: httpx.AsyncClient) -> Optional[str]:
        api_key = os.environ.get(self._config.api_key_env, "").strip()
        if not api_key:
            logger.warning("Missing Context.dev API key in env var '%s'", self._config.api_key_env)
            return None

        try:
            response = await client.post(
                CONTEXTDEV_SCRAPE_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "url": validate_http_url(url),
                    "formats": {"markdown": True},
                    "sharedParams": {"mainContentOnly": True},
                    "maxAgeMs": 0,
                    "timeoutOpts": {"milliseconds": _SCRAPE_TIMEOUT_MS, "behavior": "fail"},
                },
                follow_redirects=False,
                timeout=_SCRAPE_TIMEOUT_MS / 1000 + 5,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            logger.warning("Context.dev extraction failed: HTTP %s", exc.response.status_code)
            return None
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Context.dev extraction failed: %s", type(exc).__name__)
            return None

        # A successful HTTP response can still contain a blocked or incomplete page.
        if not isinstance(payload, dict) or payload.get("isPartial"):
            return None
        markdown = payload.get("markdown")
        if not isinstance(markdown, dict) or markdown.get("success") is not True:
            return None
        text = markdown.get("data")
        return text if isinstance(text, str) and text.strip() else None
