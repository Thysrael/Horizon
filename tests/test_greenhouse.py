"""Greenhouse public API contracts exercised through HTTP fixtures."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest
from pydantic import ValidationError

from src.models import GreenhouseBoardConfig, SourcesConfig, SourceType
from src.scrapers.greenhouse import GreenhouseScraper

SINCE = datetime(2026, 12, 25, tzinfo=UTC)
BOARD = {"board": "example", "location_keywords": ["Hong Kong", "Shanghai"],
         "title_keywords": ["intern"], "profile": "early-career-opportunities"}


def job(n, **fields):
    return {
        "id": n, "internal_job_id": n + 100, "title": "Data Intern",
        "location": {"name": "Hong Kong"},
        "updated_at": "2026-12-26T10:00:00Z", "first_published": "2026-11-01T12:00:00Z",
        "absolute_url": f"https://job-boards.greenhouse.io/example/jobs/{n}",
        "company_name": "Example", "content": "&lt;p&gt;Bachelor students use SQL.&lt;/p&gt;",
        "application_deadline": "2027-01-15T12:00:00+08:00",
        **fields,
    }


def fetch(handler, *boards):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await GreenhouseScraper([GreenhouseBoardConfig(**b) for b in boards], client).fetch(SINCE)
    return asyncio.run(run())


def test_list_prefilters_then_reads_only_details_for_selected_jobs():
    details = job(1)
    calls = []
    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "boards-api.greenhouse.io"
        assert "authorization" not in request.headers
        calls.append(request.url.path)
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": [
                job(1), job(2, internal_job_id=None),
                job(3, title="Senior Analyst"), job(4, location={"name": "Toronto"}),
                job(5, updated_at="2026-12-01T00:00:00Z"),
                job(6, updated_at="invalid"), job(7, id=False),
            ]})
        return httpx.Response(200, json=details)

    result = fetch(handler, BOARD)
    assert result.status == "success"
    assert calls == ["/v1/boards/example/jobs", "/v1/boards/example/jobs/1"]
    (item,) = result.items
    assert item.source_type == SourceType.GREENHOUSE
    assert item.profile == BOARD["profile"]
    assert item.author == "Example"
    assert item.published_at == datetime(2026, 11, 1, 12, tzinfo=UTC)
    assert item.metadata["updated_at"] == "2026-12-26T10:00:00+00:00"
    assert item.metadata["application_deadline"] == "2027-01-15T12:00:00+08:00"
    assert "Bachelor students use SQL." in item.content and "<p>" not in item.content
    assert "Application deadline: 2027-01-15T12:00:00+08:00" in item.content


def test_latest_distinct_candidates_and_bounded_detail_requests():
    calls = []
    def handler(request):
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": [
                job(1), job(2), job(2), job(3, updated_at="2026-12-27T00:00:00Z"),
            ]})
        n = int(request.url.path.rsplit("/", 1)[-1])
        calls.append(n)
        return httpx.Response(200, json=job(n))
    result = fetch(handler, dict(BOARD, fetch_limit=2))
    assert calls == [3, 2]
    assert len(result.items) == 2


def test_detail_failure_does_not_lose_other_jobs():
    def handler(request):
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": [job(1), job(2), job(3)]})
        if request.url.path.endswith("/1"):
            return httpx.Response(404)
        if request.url.path.endswith("/2"):
            return httpx.Response(200, json=job(2, first_published=None))
        return httpx.Response(200, json=job(3, application_deadline=None))
    result = fetch(handler, BOARD)
    assert result.status == "partial_failure"
    assert set(result.failures) == {"example/1", "example/2"}
    assert len(result.items) == 1
    assert "application_deadline" not in result.items[0].metadata


def test_detail_rechecks_nonprospect_and_audience_prefilters():
    def handler(request):
        if request.url.path.endswith("/jobs"):
            return httpx.Response(200, json={"jobs": [job(1)]})
        return httpx.Response(200, json=job(1, location={"name": "Vancouver"}))
    assert fetch(handler, BOARD).status == "empty"


def test_at_most_one_retry_and_no_redirect():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(429, headers={"Retry-After": "0"}) if len(calls) == 1 else httpx.Response(200, json={"jobs": []})
    assert fetch(handler, BOARD).status == "empty"
    assert len(calls) == 2
    calls.clear()
    def redirect(request):
        calls.append(request.url.path)
        return httpx.Response(302, headers={"Location": "https://example.com"})
    assert fetch(redirect, BOARD).status == "failure"
    assert len(calls) == 1


def test_disabled_board_not_called_and_empty_by_default():
    assert "greenhouse" not in SourcesConfig().enabled_target_counts()
    def handler(request):
        raise AssertionError("should not request disabled boards")
    assert fetch(handler, dict(BOARD, enabled=False)).status == "empty"


@pytest.mark.parametrize("change", [{"board": "../private"}, {"title_keywords": [" "]}, {"location_keywords": [""]},
                                      {"fetch_limit": 0}, {"fetch_limit": 51}])
def test_invalid_config(change):
    with pytest.raises(ValidationError):
        GreenhouseBoardConfig(**(BOARD | change))
