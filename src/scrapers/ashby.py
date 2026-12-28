"""Fetch publicly listed jobs using Ashby's official Job Postings API."""

import asyncio
import hashlib
import logging
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

import httpx
from pydantic import HttpUrl, ValidationError

from .. import __version__
from ..common.datetime import ensure_utc, parse_timestamp
from ..common.html import html_to_text
from ..common.retry import retry_delay_within_budget
from ..models import AshbyBoardConfig, ContentItem, SourceType, profile_route_key
from .base import BaseScraper, FetchResult

logger = logging.getLogger(__name__)
BASE_URL = "https://api.ashbyhq.com/posting-api/job-board"
USER_AGENT = f"Horizon/{__version__} (+https://github.com/Thysrael/Horizon)"


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _public_url(value: object) -> HttpUrl | None:
    try:
        url = HttpUrl(_text(value))
    except ValidationError:
        return None
    return url if url.scheme == "https" and not url.username and not url.password else None


class AshbyScraper(BaseScraper):
    """Collect recent postings from explicitly configured boards."""

    def __init__(self, config: list[AshbyBoardConfig], http_client: httpx.AsyncClient):
        super().__init__({"boards": [board.model_dump() for board in config]}, http_client)
        self.boards = config

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        # Fetch boards sequentially to avoid bursts to the same public API.
        for board in self.boards:
            if board.enabled:
                await result.collect(board.board, self._fetch_board(board, ensure_utc(since)))
        unique = {}
        for item in result.items:
            unique.setdefault((item.id, profile_route_key(item.profile)), item)
        result.items = list(unique.values())
        return result

    async def _fetch_board(self, board: AshbyBoardConfig, since: datetime) -> list[ContentItem]:
        url = f"{BASE_URL}/{board.board}"
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        # Fixed HTTPS API host and validated board slug; never follow redirects.
        response = await self.client.get(url, headers=headers, follow_redirects=False)
        if response.status_code == 429:
            delay = retry_delay_within_budget(response.headers.get("Retry-After"))
            if delay is not None:
                await asyncio.sleep(delay)
                response = await self.client.get(url, headers=headers, follow_redirects=False)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise ValueError("Ashby returned an invalid jobs payload")

        unique = {}
        for job in data["jobs"]:
            if not isinstance(job, dict):
                continue
            item = self._parse_job(job, board, since)
            if item is not None:
                previous = unique.get(item.id)
                if previous is None or item.published_at > previous.published_at:
                    unique[item.id] = item
        return sorted(
            unique.values(), key=lambda item: (item.published_at, item.id), reverse=True
        )[:board.fetch_limit]

    def _parse_job(
        self, job: dict, board: AshbyBoardConfig, since: datetime
    ) -> ContentItem | None:
        # Unlisted postings must not appear in aggregated listings.
        if job.get("isListed") is not True:
            return None
        published = parse_timestamp(job.get("publishedAt"))
        if published is None or published < since:
            return None
        employment = _text(job.get("employmentType"))
        if board.employment_types and employment not in board.employment_types:
            return None
        title = _text(job.get("title"))
        url = _public_url(job.get("jobUrl"))
        if not title or url is None:
            return None

        # The documented API does not guarantee a separate posting ID. Use
        # the canonical posting URL, ignoring query/tracking parameters.
        parts = urlsplit(str(url))
        canonical = urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/") or "/", "", ""))
        native_id = hashlib.sha256(canonical.encode()).hexdigest()
        apply_url = _public_url(job.get("applyUrl"))
        locations = [_text(job.get("location"))]
        secondary = job.get("secondaryLocations")
        if isinstance(secondary, list):
            locations.extend(_text(value.get("location")) for value in secondary if isinstance(value, dict))
        location = ", ".join(dict.fromkeys(filter(None, locations)))
        facts = {
            "Location": location,
            "Employment type": employment,
            "Workplace type": _text(job.get("workplaceType")),
            "Department": _text(job.get("department")),
            "Team": _text(job.get("team")),
            "Application URL": str(apply_url) if apply_url else "",
        }
        # These structured fields are included in the input text so the AI
        # can use them even when a description omits them.
        details = "\n".join(f"{label}: {value}" for label, value in facts.items() if value)
        description = _text(job.get("descriptionPlain")) or html_to_text(
            _text(job.get("descriptionHtml"))
        ).strip()
        return ContentItem(
            id=self._generate_id("ashby", "job", native_id),
            source_type=SourceType.ASHBY,
            title=title,
            url=url,
            author=(board.name or board.board),
            published_at=published,
            content="\n\n".join(filter(None, (details, description))) or None,
            profile=board.profile,
            metadata={
                key: value
                for key, value in {
                    "board": board.board,
                    "source_name": board.name or board.board,
                    "location": location,
                    "employment_type": employment,
                    "workplace_type": facts["Workplace type"],
                    "apply_url": facts["Application URL"],
                    "category": board.category,
                }.items()
                if value
            },
        )
