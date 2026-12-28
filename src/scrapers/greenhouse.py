"""Retrieve listed public Greenhouse vacancies, never applicant data."""

import asyncio
from datetime import datetime
from html import unescape

import httpx

from .. import __version__
from ..common.datetime import ensure_utc, parse_timestamp
from ..common.html import html_to_text
from ..common.retry import retry_delay_within_budget
from ..models import ContentItem, GreenhouseBoardConfig, SourceType, profile_route_key
from .base import BaseScraper, FetchResult
from .job_board import matches_keywords, public_url, text_field

BASE_URL = "https://boards-api.greenhouse.io/v1/boards"
USER_AGENT = f"Horizon/{__version__} (+https://github.com/Thysrael/Horizon)"


def _location(job: dict) -> str:
    loc = job.get("location")
    return text_field(loc.get("name")) if isinstance(loc, dict) else ""


def _is_job(job: object) -> bool:
    # Greenhouse documents prospect posts as having a null internal_job_id.
    return (
        isinstance(job, dict)
        and type(job.get("id")) is int
        and job["id"] > 0
        and type(job.get("internal_job_id")) is int
        and job["internal_job_id"] > 0
    )


class GreenhouseScraper(BaseScraper):
    """Fetch a board's recent updates, then details for a bounded set of jobs."""

    def __init__(self, config: list[GreenhouseBoardConfig], http_client: httpx.AsyncClient):
        super().__init__({"boards": [board.model_dump() for board in config]}, http_client)
        self.boards = config

    async def _get_json(self, url: str) -> object:
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        response = await self.client.get(url, headers=headers, follow_redirects=False)
        if response.status_code == 429:
            delay = retry_delay_within_budget(response.headers.get("Retry-After"))
            if delay is not None:
                await asyncio.sleep(delay)
                response = await self.client.get(url, headers=headers, follow_redirects=False)
        response.raise_for_status()
        return response.json()

    async def fetch(self, since: datetime) -> FetchResult:
        result = FetchResult()
        since = ensure_utc(since)
        for board in self.boards:
            if not board.enabled:
                continue
            base = f"{BASE_URL}/{board.board}/jobs"
            try:
                payload = await self._get_json(base)
                candidates = self._candidates(payload, board, since)
            except Exception as exc:
                result.fail(board.board, exc)
                continue
            result.successful += 1
            # Sequential, bounded details: original publication date and deadline
            # are available here rather than on the list endpoint.
            for job_id in candidates:
                await result.collect(
                    f"{board.board}/{job_id}", self._fetch_job(base, board, job_id, since)
                )
        unique = {}
        for item in result.items:
            unique.setdefault((item.id, profile_route_key(item.profile)), item)
        result.items = list(unique.values())
        return result

    @staticmethod
    def _candidates(payload: object, board: GreenhouseBoardConfig, since: datetime) -> list[int]:
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise ValueError("Greenhouse returned an invalid jobs payload")
        candidates = {}
        for job in payload["jobs"]:
            if not _is_job(job):
                continue
            updated = parse_timestamp(job.get("updated_at"))
            title = text_field(job.get("title"))
            if updated is None or updated < since or not title:
                continue
            if not matches_keywords(title, board.title_keywords):
                continue
            if not matches_keywords(_location(job), board.location_keywords):
                continue
            prev = candidates.get(job["id"])
            if prev is None or updated > prev:
                candidates[job["id"]] = updated
        return sorted(candidates, key=lambda job_id: (candidates[job_id], job_id), reverse=True)[:board.fetch_limit]

    async def _fetch_job(
        self, base: str, board: GreenhouseBoardConfig, job_id: int, since: datetime
    ) -> list[ContentItem]:
        job = await self._get_json(f"{base}/{job_id}")
        if not _is_job(job) or job["id"] != job_id:
            raise ValueError("Greenhouse returned an invalid job detail")
        updated = parse_timestamp(job.get("updated_at"))
        # Do not mislabel a modification date as an original publication date.
        published = parse_timestamp(job.get("first_published"))
        if updated is None or published is None:
            raise ValueError("Greenhouse job is missing a valid publication or update date")
        title = text_field(job.get("title"))
        location = _location(job)
        url = public_url(job.get("absolute_url"))
        if updated < since or not title or url is None:
            return []
        if not matches_keywords(title, board.title_keywords) or not matches_keywords(location, board.location_keywords):
            return []
        deadline = text_field(job.get("application_deadline"))
        facts = {
            "Location listed on board": location,
            "First published": published.isoformat(),
            "Last updated (not application deadline)": updated.isoformat(),
            "Application deadline": deadline,
            "Public job/application page": str(url),
        }
        details = "\n".join(f"{label}: {value}" for label, value in facts.items() if value)
        description = html_to_text(unescape(text_field(job.get("content")))).strip()
        employer = board.name or text_field(job.get("company_name")) or board.board
        return [ContentItem(
            id=self._generate_id("greenhouse", "job", f"{board.board}/{job_id}"),
            source_type=SourceType.GREENHOUSE,
            title=title,
            url=url,
            author=employer,
            # The collection window uses updated_at; keep the real first-publication
            # date for the digest and expose the other date in source text.
            published_at=published,
            content="\n\n".join(filter(None, (details, description))),
            profile=board.profile,
            metadata={
                key: value
                for key, value in {
                    "board": board.board, "source_name": employer, "location": location,
                    "updated_at": updated.isoformat(), "application_deadline": deadline,
                    "category": board.category,
                }.items() if value
            },
        )]
