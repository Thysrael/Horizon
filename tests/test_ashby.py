"""Ashby public Job Postings API contracts, using HTTP-boundary fixtures."""

import asyncio
from datetime import UTC, datetime
from io import StringIO

import httpx
import pytest
from pydantic import ValidationError
from rich.console import Console

from src.cli.icons import get_icons
from src.models import AshbyBoardConfig, Config, SourceType, SourcesConfig
from src.scrapers.ashby import AshbyScraper
from src.scrapers.collector import SourceCollector

SINCE = datetime(2026, 12, 25, tzinfo=UTC)
BOARD = {"board": "example-company", "name": "Example Company"}


def job(key, **fields):
    # Fields from https://developers.ashbyhq.com/docs/public-job-posting-api
    return {
        "title": f"Data analyst internship {key}",
        "jobUrl": f"https://jobs.ashbyhq.com/example-company/{key}",
        "applyUrl": f"https://jobs.ashbyhq.com/example-company/{key}/application",
        "publishedAt": "2026-12-26T09:00:00Z",
        "employmentType": "Intern",
        "isListed": True,
        "location": "Hong Kong",
        "secondaryLocations": [{"location": "Macau"}],
        "workplaceType": "Hybrid",
        "descriptionPlain": "Students may apply. Learn SQL and reporting.",
        **fields,
    }


def fetch(handler, *boards):
    cfg = [AshbyBoardConfig.model_validate(board) for board in boards]

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await AshbyScraper(cfg, client).fetch(SINCE)

    return asyncio.run(run())


def test_public_api_mapping_and_route():
    def handler(request):
        assert request.method == "GET"
        assert str(request.url) == "https://api.ashbyhq.com/posting-api/job-board/example-company"
        assert "Authorization" not in request.headers
        return httpx.Response(200, json={"apiVersion": "1", "jobs": [job("a")]})

    result = fetch(handler, dict(BOARD, employment_types=["Intern"], profile="early-career-opportunities"))
    assert result.status == "success"
    (item,) = result.items
    assert item.source_type == SourceType.ASHBY
    assert item.profile == "early-career-opportunities"
    assert item.author == "Example Company"
    assert item.published_at == datetime(2026, 12, 26, 9, tzinfo=UTC)
    assert item.metadata["location"] == "Hong Kong, Macau"
    assert "Employment type: Intern" in item.content
    assert "Students may apply" in item.content
    assert "Application URL: https://jobs.ashbyhq.com/" in item.content
    assert "Workplace type: Hybrid" in item.content


def test_filters_private_old_invalid_and_wrong_type():
    hidden = job("hidden", isListed=False)
    missing = job("missing")
    del missing["isListed"]
    jobs = [
        hidden, missing, job("old", publishedAt="2026-12-24T23:59:59Z"),
        job("senior", employmentType="FullTime"), job("bad-date", publishedAt="no"),
        job("bad-url", jobUrl="javascript:alert(1)"), job("no-title", title=""),
        job("user-info", jobUrl="https://private:secret@example.com/job"),
        job("match", publishedAt="2026-12-25T08:00:00+08:00"),
    ]
    result = fetch(lambda _: httpx.Response(200, json={"jobs": jobs}), dict(BOARD, employment_types=["Intern"]))
    assert [item.title for item in result.items] == ["Data analyst internship match"]


def test_missing_optional_fields_and_html_fallback():
    posting = job("a", descriptionPlain=None, descriptionHtml="<p>Learn SQL.</p>", applyUrl=None)
    del posting["location"]
    del posting["secondaryLocations"]
    del posting["employmentType"]
    result = fetch(lambda _: httpx.Response(200, json={"jobs": [posting]}), BOARD)
    (item,) = result.items
    assert "Learn SQL." in item.content
    assert "<p>" not in item.content
    assert "Application URL" not in item.content
    assert "location" not in item.metadata


def test_limit_after_deduplication_and_sorting():
    jobs = [job("old"), job("new", publishedAt="2026-12-27T09:00:00Z"),
            job("new", jobUrl="https://jobs.ashbyhq.com/example-company/new?tracking=1"),
            job("third", publishedAt="2026-12-25T09:00:00Z")]
    result = fetch(lambda _: httpx.Response(200, json={"jobs": jobs}), dict(BOARD, fetch_limit=2))
    assert [i.title for i in result.items] == ["Data analyst internship new", "Data analyst internship old"]


def test_duplicate_board_retains_distinct_routes():
    result = fetch(lambda _: httpx.Response(200, json={"jobs": [job("a")]}),
                   BOARD, BOARD, dict(BOARD, profile="early-career-opportunities"))
    assert len(result.items) == 2
    assert {item.profile for item in result.items} == {None, "early-career-opportunities"}
    assert len({item.id for item in result.items}) == 1


def test_disabled_and_empty():
    def handler(request):
        raise AssertionError("disabled sources must not be requested")
    assert fetch(handler, dict(BOARD, enabled=False)).status == "empty"
    result = fetch(lambda _: httpx.Response(200, json={"jobs": []}), BOARD)
    assert result.status == "empty" and result.successful == 1


@pytest.mark.parametrize("payload", [[], {}, {"jobs": None}])
def test_invalid_response_reports_failure(payload):
    result = fetch(lambda _: httpx.Response(200, json=payload), BOARD)
    assert result.status == "failure"
    assert BOARD["board"] in result.failures


def test_rate_limit_retry_only_when_bounded():
    calls = []
    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"jobs": [job("a")]})
    assert fetch(handler, BOARD).status == "success"
    assert len(calls) == 2
    calls.clear()
    def slow(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"})
    assert fetch(slow, BOARD).status == "failure"
    assert len(calls) == 1


def test_redirect_not_followed():
    urls = []
    def handler(request):
        urls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://example.com/redirect"})
    assert fetch(handler, BOARD).status == "failure"
    assert len(urls) == 1


@pytest.mark.parametrize("data", [{"board": "../bad"}, {"board": "https://example.com"},
                                  {"board": ""}, {"board": "valid", "fetch_limit": 0},
                                  {"board": "valid", "employment_types": ["Other"]}])
def test_reject_incorrect_config(data):
    with pytest.raises(ValidationError):
        AshbyBoardConfig.model_validate(data)


def test_source_collector_integration_and_partial_failure():
    def handler(request):
        if request.url.path.endswith("/example-company"):
            return httpx.Response(200, json={"jobs": [job("a")]})
        return httpx.Response(503)

    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {"hackernews": {"enabled": False},
                    "ashby": [BOARD, {"board": "unavailable"}]},
    })
    assert config.sources.enabled_target_counts() == {"ashby": 2}
    assert "ashby" not in SourcesConfig().enabled_target_counts()

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            collector = SourceCollector(config, Console(file=StringIO()), get_icons())
            ((name, scraper),) = collector._scrapers(client)
            return await collector.fetch_source(name, scraper, SINCE)

    outcome = asyncio.run(run())
    assert outcome.source_name == "Ashby"
    assert outcome.status == "partial_failure"
    assert len(outcome.items) == 1
    assert set(outcome.failures) == {"unavailable"}


def test_dotted_board_name():
    assert AshbyBoardConfig(board="example.tech").board == "example.tech"


def test_regional_title_prefilter_allows_misclassified_interns():
    postings = [
        job("fulltime-intern", title="Corporate Development Intern",
            employmentType="FullTime", location="Shanghai", secondaryLocations=[]),
        job("foreign", title="Intern", location="Toronto", secondaryLocations=[]),
        job("senior", title="Senior Engineer", location="Shanghai", secondaryLocations=[]),
    ]
    cfg = dict(BOARD, title_keywords=["intern"], location_keywords=["shanghai"])
    result = fetch(lambda _: httpx.Response(200, json={"jobs": postings}), cfg)
    assert [item.title for item in result.items] == ["Corporate Development Intern"]
