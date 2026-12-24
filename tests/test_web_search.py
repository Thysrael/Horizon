"""web_search only returns results the summarizer can link."""
import asyncio

import pytest

from src.processing.tools import WebSearchTool

_RELATIVE = {"title": "redirect", "href": "/go/v1/AT5gJRYJ", "body": ""}


def _absolute(n: int) -> dict[str, str]:
    return {"title": f"page {n}", "href": f"https://example.com/{n}", "body": "text"}


def _search(monkeypatch, *answers):
    """Run the tool against a DDGS that returns these answers, one per call."""
    calls = []

    class FakeDDGS:
        def __init__(self, **kwargs):
            pass

        def text(self, query, max_results):
            calls.append(max_results)
            return answers[len(calls) - 1]

    monkeypatch.setattr("src.processing.tools.DDGS", FakeDDGS)
    results = asyncio.run(WebSearchTool().execute({"query": "q"}))
    # Over-fetching is what leaves absolute links to choose from.
    assert all(requested == 10 for requested in calls)
    return [r["url"] for r in results], len(calls)


@pytest.mark.parametrize("answers,urls,calls", [
    ([[_RELATIVE, _absolute(1), _RELATIVE, _absolute(2), _absolute(3), _absolute(4)]],
     [f"https://example.com/{n}" for n in (1, 2, 3)], 1),
    ([[_RELATIVE] * 3, [_absolute(1)]], ["https://example.com/1"], 2),
    ([[_RELATIVE] * 3, []], [], 2),
    ([[]], [], 1),
    ([[{"href": "http://"}, {"href": "HTTPS://Example.com/a"}]], ["HTTPS://Example.com/a"], 1),
    ([[{"href": "javascript:alert(1)"}, {"href": "ftp://example.com/"}, {"href": None}, {}, _absolute(1)]],
     ["https://example.com/1"], 1),
    ([[{"href": " https://example.com/1\n"}]], ["https://example.com/1"], 1),
], ids=["relative_links_are_skipped", "all_relative_is_retried", "nothing_absolute", "no_results",
        "unlinkable_is_skipped", "other_schemes_and_missing_links_are_skipped", "padding_is_stripped"])
def test_web_search_returns_absolute_links_only(monkeypatch, answers, urls, calls) -> None:
    assert _search(monkeypatch, *answers) == (urls, calls)


def test_web_search_returns_nothing_when_the_retry_raises(monkeypatch) -> None:
    class FailingSecondTime:
        calls = 0

        def __init__(self, **kwargs):
            pass

        def text(self, query, max_results):
            FailingSecondTime.calls += 1
            if FailingSecondTime.calls > 1:
                raise RuntimeError("rate limited")
            return [_RELATIVE]

    monkeypatch.setattr("src.processing.tools.DDGS", FailingSecondTime)

    assert asyncio.run(WebSearchTool().execute({"query": "q"})) == []
    assert FailingSecondTime.calls == 2


@pytest.mark.parametrize("seconds_per_answer,timeouts", [(40, [60, 20]), (70, [60])],
                         ids=["retry_gets_the_time_left", "no_retry_after_the_deadline"])
def test_web_search_attempts_share_the_search_timeout(monkeypatch, seconds_per_answer, timeouts) -> None:
    clock, seen = [0.0], []

    class SlowRedirects:
        def __init__(self, **kwargs):
            seen.append(kwargs["timeout"])

        def text(self, query, max_results):
            clock[0] += seconds_per_answer
            return [_RELATIVE]

    monkeypatch.setattr("src.processing.tools.DDGS", SlowRedirects)
    monkeypatch.setattr("src.processing.tools.monotonic", lambda: clock[0])
    monkeypatch.setenv("HORIZON_WEB_SEARCH_TIMEOUT", "60")

    assert asyncio.run(WebSearchTool().execute({"query": "q"})) == []
    assert seen == timeouts
