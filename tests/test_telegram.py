import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
from bs4 import BeautifulSoup

from src.models import TelegramChannelConfig, TelegramConfig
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
    assert str(item.url) == "https://huggingface.co/tencent/Hunyuan-Hy3"


def test_parse_channel_html_keeps_supported_messages() -> None:
    html = """
    <div class="tgme_widget_message" data-post="channel/1">
      <div class="tgme_widget_message_text js-message_text">Hello<br/>world</div>
      <time datetime="2026-07-06T10:00:00+00:00">10:00</time>
    </div>
    """
    cfg = TelegramChannelConfig(channel="channel", fetch_limit=10)

    items = _scraper()._parse_channel_html(
        html,
        cfg,
        datetime(2026, 7, 6, 0, 0, tzinfo=timezone.utc),
    )

    assert len(items) == 1
    assert items[0].title == "Hello world"


def test_fetch_channel_uses_alternate_domain_after_dns_failure() -> None:
    requested_hosts = []
    html = """
    <div class="tgme_widget_message" data-post="channel/1">
      <div class="tgme_widget_message_text js-message_text">Hello</div>
      <time datetime="2026-07-06T10:00:00+00:00">10:00</time>
    </div>
    """

    async def handler(request: httpx.Request) -> httpx.Response:
        requested_hosts.append(request.url.host)
        if request.url.host == "telegram.me":
            raise httpx.ConnectError("Name or service not known", request=request)
        return httpx.Response(200, text=html, request=request)

    async def fetch_items():  # type: ignore[no-untyped-def]
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            scraper = TelegramScraper(
                TelegramConfig(channels=[TelegramChannelConfig(channel="channel")]),
                client,
            )
            return await scraper.fetch(datetime(2026, 7, 6, 0, 0, tzinfo=timezone.utc))

    result = asyncio.run(fetch_items())

    assert requested_hosts == ["telegram.me", "telegram.dog"]
    assert len(result.items) == 1
    assert result.status == "success"


@pytest.mark.parametrize("channels,status,titles", [
    (["group"], "failure", []),
    (["group", "news"], "partial_failure", ["Update"]),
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
        assert request.url.path == "/s/news"
        return httpx.Response(200, text="""
            <div class="tgme_widget_message" data-post="news/1">
              <div class="tgme_widget_message_text js-message_text">Update</div>
              <time datetime="2026-07-06T10:00:00+00:00"></time>
            </div>
        """)

    async def run():
        config = TelegramConfig(channels=[TelegramChannelConfig(channel=name) for name in channels])
        since = datetime.fromisoformat("2026-07-06T00:00:00Z")
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TelegramScraper(config, client).fetch(since)

    result = asyncio.run(run())
    assert result.status == status
    assert [item.title for item in result.items] == titles
    if "group" in channels:
        assert "public channel" in result.failures["group"]


def test_fetch_reports_failure_when_all_telegram_endpoints_fail() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Name or service not known", request=request)

    async def fetch_items():  # type: ignore[no-untyped-def]
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            scraper = TelegramScraper(
                TelegramConfig(channels=[TelegramChannelConfig(channel="channel")]),
                client,
            )
            return await scraper.fetch(datetime(2026, 7, 6, 0, 0, tzinfo=timezone.utc))

    result = asyncio.run(fetch_items())
    assert result.status == "failure"
    assert "All Telegram endpoints failed" in result.failures["channel"]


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
      </div></div>''', "html.parser").div
    item = scraper._parse_message(message, cfg, datetime(2029, 1, 1, tzinfo=timezone.utc))
    assert str(item.url) == "https://example.org/t.me-analysis"


@pytest.mark.parametrize("header,expected", [
    ("7", 7),
    ("Mon, 01 Jan 2029 00:00:07 GMT", 7),
    ("Sun, 31 Dec 2028 23:59:00 GMT", 0),
    ("try later", 5),
])
def test_retry_after_supports_delay_and_http_date(header, expected, monkeypatch):
    import src.scrapers.telegram as module

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2029, 1, 1, tzinfo=timezone.utc)

    monkeypatch.setattr(module, "datetime", Clock)
    sleep = AsyncMock()
    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    requests = []

    def handler(request):
        requests.append(request)
        if len(requests) <= 2:
            return httpx.Response(429, headers={"Retry-After": header})
        return httpx.Response(200, text="<html><body>No posts</body></html>")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            cfg = TelegramChannelConfig(channel="example")
            return await TelegramScraper(TelegramConfig(channels=[cfg]), client).fetch(
                datetime(2026, 1, 1, tzinfo=timezone.utc),
            )

    result = asyncio.run(run())
    assert result.status == "empty"
    assert result.successful == 1
    sleep.assert_awaited_once_with(expected)
    assert [request.url.host for request in requests] == ["telegram.me", "telegram.me", "telegram.dog"]
