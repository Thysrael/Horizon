"""Offline tests for Zhihu's quota, hot-list and search envelopes."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import ValidationError

from src.common.environment import workspace_environment
from src.models import Comment, SourcesConfig, SourceType
from src.scrapers.collector import sub_source_label
from src.scrapers.zhihu import ZhihuScraper


SINCE = datetime(2027, 1, 1, tzinfo=UTC)
HOT = {"type": "hot_list"}
SEARCH = {"type": "search", "query": "AI Agent"}
SECRET = "test-zhihu-secret"


def _quota(hot=2, searches=10):
    return {"Code": 0, "Data": [
        {"APIID": "hot_list", "RemainingQuota": hot},
        {"APIID": "zhihu_search", "RemainingQuota": searches},
    ]}


def _listing(*items):
    return {"Code": 0, "Data": {"Items": list(items)}}


def _answer(**overrides):
    return {
        "Title": "一个 <em>Agent</em> 问题", "ContentType": "Answer", "ContentID": "123",
        "Url": "https://www.zhihu.com/question/42/answer/123?utm_source=zhihu",
        "ContentText": "<p>回答 &amp; 观点</p>", "AuthorName": "作者",
        "CreateTime": int(SINCE.timestamp()), "EditTime": int(SINCE.timestamp()) + 60,
        "VoteUpCount": 10, "CommentCount": 30, "CommentInfoList": [
            {"Content": "<em>精选</em>评论"}, {"Content": "另一条"},
        ],
        **overrides,
    }


@pytest.fixture(autouse=True)
def no_real_secret(monkeypatch):
    monkeypatch.delenv("ZHIHU_ACCESS_SECRET", raising=False)


def _fetch(targets, *replies, secret=SECRET):
    requests = []
    responses = iter(replies)

    def handler(request):
        requests.append(request)
        assert request.url.host == "developer.zhihu.com"
        assert request.headers["authorization"] == f"Bearer {secret}"
        assert request.headers["x-request-timestamp"].isdigit()
        assert secret not in str(request.url)
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, httpx.Response):
            return response
        return httpx.Response(200, json=response)

    async def run():
        config = SourcesConfig(zhihu=targets)
        with workspace_environment({"ZHIHU_ACCESS_SECRET": secret}):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
                result = await ZhihuScraper(config.zhihu, client).fetch(SINCE)
                assert "authorization" not in client.headers
                return result

    result = asyncio.run(run())
    assert len(requests) == len(replies)
    assert SECRET not in str(result)
    return result, requests


def test_hot_list_uses_daily_snapshot_identity_and_shares_requests():
    chart = _listing(
        {"Title": "问题", "Summary": "<p>热榜摘要</p>", "Url": "https://www.zhihu.com/question/42?utm_id=a"},
        {"Title": "文章", "Summary": "", "Url": "https://zhuanlan.zhihu.com/p/43"},
    )
    result, requests = _fetch([
        {**HOT, "fetch_limit": 1, "profile": "news", "category": "hot"},
        {**HOT, "fetch_limit": 2, "profile": "other"},
    ], _quota(hot=1), chart)
    assert [r.url.path for r in requests] == ["/api/v1/quota", "/api/v1/content/hot_list"]
    assert requests[0].url.params["APIIDs"] == "hot_list"
    assert requests[1].url.params["Limit"] == "2"
    first, same, second = result.items
    assert first.id == same.id == f"zhihu:hot_list:{first.fetched_at.date()}:www.zhihu.com/question/42"
    assert first.profile == "news" and same.profile == "other"
    assert first.metadata["category"] == "hot" and first.metadata["snapshot"]
    assert first.published_at == first.fetched_at and first.content == "热榜摘要"
    assert sub_source_label(first) == "知乎热榜"
    assert second.metadata["rank"] == 2 and second.content is None


def test_search_respects_creation_time_votes_and_comment_limit():
    result, requests = _fetch([{**SEARCH, "min_votes": 10, "fetch_comments": 1, "category": "ai"}],
        _quota(), _listing(
            _answer(CreateTime=int(SINCE.timestamp()) - 1),  # Recent edit, old answer
            _answer(VoteUpCount=9),
            _answer(Url="not a link"),
            _answer(CreateTime=None, EditTime=None),
            _answer(),
        ))
    assert requests[1].url.path == "/api/v1/content/zhihu_search"
    assert dict(requests[1].url.params) == {"Query": "AI Agent", "Count": "10"}
    [item] = result.items
    assert item.id == "zhihu:answer:123" and item.published_at == SINCE
    assert item.source_type == SourceType.ZHIHU and item.author == "作者"
    assert item.title == "一个 Agent 问题" and item.content == "回答 & 观点"
    assert str(item.url) == _answer()["Url"]
    assert sub_source_label(item) == "search:AI Agent"
    assert item.metadata["score"] == 10 and item.metadata["num_comments"] == 30
    assert item.metadata["category"] == "ai"
    assert item.comments == [Comment(text="精选评论", source_type=SourceType.ZHIHU)]


def test_search_deduplicates_within_profile_and_reserves_quota_per_query():
    article = _answer(ContentType="Article", CreateTime=None)
    result, requests = _fetch([
        {**SEARCH, "profile": "one", "fetch_comments": 0},
        {**SEARCH, "query": "  AI Agent  ", "profile": "two"},
        {**SEARCH, "query": "Agent", "profile": "one"},
        {**SEARCH, "query": "skip"},
    ], _quota(searches=2), _listing(article), _listing(article))
    assert [r.url.params["Query"] for r in requests[1:]] == ["AI Agent", "Agent"]
    assert result.status == "partial_failure" and set(result.failures) == {"search:skip"}
    one, two = result.items
    assert one.id == two.id == "zhihu:article:123"
    assert one.published_at == SINCE + timedelta(minutes=1)
    assert one.profile == "one" and two.profile == "two"
    assert not one.comments and len(two.comments) == 2


def test_exhausted_hot_list_does_not_block_search_or_treat_filtered_as_failure():
    result, requests = _fetch([HOT, SEARCH], _quota(hot=0), _listing(_answer(CreateTime=1)))
    assert requests[1].url.path.endswith("/zhihu_search")
    assert result.successful == 1 and result.items == []
    assert result.status == "partial_failure" and set(result.failures) == {"hot_list"}


@pytest.mark.parametrize("quota", [
    httpx.Response(401, text=SECRET), httpx.Response(302, headers={"Location": "https://example.org/"}),
    httpx.Response(200, text="not JSON"), httpx.ReadTimeout(SECRET),
    {"Code": 20001, "Message": SECRET}, {"Code": 0, "Data": None}, _quota(searches=0),
])
def test_unverified_quota_never_spends_a_request_or_exposes_credentials(quota):
    result, _ = _fetch([SEARCH], quota)
    assert result.status == "failure"


@pytest.mark.parametrize("failure", [
    httpx.Response(429), {"Code": 30001, "Message": SECRET}, {"Code": 0, "Data": {}},
])
def test_content_failure_does_not_repeat_or_discard_other_targets(failure):
    result, _ = _fetch([HOT, SEARCH], _quota(), failure, _listing(_answer()))
    assert result.status == "partial_failure" and len(result.items) == 1
    assert set(result.failures) == {"hot_list"}


def test_disabled_and_missing_credentials():
    assert _fetch([{**HOT, "enabled": False}], secret="")[0].status == "empty"
    result, _ = _fetch([HOT], secret=" ")
    assert "ZHIHU_ACCESS_SECRET" in result.failures["credentials"]


def test_zhihu_profile_filter_and_limits():
    sources = SourcesConfig(zhihu=[{**HOT, "profile": "news"}, {**SEARCH, "profile": ["ml", "tech"]}])
    assert sources.enabled_target_counts()["zhihu"] == 2
    assert sources.for_profile("ml").zhihu == [sources.zhihu[1]]
    assert "zhihu" not in sources.for_profile("other").enabled_target_counts()
    for invalid in ({**HOT, "fetch_limit": 31}, {**SEARCH, "query": " "}, {**SEARCH, "fetch_limit": 11}):
        with pytest.raises(ValidationError):
            SourcesConfig(zhihu=[invalid])
