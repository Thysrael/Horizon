import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
from bs4 import BeautifulSoup

from src.models import ContentItem, SourceType, TelegramChannelConfig, TelegramConfig
from src.processing.deduplication import merge_cross_source_duplicates
from src.scrapers.telegram import TelegramScraper


def _scraper() -> TelegramScraper:
    return TelegramScraper(TelegramConfig(), AsyncMock())


def test_parse_message_ignores_reply_preview_text() -> None:
    html = """
    <div class="tgme_widget_message" data-post="zaihuapd/42385">
      <div class="tgme_widget_message_bubble">
        <a class="tgme_widget_message_reply" href="https://t.me/zaihuapd/41026">
          <div class="tgme_widget_message_text js-message_reply_text" dir="auto">
            腾讯混元 Hy3 preview 模型发布并开源
          </div>
        </a>
        <div class="tgme_widget_message_text js-message_text" dir="auto">
          <b>腾讯混元 Hy3 正式发布：幻觉率减半，任务解决率升至 90%</b><br/>
          <br/>
          腾讯混元今日正式发布 Hy3 模型。<br/>
          <br/>
          <a href="https://huggingface.co/tencent/Hunyuan-Hy3">Huggingface</a>
        </div>
        <a class="tgme_widget_message_date" href="https://t.me/zaihuapd/42385">
          <time datetime="2026-07-06T10:09:00+00:00">10:09</time>
        </a>
      </div>
    </div>
    """
    msg = BeautifulSoup(html, "html.parser").select_one("div.tgme_widget_message")

    item = _scraper()._parse_message(
        msg,
        TelegramChannelConfig(channel="zaihuapd"),
        datetime(2026, 7, 6, 0, 0, tzinfo=timezone.utc),
    )

    assert item is not None
    assert item.title == "腾讯混元 Hy3 正式发布：幻觉率减半，任务解决率升至 90%"
    assert item.content is not None
    assert "preview 模型发布" not in item.content
    assert "正式发布 Hy3 模型" in item.content
    assert str(item.url) == item.metadata["msg_url"] == "https://telegram.me/zaihuapd/42385"
    assert item.metadata["external_url"] == "https://huggingface.co/tencent/Hunyuan-Hy3"


_CHANNEL_HTML = """
    <div class="tgme_widget_message" data-post="channel/1">
      <div class="tgme_widget_message_text js-message_text">Hello<br/>world</div>
      <time datetime="2026-07-06T10:00:00+00:00">10:00</time>
    </div>
"""


def _fetch(handler, *channels, **options):
    async def run():
        config = TelegramConfig(channels=[TelegramChannelConfig(channel=name, **options) for name in channels])
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TelegramScraper(config, client).fetch(datetime(2026, 7, 6, tzinfo=timezone.utc))

    return asyncio.run(run())


def test_fetch_channel_uses_alternate_domain_after_dns_failure() -> None:
    requested_hosts = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requested_hosts.append(request.url.host)
        if request.url.host == "telegram.me":
            raise httpx.ConnectError("Name or service not known", request=request)
        return httpx.Response(200, text=_CHANNEL_HTML)

    result = _fetch(handler, "channel")

    assert requested_hosts == ["telegram.me", "telegram.dog"]
    assert [item.title for item in result.items] == ["Hello world"]
    assert result.items[0].metadata["external_url"] is None
    assert result.status == "success"


@pytest.mark.parametrize("channels,status,titles", [
    (["group"], "failure", []),
    (["group", "channel"], "partial_failure", ["Hello world"]),
    (["quiet"], "empty", []),
])
def test_fetch_distinguishes_landing_pages_from_channel_previews(channels, status, titles):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/s/group":
            return httpx.Response(302, headers={"Location": "https://t.me/group"})
        if request.url.path == "/group":
            return httpx.Response(200, text='<div class="tgme_page">Group</div>')
        if request.url.path == "/s/quiet":
            return httpx.Response(200, text='<section class="tgme_channel_history"></section>')
        assert request.url.path == "/s/channel"
        return httpx.Response(200, text=_CHANNEL_HTML)

    result = _fetch(handler, *channels)
    assert result.status == status
    assert [item.title for item in result.items] == titles
    if "group" in channels:
        assert "public channel" in result.failures["group"]


def test_fetch_reports_failure_when_all_telegram_endpoints_fail() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Name or service not known", request=request)

    result = _fetch(handler, "channel")
    assert result.status == "failure"
    assert "All Telegram endpoints failed" in result.failures["channel"]


def _history(posts):
    """Serve posts as {id: timestamp} in pages of two, linked like Telegram's preview."""
    requested = []

    def handler(request: httpx.Request) -> httpx.Response:
        before = request.url.params.get("before")
        requested.append(before)
        page = [post for post in sorted(posts) if before is None or post < int(before)][-2:]
        html = "".join(
            f'<div class="tgme_widget_message" data-post="channel/{post}">'
            f'<div class="tgme_widget_message_text js-message_text">Post {post}</div>'
            f'<time datetime="{posts[post]}"></time></div>'
            for post in page
        )
        if page and page[0] > min(posts):
            html = f'<a class="tme_messages_more" data-before="{page[0]}"></a>' + html
        if page and page[-1] < max(posts):
            html += f'<a class="tme_messages_more" data-after="{page[-1]}"></a>'
        return httpx.Response(200, text=html)

    return handler, requested


def _post_ids(result):
    return sorted(int(item.id.rsplit(":", 1)[1]) for item in result.items)


@pytest.mark.parametrize("fetch_limit,expected,cursors", [
    (2, [5, 6], [None]),
    (3, [4, 5, 6], [None, "5"]),
    (50, [1, 2, 3, 4, 5, 6], [None, "5", "3"]),
])
def test_fetch_follows_older_pages_up_to_fetch_limit(fetch_limit, expected, cursors):
    handler, requested = _history({post: "2026-07-06T10:00:00+00:00" for post in range(1, 7)})
    result = _fetch(handler, "channel", fetch_limit=fetch_limit)
    assert result.status == "success"
    assert _post_ids(result) == expected
    assert requested == cursors


def test_overlapping_preview_with_stalled_cursor_stops_without_duplicates():
    calls = []

    def handler(request):
        calls.append(request.url.params.get("before"))
        page = _CHANNEL_HTML.replace("channel/1", "channel/2")
        if calls[-1]:
            page = _CHANNEL_HTML + page
        return httpx.Response(200, text='<a class="tme_messages_more" data-before="2"></a>' + page)

    result = _fetch(handler, "channel", fetch_limit=10)
    assert calls == [None, "2"]
    assert _post_ids(result) == [1, 2]


def test_fetch_stops_at_the_start_of_the_collection_window():
    posts = {post: "2026-07-06T10:00:00+00:00" for post in range(4, 7)}
    posts |= {post: "2026-07-05T10:00:00+00:00" for post in range(1, 4)}
    handler, requested = _history(posts)
    result = _fetch(handler, "channel", fetch_limit=50)
    assert _post_ids(result) == [4, 5, 6]
    assert requested == [None, "5"]


def test_fetch_keeps_newer_posts_when_an_older_page_fails():
    history, _ = _history({post: "2026-07-06T10:00:00+00:00" for post in range(1, 7)})

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503) if "before" in request.url.params else history(request)

    result = _fetch(handler, "channel", fetch_limit=50)
    assert result.status == "partial_failure"
    assert _post_ids(result) == [5, 6]
    assert "503" in result.failures["channel"]


def test_canonical_link_uses_hosts_instead_of_telegram_text():
    cfg = TelegramChannelConfig(channel="example")
    scraper = TelegramScraper(TelegramConfig(channels=[cfg]), AsyncMock())
    message = BeautifulSoup('''
      <div data-post="example/1"><time datetime="2030-01-01T00:00:00Z"></time>
      <div class="tgme_widget_message_text js-message_text">Article
        <a href="http://[broken">Malformed publisher link</a>
        <a href="https://example.org:bad/path">Invalid port</a>
        <a href="https://t.me/other/1">Channel link</a>
        <a href="https://telegram.me/other/2">Forwarded channel</a>
        <a href="https://example.org/t.me-analysis">Publisher article</a>
        <a href="https://example.org/footer">Footer</a>
      </div></div>''', "html.parser").div
    item = scraper._parse_message(message, cfg, datetime(2029, 1, 1, tzinfo=timezone.utc))
    assert str(item.url) == "https://telegram.me/example/1"
    assert item.metadata["external_url"] == "https://example.org/t.me-analysis"


def test_shared_footer_keeps_both_posts_and_the_rss_article_separate() -> None:
    html = "".join(
        f"""
        <div class="tgme_widget_message" data-post="news/{number}">
          <div class="tgme_widget_message_text js-message_text">
            {title}<br/><a href="https://example.org/daily">Daily digest</a>
          </div>
          <time datetime="2026-07-06T10:00:00Z"></time>
        </div>
        """
        for number, title in enumerate(["First story", "Second story"], start=1)
    )
    posts = _fetch(lambda request: httpx.Response(200, text=html), "news").items
    article = ContentItem(
        id="rss:news:daily",
        source_type=SourceType.RSS,
        title="Daily digest",
        url="https://example.org/daily",
        published_at=datetime(2026, 7, 6, tzinfo=timezone.utc),
    )

    items = merge_cross_source_duplicates([*posts, article])
    assert [str(item.url) for item in items] == [
        "https://telegram.me/news/1",
        "https://telegram.me/news/2",
        "https://example.org/daily",
    ]


def test_rate_limit_retries_before_switching_domain(scraper_sleep):
    requests = []

    def handler(request):
        requests.append(request)
        if request.url.host == "telegram.me":
            return httpx.Response(429, headers={"Retry-After": "7"})
        if request.url.host == "telegram.dog":
            return httpx.Response(429, headers={"Retry-After": "3600"})
        return httpx.Response(200, text="<html><body>No posts</body></html>")

    result = _fetch(handler, "example")
    assert result.status == "empty"
    assert result.successful == 1
    scraper_sleep.assert_awaited_once_with(7)
    assert [request.url.host for request in requests] == ["telegram.me", "telegram.me", "telegram.dog", "t.me"]
    first, retry = requests[:2]
    assert (first.url, first.headers) == (retry.url, retry.headers)
    assert first.extensions["timeout"]["read"] == retry.extensions["timeout"]["read"] == 120
