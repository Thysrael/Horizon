"""Unit tests for webhook notification service."""

import asyncio
import json
import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
from pydantic import ValidationError
from rich.console import Console

from src.common.url_security import UnsafeURLError
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentArtifact,
    ContentBlock,
    ContentItem,
    ProcessingResult,
    SourceType,
    WebhookConfig,
)
from src.services.webhook import (
    WebhookNotifier,
    WebhookDeliveryResult,
    WebhookDeliveryStatus,
    _format_markdown_for_webhook,
    _prepare_variables_for_body,
    _render,
    _truncate,
    _isjson,
    _extract_headers,
    redact_headers,
    redact_url,
)
from src.ai.summarizer import DailySummarizer

_TEST_URL_ENV = "TEST_WEBHOOK_URL"
_TEST_URL = "https://example.com/webhook"


@pytest.fixture
def webhook_dns(monkeypatch):
    """Keep URL validation active without resolving the test host over the network."""
    async def resolve(hostname, port):
        assert hostname == "example.com"
        return {"93.184.216.34"}

    monkeypatch.setattr("src.common.url_security._resolve_hostname", resolve)


# ── Template variable replacement ──


@pytest.mark.parametrize("template, variables, expected", [
    ("#{name} · #{date}", {"name": "Horizon", "date": "today"}, "Horizon · today"),
    ("Hello #{unknown}", {"name": "Horizon"}, "Hello #{unknown}"),
    ("", {"date": "2026-04-24"}, ""),
    ("Hello #{name}", {}, "Hello #{name}"),
    ("#{count} items, #{time} seconds", {"count": 15, "time": 30}, "15 items, 30 seconds"),
    ('{"text": "#{summary}"}', {"summary": "Line 1\nLine 2"}, '{"text": "Line 1\nLine 2"}'),
    ({"title": "Horizon #{date}", "count": "#{n} items"}, {"date": "today", "n": 15},
     {"title": "Horizon today", "count": "15 items"}),
    (["#{date}", "#{result}", "static"], {"date": "today", "result": "success"}, ["today", "success", "static"]),
    ({"key": "#{unknown}"}, {"name": "test"}, {"key": "#{unknown}"}),
], ids=[
    "multiple", "unknown", "empty-template", "empty-vars", "numeric", "multiline", "dict", "list", "unknown-in-dict",
])
def test_render(template, variables, expected):
    assert _render(template, variables) == expected


class TestStructuredTemplates:
    def test_nested_dict(self):
        obj = {
            "msg_type": "interactive",
            "card": {
                "schema": "2.0",
                "header": {"title": "Horizon #{date}"},
                "body": {"elements": [{"tag": "markdown", "content": "#{summary}"}]},
            },
        }
        variables = {"date": "2026-04-24", "summary": "## AI News\nLine 1"}
        result = _render(obj, variables)
        assert result["card"]["header"]["title"] == "Horizon 2026-04-24"
        assert result["card"]["body"]["elements"][0]["content"] == "## AI News\nLine 1"

    def test_non_string_values_preserved(self):
        obj = {"count": 10, "flag": True, "extra": None, "text": "#{date}"}
        variables = {"date": "2026-04-24"}
        result = _render(obj, variables)
        assert result["count"] == 10
        assert result["flag"] is True
        assert result["extra"] is None
        assert result["text"] == "2026-04-24"

    def test_summary_with_quotes_safely_replaced(self):
        """Verify that quotes in summary don't break the JSON structure."""
        obj = {"content": "#{summary}"}
        summary = 'AI called "GPT-5" is great'
        result = _render(obj, {"summary": summary})
        # When serialized to JSON, the quotes should be properly escaped
        serialized = json.dumps(result)
        parsed_back = json.loads(serialized)
        assert parsed_back["content"] == summary


@pytest.mark.parametrize(
    "value, limit, expected",
    [
        ("", 10, ""),
        ("hello", 100, "hello"),
        ("aaa---bbb---ccc", 10, "aaa---bbb"),
        ("aaa---bbb", 9, "aaa---bbb"),
        ("aaa---bbb", 8, "aaa"),
        # Keep the first segment even when it exceeds the limit.
        ("abcdefghij---xyz", 5, "abcdefghij"),
        ("abcdefghij", 5, "abcdefghij"),
    ],
)
def test_truncate_keeps_whole_segments(value, limit, expected):
    assert _truncate(value, limit=limit, split="---") == expected


@pytest.mark.parametrize("template, expected", [
    ("#{summary}", "aaa---bbb---ccc"),
    ("#{summary?limit=10&split=---}", "aaa---bbb"),
    ("#{summary?limit=100&split=---}", "aaa---bbb---ccc"),
    ("#{unknown?limit=5&split=---}", "#{unknown?limit=5&split=---}"),
    ({"content": "#{summary?limit=10&split=---}", "title": "#{date}"},
     {"content": "aaa---bbb", "title": "today"}),
    ("#{date}: #{summary?limit=20&split=---}", "today: aaa---bbb---ccc"),
])
def test_render_placeholder_parameters(template, expected):
    assert _render(template, {"summary": "aaa---bbb---ccc", "date": "today"}) == expected


class TestWebhookMarkdownFormatting:
    def test_details_references_are_flattened_for_webhook(self):
        summary = """## Item

<a id="item-1"></a>
<details><summary>参考链接</summary>
<ul>
<li><a href="https://example.com/a">Example A</a></li>
<li><a href="https://example.com/b">Example B</a></li>
</ul>
</details>
"""

        result = _format_markdown_for_webhook(summary)

        assert "<details>" not in result
        assert "<summary>" not in result
        assert '<a id="item-1"></a>' not in result
        assert "**参考链接**" in result
        assert "- [Example A](https://example.com/a)" in result
        assert "- [Example B](https://example.com/b)" in result

    @pytest.mark.parametrize("href, label, expected", [
        ("javascript:alert(1)", "click [me](https://evil.example)", r"click \[me\]\(https://evil.example\)"),
        ("https://safe.example/) [bad](javascript:alert(1))", "click", "click"),
        ("https://en.wikipedia.org/wiki/Colossus_(supercomputer)", "Colossus",
         "[Colossus](https://en.wikipedia.org/wiki/Colossus_(supercomputer))"),
    ], ids=["unsafe", "malformed", "balanced-parentheses"])
    def test_reference_link_rendering(self, href, label, expected):
        summary = (
            '<details><summary>References</summary><ul>'
            f'<li><a href="{href}">{label}</a></li></ul></details>'
        )
        assert _format_markdown_for_webhook(summary) == f"**References**\n\n- {expected}"

    def test_prepare_variables_changes_summary_for_any_post_body(self):
        summary = "<details><summary>References</summary><ul><li>Plain item</li></ul></details>"
        variables = {"summary": summary, "date": "2026-04-24"}
        body = {"text": "#{summary}"}

        result = _prepare_variables_for_body(body, variables)

        assert result is not variables
        assert result["summary"] == "**References**\n\n- Plain item"
        assert variables["summary"] == summary

    def test_prepare_variables_keeps_summary_unchanged_without_body(self):
        summary = "<details><summary>References</summary><ul><li>Plain item</li></ul></details>"
        variables = {"summary": summary}

        result = _prepare_variables_for_body(None, variables)

        assert result is variables
        assert result["summary"] == summary


class TestWebhookPreview:
    def test_build_preview_uses_same_summary_formatting_as_send_path(self, monkeypatch):
        monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body={
                "msg_type": "interactive",
                "card": {
                    "body": {
                        "elements": [{"tag": "markdown", "content": "#{summary}"}]
                    },
                },
            },
        )
        notifier = WebhookNotifier(config)

        preview = notifier.build_preview(
            {
                "summary": '<details><summary>References</summary><ul><li><a href="https://example.com">Example</a></li></ul></details>',
            }
        )

        assert preview["url"] == _TEST_URL
        assert "**References**" in preview["body"]
        assert "<details>" not in preview["body"]

    def test_build_preview_overrides_body_and_content_type(self, monkeypatch):
        monkeypatch.setenv(_TEST_URL_ENV, "https://example.com/webhook?token=secret")
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body={"content": "configured"},
            headers="Authorization: Bearer secret\nX-Trace: ok\ncontent-type: text/plain",
        )
        notifier = WebhookNotifier(config)

        preview = notifier.build_preview(
            {
                "_request_body_override": {"content": "override"},
            }
        )

        parsed = json.loads(preview["body"])
        assert parsed["content"] == "override"
        assert preview["url"] == _TEST_URL
        assert preview["headers"] == {
            "Authorization": "<redacted>",
            "X-Trace": "ok",
            "Content-Type": "application/json",
        }


class TestCollapsibleLayoutOtherMessages:
    @pytest.mark.parametrize("platform", ["feishu", "lark"])
    def test_failure_notification_posts_card_without_request_body(
        self, platform, monkeypatch
    ):
        """The documented collapsible config has no request_body."""
        monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
        notifier = WebhookNotifier(
            WebhookConfig(
                enabled=True,
                url_env=_TEST_URL_ENV,
                platform=platform,
                layout="collapsible",
            )
        )
        request = AsyncMock(return_value=httpx.Response(200, json={"code": 0}))
        monkeypatch.setattr("src.services.webhook.safe_request", request)

        asyncio.run(notifier.send_failure("2026-04-24", 'boom "quoted"'))

        assert request.call_args.args[1] == "POST"
        body = json.loads(request.call_args.kwargs["content"])
        assert body["msg_type"] == "interactive"
        assert body["card"]["header"]["title"]["content"] == "Horizon generation failed"
        assert body["card"]["body"]["elements"] == [
            {"tag": "markdown", "content": 'generation failed: boom "quoted"'}
        ]

    def test_configured_request_body_still_used_without_override(self, monkeypatch):
        monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
        notifier = WebhookNotifier(
            WebhookConfig(
                enabled=True,
                url_env=_TEST_URL_ENV,
                platform="feishu",
                layout="collapsible",
                request_body={"content": "#{summary}"},
            )
        )

        preview = notifier.build_preview({"summary": "hello"})

        assert json.loads(preview["body"]) == {"content": "hello"}


# ── JSON prefix detection ──


@pytest.mark.parametrize("body,expected", [
    ('{"key": "value"}', True), ("[1, 2, 3]", True), ('  {"key": 1}', True),
    ("hello world", False), ("key=value&foo=bar", False), ("", False),
])
def test_json_prefix_detection(body, expected):
    assert _isjson(body) is expected


# ── Header parsing ──


@pytest.mark.parametrize("raw, expected", [
    ("Content-Type: application/json", {"Content-Type": "application/json"}),
    ("Authorization: Bearer abc\nX-Custom: value", {"Authorization": "Bearer abc", "X-Custom": "value"}),
    ("", {}),
    (None, {}),
    ("Key: val\n\nAnother: val2", {"Key": "val", "Another": "val2"}),
    ("NoColonHere\nValid: yes", {"Valid": "yes"}),
])
def test_extract_headers(raw, expected):
    assert _extract_headers(raw) == expected


class TestWebhookRedaction:
    def test_redact_url_removes_query_and_fragment(self):
        assert (
            redact_url("https://example.com/hook?token=secret#frag")
            == "https://example.com/hook"
        )

    def test_redact_url_hides_discord_webhook_token_in_path(self):
        assert redact_url(
            "https://discord.com/api/webhooks/123456789/secret-token?wait=true"
        ) == "https://discord.com/api/webhooks/123456789/<redacted>"

    def test_redact_url_hides_versioned_discord_webhook_token_in_path(self):
        assert redact_url(
            "https://discord.com/api/v10/webhooks/123456789/secret-token?wait=true"
        ) == "https://discord.com/api/v10/webhooks/123456789/<redacted>"

    def test_redact_url_hides_slack_incoming_webhook_path(self):
        assert redact_url(
            "https://hooks.slack.com/services/T000/B000/secret-token"
        ) == "https://hooks.slack.com/services/<redacted>"

    @pytest.mark.parametrize("domain", ["feishu.cn", "larksuite.com", "larkoffice.com"])
    def test_redact_feishu_and_lark_hooks(self, domain):
        prefix = f"https://open.{domain}/open-apis/bot/v2/hook/"
        assert redact_url(prefix + "secret?foo=bar#frag") == prefix + "<redacted>"

    @pytest.mark.parametrize("url", [
        "https://open.feishu.cn/docs/bot",
        "https://evilfeishu.cn/open-apis/bot/v2/hook/other",
    ])
    def test_unrelated_paths_are_unchanged(self, url):
        assert redact_url(url) == url

    @pytest.mark.parametrize("userinfo, host", [
        ("alice:secret", "example.com:8443"),
        ("secret", "example.com"),
        ("alice:secret", "[2001:db8::1]:8443"),
        ("alice:secret", "example.com:abc"),
        ("alice:secret", ""),
    ])
    def test_redact_embedded_credentials(self, userinfo, host):
        expected = f"https://<redacted>@{host}/hook" if host else "<redacted-url>"
        assert redact_url(f"https://{userinfo}@{host}/hook?token=q") == expected

    def test_redact_headers_masks_sensitive_values(self):
        assert redact_headers({"Authorization": "Bearer secret", "X-Trace": "ok"}) == {
            "Authorization": "<redacted>",
            "X-Trace": "ok",
        }


# ── WebhookNotifier ──


@pytest.mark.usefixtures("webhook_dns")
class TestWebhookNotifier:
    @pytest.mark.parametrize("enabled, status, warning", [
        (False, WebhookDeliveryStatus.DISABLED, "disabled"),
        (True, WebhookDeliveryStatus.SKIPPED, "not set"),
    ])
    def test_skipped_delivery_warns_without_sending(self, monkeypatch, enabled, status, warning):
        if enabled:
            monkeypatch.delenv(_TEST_URL_ENV, raising=False)
        else:
            monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
        notifier = WebhookNotifier(WebhookConfig(enabled=enabled, url_env=_TEST_URL_ENV))
        assert notifier.config.enabled is enabled
        if enabled:
            assert notifier.url is None
        notifier.console = MagicMock()
        with patch("httpx.AsyncClient") as client:
            result = asyncio.run(notifier.notify({"date": "2026-04-24"}))
        client.assert_not_called()
        assert result.status == status
        assert not result.sent
        notifier.console.print.assert_called_once()
        assert warning in str(notifier.console.print.call_args).lower()

    @pytest.fixture
    def send_request(self, monkeypatch):
        """Capture a single delivery without mocking httpx request construction."""
        def send(variables, *, url=_TEST_URL, **config):
            monkeypatch.setenv(_TEST_URL_ENV, url)
            notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV, **config))
            requests = []

            def handle(request):
                requests.append(request)
                return httpx.Response(204)

            client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
            with patch("httpx.AsyncClient", return_value=client):
                result = asyncio.run(notifier.notify(variables))
            assert result.sent, result.detail
            request, = requests
            return request

        return send

    def test_get_request_when_no_body(self, send_request):
        variables = {"date": "2026-04-24", "title": "R&D in C#", "item_url": "https://example.org/?a=1&b=2"}
        request = send_request(variables, url="https://example.com/#{date}?title=#{title}&url=#{item_url}")
        assert request.method == "GET" and not request.content
        assert request.url.path == "/2026-04-24"
        assert dict(request.url.params) == {"title": variables["title"], "url": variables["item_url"]}

    def test_url_placeholder_values_are_encoded(self, monkeypatch):
        monkeypatch.setenv(_TEST_URL_ENV, "https://example.com/#{date}?title=#{title}&text=#{summary?limit=20&split=---}&url=#{item_url}")
        notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV))
        title, summary = "R&D in C# and C++, 100% new", "# Today\n\nMore---dropped by the limit"
        url, _, _ = notifier._render_request_components({"date": "2026-04-24", "title": title, "summary": summary})
        assert urlsplit(url).path == "/2026-04-24"
        assert parse_qs(urlsplit(url).query) == {"title": [title], "text": ["# Today\n\nMore"]}
        assert url.endswith("&url=#{item_url}")

    @pytest.mark.parametrize("template, variables, expected", [
        ('{"msg_type":"post","content":"Horizon #{date} #{item_count} items"}',
         {"date": "2026-04-24", "item_count": 15}, "Horizon 2026-04-24 15 items"),
        ('{"content":"#{summary}"}', {"summary": "Daily report"}, "Daily report"),
        ({"content": "#{summary}"}, {"summary": 'AI called "GPT-5" is great'}, 'AI called "GPT-5" is great'),
    ], ids=["multiple-fields", "string-summary", "dict-escapes-quotes"])
    def test_post_json_body(self, send_request, template, variables, expected):
        request = send_request(variables, request_body=template)
        assert request.method == "POST"
        assert request.headers["Content-Type"] == "application/json"
        assert json.loads(request.content)["content"] == expected

    def test_post_json_string_escapes_placeholder_values(self, send_request):
        summary = '# Today\n\nAI called "GPT-5" is great, see C:\\new and R\\&D'
        request = send_request(
            {"important_items": 2, "summary": summary + "---omitted text"},
            request_body='{"count": #{important_items}, "text": "#{summary?limit=60&split=---}", "url": "#{item_url}"}',
        )
        assert request.headers["Content-Type"] == "application/json"
        assert json.loads(request.content) == {"count": 2, "text": summary, "url": "#{item_url}"}

    @pytest.mark.parametrize("template, summary, content_type", [
        ("#{summary}", '{"text": "line\\nbreak"}', "application/json"),
        ('{"data": #{summary}}', '{"text": "line\\nbreak"}', "application/json"),
        ("[Horizon] #{summary}", 'Line 1\nAI called "GPT-5"', "application/x-www-form-urlencoded"),
    ], ids=["json-value", "json-value-in-template", "text-in-brackets"])
    def test_post_string_sends_other_values_unescaped(self, send_request, template, summary, content_type):
        request = send_request({"summary": summary}, request_body=template)
        assert request.headers["Content-Type"] == content_type
        assert request.content.decode() == template.replace("#{summary}", summary)

    def test_post_form_content_type(self, send_request):
        variables = {"date": "2026-04-24", "result": "success"}
        request = send_request(variables, request_body="date=#{date}&result=#{result}")
        assert request.method == "POST"
        assert request.headers["Content-Type"] == "application/x-www-form-urlencoded"

    def test_post_form_preserves_placeholder_values(self, send_request):
        title = "R&D in C++"
        summary = "今日资讯\nA+B & x%20y"
        link = "https://example.org/?a=1&b=2"
        request = send_request(
            {"message_title": title, "summary": summary + "---omitted text", "item_url": link},
            request_body=(
                "title=#{message_title}&message=#{summary?limit=20&split=---}"
                "&url=#{item_url}&tag=AI+news"
            ),
        )
        assert parse_qs(request.content.decode(), keep_blank_values=True) == {
            "title": [title], "message": [summary], "url": [link], "tag": ["AI news"],
        }

    def test_post_raw_summary_that_looks_like_form_data(self, send_request):
        summary = "x=A+B & x%20y"
        request = send_request({"summary": summary}, request_body="#{summary}")
        assert request.content.decode() == summary

    def test_custom_headers(self, send_request):
        request = send_request({}, request_body={"key": "value"}, headers="X-Auth: token123\nX-Secret: abc")
        assert request.headers["X-Auth"] == "token123"
        assert request.headers["X-Secret"] == "abc"

    def test_post_request_with_nested_card(self, send_request):
        body = {
            "msg_type": "interactive",
            "card": {
                "schema": "2.0",
                "header": {"title": "Horizon #{date}"},
                "body": {"elements": [{"tag": "markdown", "content": "#{summary}"}]},
            },
        }
        request = send_request({"date": "2026-04-24", "summary": "## News\nLine 1"}, request_body=body)
        assert request.headers["Content-Type"] == "application/json"
        card = json.loads(request.content)["card"]
        assert card["header"]["title"] == "Horizon 2026-04-24"
        assert card["body"]["elements"][0]["content"] == "## News\nLine 1"

    def test_request_body_override_sends_post_without_configured_body(self, send_request):
        request = send_request({"_request_body_override": {"content": "override"}})
        assert request.method == "POST"
        assert json.loads(request.content) == {"content": "override"}


# ── Config model validation ──


class TestWebhookConfigModel:
    def test_default_values(self):
        config = WebhookConfig()
        assert config.enabled is False
        assert config.url_env is None
        assert config.request_body is None
        assert config.headers is None
        assert config.delivery == "summary"
        assert config.platform == "generic"
        assert config.layout == "markdown"
        assert config.fallback_layout == "markdown"

    @pytest.mark.parametrize("field,value", [
        ("delivery", "invalid_mode"),
        ("platform", "unknown_platform"),
        ("layout", "html"),
        ("fallback_layout", "html"),
        ("overview_position", "middle"),
    ])
    def test_invalid_option(self, field, value):
        with pytest.raises(ValidationError, match=field):
            WebhookConfig(enabled=True, **{field: value})

    def test_each_valid_platform(self):
        for platform in ["generic", "feishu", "lark", "dingtalk", "slack", "discord", "wecom"]:
            assert WebhookConfig(enabled=True, platform=platform).platform == platform


# ── Helper to build a ContentItem for testing ──


def _make_item(title="Test Item", url="https://example.com/test", score=8.0):
    """Create a minimal ContentItem for webhook tests."""
    return ContentItem(
        id="github:test:1",
        source_type=SourceType.GITHUB,
        title=title,
        url=url,
        content="Some content",
        author="testuser",
        published_at=datetime(2026, 4, 24, 12, 0, 0, tzinfo=timezone.utc),
        fetched_at=datetime(2026, 4, 24, 12, 0, 0, tzinfo=timezone.utc),
        profile="tech-news",
        processing=ProcessingResult(
            classification=ClassificationResult(
                profile="tech-news", method="source_override"
            ),
            analysis=ContentAnalysis(
                score=score,
                reason="test",
                summary="AI summary",
                tags=["test"],
            ),
            artifacts={
                language: ContentArtifact(
                    language=language,
                    title=title,
                    blocks=[
                        ContentBlock(
                            id="summary",
                            title="Summary",
                            content="AI summary",
                            primary=True,
                        )
                    ],
                )
                for language in ("en", "zh")
            },
        ),
    )


# ── send_daily_summary ──


@pytest.fixture
def make_notifier(monkeypatch):
    monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)

    def make(**options):
        return WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV, **options))

    return make


@pytest.fixture
def two_profiles():
    news = _make_item(title="News")
    blog = _make_item(title="Blog", url="https://example.com/blog")
    blog.profile = blog.processing.classification.profile = "tech-blog"
    return [news, blog]


class TestSendDailySummary:
    @pytest.mark.parametrize("lang, title", [
        ("en", "Horizon 2026-04-24 Daily"),
        ("ko", "Horizon 2026-04-24 일일 브리핑"),
        ("zh", "Horizon 2026-04-24 日报"),
        ("ru", "Horizon 2026-04-24: ежедневный дайджест"),
    ])
    def test_summary_delivery(self, make_notifier, lang, title):
        notifier = make_notifier(delivery="summary")
        summary = "# Horizon Daily\nTest summary"
        before = int(datetime.now(timezone.utc).timestamp())
        with patch.object(notifier, "notify") as notify:
            asyncio.run(notifier.send_daily_summary(
                summary, [_make_item()], 10, "2026-04-24", lang, DailySummarizer(),
            ))
        notify.assert_awaited_once()
        message = notify.await_args.args[0]
        assert before <= int(message["timestamp"]) <= int(datetime.now(timezone.utc).timestamp())
        assert message["message_kind"] == "summary"
        assert message["message_title"] == title
        assert message["summary"] == summary
        assert message["important_items"] == 1
        assert message["all_items"] == 10
        assert message["result"] == "success"
        assert message["language"] == lang

    @pytest.mark.parametrize("position, lang, title", [
        ("first", "en", "Horizon 2026-04-24 Overview"),
        ("last", "en", "Horizon 2026-04-24 Overview"),
        ("first", "zh", "Horizon 2026-04-24 总览"),
        ("first", "ru", "Horizon 2026-04-24: обзор"),
    ])
    def test_multipart_delivery_order_and_results(self, make_notifier, position, lang, title):
        notifier = make_notifier(delivery="summary_and_items", overview_position=position)
        items = [_make_item(title="Item A"), _make_item(title="Item B", url="https://example.com/b")]
        expected = [
            WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS, status_code=200),
            WebhookDeliveryResult(WebhookDeliveryStatus.HTTP_FAILURE, status_code=503),
            WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS, status_code=204),
        ]
        with patch.object(notifier, "notify", side_effect=expected) as notify:
            results = asyncio.run(notifier.send_daily_summary(
                "# Full summary", items, 20, "2026-04-24", lang, DailySummarizer(),
            ))
        assert notify.await_count == 3
        assert results == expected
        sent = [call.args[0] for call in notify.await_args_list]
        # With the overview last, the reader sees the items in reverse send order.
        overview, first, second = sent if position == "first" else reversed(sent)
        assert overview["message_kind"] == "overview"
        assert overview["message_title"] == title
        for index, message in enumerate((first, second), 1):
            assert message["message_kind"] == "item"
            assert message["item_index"] == index
            assert message["item_count"] == 2
            assert message["item_url"] == str(items[index - 1].url)

    @pytest.mark.parametrize("platform", ["feishu", "lark"])
    def test_feishu_collapsible_layout_builds_single_card_message(self, make_notifier, platform):
        notifier = make_notifier(delivery="summary_and_items", platform=platform, layout="collapsible")
        summarizer = DailySummarizer()
        items = [
            _make_item(title="Item A"),
            _make_item(title="Item B", url="https://example.com/b"),
        ]

        messages = notifier.build_daily_summary_messages(
            summary="# Full summary",
            important_items=items,
            all_items_count=20,
            date="2026-04-24",
            lang="en",
            summarizer=summarizer,
        )

        assert len(messages) == 1
        assert messages[0]["message_kind"] == "collapsible"

        body = messages[0]["_request_body_override"]
        assert body["msg_type"] == "interactive"
        assert body["card"]["schema"] == "2.0"

        elements = body["card"]["body"]["elements"]
        assert "Expand the panels below" in elements[0]["content"]
        assert "Item A" not in elements[0]["content"]
        panels = [
            element for element in elements if element["tag"] == "collapsible_panel"
        ]
        assert len(panels) == 2
        assert panels[0]["expanded"] is False
        assert panels[0]["header"]["title"]["content"].startswith("1. Item A")
        assert "Item 1/2" in panels[0]["elements"][0]["content"]
        assert panels[1]["header"]["title"]["content"].startswith("2. Item B")

    def test_feishu_collapsible_groups_profiles_and_resets_numbering(self, make_notifier, two_profiles):
        notifier = make_notifier(platform="feishu", layout="collapsible")
        summarizer = DailySummarizer(
            profile_names={
                "tech-news": {"default": "Technology News", "zh": "科技新闻"},
                "tech-blog": {"default": "Technology Blog", "zh": "科技博客"},
            }
        )
        messages = notifier.build_daily_summary_messages(
            summary="# Full summary",
            important_items=two_profiles,
            all_items_count=2,
            date="2026-04-24",
            lang="zh",
            summarizer=summarizer,
        )

        elements = messages[0]["_request_body_override"]["card"]["body"]["elements"]
        headings = [element["content"] for element in elements if element["tag"] == "markdown"]
        panels = [element for element in elements if element["tag"] == "collapsible_panel"]

        assert headings[1:] == ["## 科技新闻", "## 科技博客"]
        assert panels[0]["header"]["title"]["content"].startswith("1. News")
        assert panels[1]["header"]["title"]["content"].startswith("1. Blog")
        assert "第 1/1 条" in panels[0]["elements"][0]["content"]
        assert "第 1/1 条" in panels[1]["elements"][0]["content"]

    def test_webhook_and_feishu_delivery_keep_link_query_parameters_intact(self, make_notifier):
        query_url = "https://en.wikipedia.org/w/index.php?title=Horizon&diff=2&oldid=1&copy=3"
        discussion_url = "https://news.ycombinator.com/item?id=42&p=2"
        item = _make_item(title="Wiki diff", url=query_url)
        item.metadata["discussion_url"] = discussion_url
        summarizer = DailySummarizer()
        full_summary = asyncio.run(
            summarizer.generate_summary([item], date="2026-04-24", total_fetched=1, language="en")
        )

        # Standard summary webhook
        summary_notifier = make_notifier(
            delivery="summary",
            request_body={"text": "#{summary}"},
        )
        summary_messages = summary_notifier.build_daily_summary_messages(
            summary=full_summary,
            important_items=[item],
            all_items_count=1,
            date="2026-04-24",
            lang="en",
            summarizer=summarizer,
        )
        summary_body = json.loads(summary_notifier.build_preview(summary_messages[0])["body"])["text"]
        assert f"[Wiki diff]({query_url})" in summary_body
        assert f"[Discussion]({discussion_url})" in summary_body
        assert "&amp;diff=" not in summary_body

        # Multi-message overview + item webhook
        split_notifier = make_notifier(
            delivery="summary_and_items",
            request_body={"text": "#{summary}"},
        )
        overview_msg, item_msg = split_notifier.build_daily_summary_messages(
            summary=full_summary,
            important_items=[item],
            all_items_count=1,
            date="2026-04-24",
            lang="en",
            summarizer=summarizer,
        )
        overview_body = json.loads(split_notifier.build_preview(overview_msg)["body"])["text"]
        item_body = json.loads(split_notifier.build_preview(item_msg)["body"])["text"]
        assert f"[Wiki diff]({query_url})" in overview_body
        assert f"[Wiki diff]({query_url})" in item_body
        assert f"[Discussion]({discussion_url})" in item_body

        # Feishu collapsible card
        feishu_notifier = make_notifier(platform="feishu", layout="collapsible")
        feishu_messages = feishu_notifier.build_daily_summary_messages(
            summary=full_summary,
            important_items=[item],
            all_items_count=1,
            date="2026-04-24",
            lang="en",
            summarizer=summarizer,
        )
        panels = [
            el
            for el in feishu_messages[0]["_request_body_override"]["card"]["body"]["elements"]
            if el["tag"] == "collapsible_panel"
        ]
        panel_content = panels[0]["elements"][0]["content"]
        assert f"[Wiki diff]({query_url})" in panel_content
        assert f"[Discussion]({discussion_url})" in panel_content
        assert "&amp;diff=" not in panel_content

    def test_summary_and_items_keeps_global_and_profile_local_positions(self, make_notifier, two_profiles):
        notifier = make_notifier(delivery="summary_and_items")
        _, news, blog = notifier.build_daily_summary_messages(
            "# Full summary", two_profiles, 2, "2026-04-24", "en", DailySummarizer(),
        )
        assert [news["item_index"], blog["item_index"]] == [1, 2]
        for message in (news, blog):
            assert message["item_count"] == 2
            assert message["profile_item_index"] == message["profile_item_count"] == 1

    @pytest.mark.parametrize("lang, languages, allowed", [
        ("en", None, True),
        ("en", ["zh"], False),
        ("zh", ["zh"], True),
        ("ZH", ["zh"], True),
        ("zh-CN", ["en", "zh_CN"], True),
        ("zh_CN", ["zh-CN"], True),
        ("zh-TW", ["zh-CN"], False),
        ("zh-CN", ["zh"], False),
        ("zh-CN", [], True),
    ])
    def test_language_filter_matches_whole_tags(self, make_notifier, lang, languages, allowed):
        notifier = make_notifier(languages=languages)
        sent = WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS, status_code=200)
        with patch.object(notifier, "notify", return_value=sent) as notify:
            results = asyncio.run(notifier.send_daily_summary(
                summary="Briefing", important_items=[_make_item()], all_items_count=1,
                date="2026-04-24", lang=lang, summarizer=DailySummarizer(),
            ))
        if allowed:
            notify.assert_awaited_once()
            assert notify.await_args.args[0]["language"] == lang
            assert results == [sent]
        else:
            notify.assert_not_called()
            assert results == []

    def test_russian_feishu_collapsible_card_is_localized(self, make_notifier):
        notifier = make_notifier(platform="feishu", layout="collapsible")
        summarizer = DailySummarizer()

        messages = notifier.build_daily_summary_messages(
            summary="# Сводка",
            important_items=[_make_item()],
            all_items_count=10,
            date="2026-04-24",
            lang="ru",
            summarizer=summarizer,
        )
        message, = messages
        assert message["message_title"] == "Horizon 2026-04-24: дайджест с панелями"
        card = message["_request_body_override"]["card"]
        overview = card["body"]["elements"][0]["content"]

        assert card["header"]["title"]["content"] == "Horizon 2026-04-24: дайджест с панелями"
        assert "Ежедневный дайджест Horizon - 2026-04-24" in overview
        assert "Отобрано 1 из 10 материалов." in overview
        assert "Разверните панели ниже" in overview

        [empty] = notifier.build_daily_summary_messages(
            summary="# Сводка",
            important_items=[],
            all_items_count=10,
            date="2026-04-24",
            lang="ru",
            summarizer=summarizer,
        )
        assert "ни один не достиг порога значимости" in empty["summary"]
        assert empty["_request_body_override"]["card"]["body"]["elements"] == [
            {"tag": "markdown", "content": empty["summary"]}
        ]


def test_failure_notification(make_notifier):
    notifier = make_notifier()
    before = int(datetime.now(timezone.utc).timestamp())
    with patch.object(notifier, "notify") as notify:
        asyncio.run(notifier.send_failure(date="2026-04-24", error_message="something went wrong"))
    notify.assert_awaited_once()
    message = notify.await_args.args[0]
    assert before <= int(message["timestamp"]) <= int(datetime.now(timezone.utc).timestamp())
    assert message["date"] == "2026-04-24"
    assert message["result"] == "failed"
    assert message["language"] == ""
    assert message["important_items"] == message["all_items"] == 0
    assert message["message_kind"] == "failure"
    assert message["message_title"] == "Horizon generation failed"
    assert "something went wrong" in message["summary"]


# ── URL validation ──


class TestURLValidation:
    @pytest.mark.parametrize(
        "url, expected",
        [
            (_TEST_URL, _TEST_URL),
            ("http://example.com:8080/hook", "http://example.com:8080/hook"),
            (f"  {_TEST_URL}  ", _TEST_URL),
            (
                r"https://oapi.dingtalk.com/robot/send\?access_token\=abc123",
                "https://oapi.dingtalk.com/robot/send?access_token=abc123",
            ),
        ],
    )
    def test_normalizes_valid_url(self, monkeypatch, url, expected):
        monkeypatch.setenv(_TEST_URL_ENV, url)
        assert WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV)).url == expected

    @pytest.mark.parametrize(
        "url, message",
        [
            ("http://localhost/hook", None),
            ("http://api.localhost/hook", None),
            ("https://user:password@example.com/hook", None),
            ("http://", "no hostname"),
            ("ftp://example.com", "http or https"),
            ("not-a-url", "http or https"),
            ("://", "http or https"),
            ("http://example.com:abc", "structurally invalid"),
        ],
    )
    def test_rejects_invalid_url(self, monkeypatch, url, message):
        monkeypatch.setenv(_TEST_URL_ENV, url)
        config = WebhookConfig(enabled=True, url_env=_TEST_URL_ENV)
        with pytest.raises(ValueError, match=message):
            WebhookNotifier(config)

    @pytest.mark.parametrize(
        "url, secret",
        [
            ("https://alice:super-secret@example.com/hook", "super-secret"),
            ("http://localhost/hook?key=secret-query-key", "secret-query-key"),
            (
                "https://open.feishu.cn:abc/open-apis/bot/v2/hook/secret-feishu-token",
                "secret-feishu-token",
            ),
        ],
    )
    def test_invalid_url_error_redacts_secrets(self, monkeypatch, url, secret):
        monkeypatch.setenv(_TEST_URL_ENV, url)
        config = WebhookConfig(enabled=True, url_env=_TEST_URL_ENV)
        with pytest.raises(ValueError) as exc_info:
            WebhookNotifier(config)
        assert secret not in str(exc_info.value)

    def test_build_preview_redacts_feishu_url(self, monkeypatch):
        monkeypatch.setenv(
            _TEST_URL_ENV,
            "https://open.feishu.cn/open-apis/bot/v2/hook/secret-feishu-token",
        )
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            platform="feishu",
            layout="collapsible",
        )
        notifier = WebhookNotifier(config, console=MagicMock())
        preview = notifier.build_preview({"date": "2026-12-28", "summary": "hello"})
        assert preview["url"] == "https://open.feishu.cn/open-apis/bot/v2/hook/<redacted>"

    @pytest.mark.parametrize("url_env", [_TEST_URL_ENV, None])
    def test_missing_url(self, monkeypatch, url_env):
        monkeypatch.delenv(_TEST_URL_ENV, raising=False)
        assert WebhookNotifier(WebhookConfig(enabled=True, url_env=url_env)).url is None

    @pytest.mark.parametrize("url", ["", " "])
    def test_empty_url_is_skipped(self, monkeypatch, url):
        monkeypatch.setenv(_TEST_URL_ENV, url)
        console = MagicMock()
        notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV), console=console)
        assert notifier.url is None
        assert "not set or empty" in str(console.print.call_args)
        result = asyncio.run(notifier.notify({}))
        assert result.status == WebhookDeliveryStatus.SKIPPED
        assert "not set or empty" in result.detail


# ── HTTP status code handling ──


@pytest.fixture
def notify(monkeypatch):
    """Exercise notify() with a controlled transport outcome, including raw redirects."""
    monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
    notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV), console=MagicMock())

    def send(outcome):
        with patch("src.services.webhook.safe_request", AsyncMock(side_effect=[outcome])) as request:
            result = asyncio.run(notifier.notify({"date": "2026-04-24"}))
        request.assert_awaited_once()
        return result, str(notifier.console.print.call_args_list)

    return send


def test_rate_limit_budget_is_shared_within_one_batch(monkeypatch):
    monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
    config = WebhookConfig(enabled=True, url_env=_TEST_URL_ENV, delivery="summary_and_items")
    notifier = WebhookNotifier(config, console=MagicMock())
    limited = httpx.Response(429, headers={"Retry-After": "40"})
    ok = httpx.Response(204)
    sleep = AsyncMock()
    monkeypatch.setattr("src.services.webhook.asyncio.sleep", sleep)
    with patch("src.services.webhook.safe_request", side_effect=[limited, ok, limited, limited, ok]) as request:
        results = asyncio.run(notifier.send_daily_summary(
            "# News", [_make_item(title="A"), _make_item(title="B")], 2, "2026-04-24", "en", DailySummarizer()
        ))
        assert [r.status for r in results] == [
            WebhookDeliveryStatus.SUCCESS, WebhookDeliveryStatus.HTTP_FAILURE, WebhookDeliveryStatus.SKIPPED,
        ]
        assert request.await_count == 3
        sleep.assert_awaited_once_with(40)
        assert asyncio.run(notifier.notify({})).sent  # A new delivery has a fresh budget.


def test_rate_limit_retries_are_bounded_even_for_zero_delay(monkeypatch):
    monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
    notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV), console=MagicMock())
    with patch("src.services.webhook.safe_request", return_value=httpx.Response(429, headers={"Retry-After": "0"})) as request:
        assert asyncio.run(notifier.notify({})).status_code == 429
        assert request.await_count == 4


class TestHTTPStatusHandling:
    @pytest.mark.parametrize("body", [
        '{"code":0,"msg":"ok"}', '{"code":200,"message":"success"}', "OK", '[{"id": 123}]', '"accepted"', "null",
    ])
    def test_2xx_success(self, notify, body):
        mime = "text/plain" if body == "OK" else "application/json"
        result, printed = notify(httpx.Response(200, text=body, headers={"Content-Type": mime}))
        assert result.status == WebhookDeliveryStatus.SUCCESS
        assert result.sent and result.status_code == 200
        assert "[green]" in printed and "status=200" in printed
        assert '"code":0' not in printed

    @pytest.mark.parametrize("body,platform,detail", [
        ({"code": 19001, "msg": "invalid token"}, "Feishu/Lark", "19001"),
        ({"code": 400, "message": "device key is empty"}, "Feishu/Lark", "400"),
        ({"errcode": 400, "errmsg": "invalid token"}, "DingTalk", "errcode=400"),
        ({"ok": False, "error": "invalid_token"}, "Slack/Discord", "invalid_token"),
    ])
    def test_2xx_platform_failure(self, notify, body, platform, detail):
        result, printed = notify(httpx.Response(200, json=body))
        assert result.status == WebhookDeliveryStatus.PLATFORM_FAILURE
        assert not result.sent and result.status_code == 200
        assert platform in printed and detail in printed and "style='yellow'" in printed

    @pytest.mark.parametrize("outcome", [
        httpx.Response(200, json={"code": 19001, "msg": "bad [/card] tag"}),
        httpx.Response(600, text="bad [/card] tag"),
        UnsafeURLError("bad [/card] tag"),
        httpx.ConnectError("bad [/card] tag"),
        httpx.ReadTimeout("bad [/card] tag"),
        RuntimeError("bad [/card] tag"),
    ])
    def test_brackets_in_errors_are_printed_as_text(self, monkeypatch, outcome):
        monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
        console = Console(record=True, width=200)
        notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV), console=console)

        with patch("src.services.webhook.safe_request", AsyncMock(side_effect=[outcome])):
            result = asyncio.run(notifier.notify({"date": "2026-04-24"}))

        assert not result.sent
        assert "bad [/card] tag" in " ".join(console.export_text().split())

    def test_2xx_long_platform_error_is_parsed_before_truncation(self, notify, caplog):
        response = httpx.Response(200, json={"msg": "x" * 600 + "message-tail", "code": 19001})
        result, printed = notify(response)

        assert result.status == WebhookDeliveryStatus.PLATFORM_FAILURE
        assert result.status_code == 200
        assert "19001" in result.detail
        assert len(result.detail) <= 500
        assert "message-tail" not in caplog.text
        assert "message-tail" not in printed

    @pytest.mark.parametrize("status,warning", [
        (301, "redirect"), (400, "client error"), (500, "server error"),
    ])
    def test_http_failure(self, notify, status, warning):
        headers = {"location": "https://new-url.com"} if status == 301 else {}
        result, printed = notify(httpx.Response(status, headers=headers))
        assert result.status == WebhookDeliveryStatus.HTTP_FAILURE
        assert result.status_code == status
        assert warning in printed.lower()

    @pytest.mark.parametrize("error,kind,warning", [
        (httpx.ConnectError("Connection refused"), "connect", "connection failed"),
        (httpx.TimeoutException("Too slow"), "timeout", "timed out"),
        (httpx.InvalidURL("Bad URL"), "invalid_url", "invalid"),
    ])
    def test_network_failure(self, notify, caplog, error, kind, warning):
        result, printed = notify(error)
        assert result.status == WebhookDeliveryStatus.NETWORK_FAILURE
        assert result.error_type == kind
        assert warning in printed.lower()
        assert str(error) in caplog.text

    def test_unexpected_exception(self, notify):
        result, printed = notify(RuntimeError("Something unexpected"))
        assert result.status == WebhookDeliveryStatus.INTERNAL_FAILURE
        assert result.error_type == "RuntimeError"
        assert "RuntimeError" in printed and "unexpectedly" in printed.lower()


# ── Skip console output ──
# ── WeCom (企业微信) group robot support ──


_WECOM_URL = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test-key"
_WECOM_UPLOAD_URL = "https://qyapi.weixin.qq.com/cgi-bin/webhook/upload_media?key=test-key&type=file"
_WECOM_SHORT_SUMMARY = "# Horizon 每日速递 - 2026-12-25\n\n一句话摘要。"
_WECOM_LONG_SUMMARY = "# Horizon 每日速递 - 2026-12-25\n\n" + "中文内容" * 2000


@pytest.mark.usefixtures("webhook_dns")
class TestWeComWebhook:
    def _notifier(self, monkeypatch, **kwargs):
        monkeypatch.setenv("WECOM_TEST_URL", _WECOM_URL)
        return WebhookNotifier(
            WebhookConfig(enabled=True, url_env="WECOM_TEST_URL", platform="wecom", **kwargs)
        )

    def _messages(self, notifier, summary, items=None):
        return notifier.build_daily_summary_messages(
            summary=summary,
            important_items=items if items is not None else [_make_item(title="头条一"), _make_item(title="头条二")],
            all_items_count=10,
            date="2026-12-25",
            lang="zh",
            summarizer=DailySummarizer(),
        )

    def test_default_markdown_body_when_request_body_omitted(self, monkeypatch):
        notifier = self._notifier(monkeypatch)
        preview = notifier.build_preview(
            {"message_title": "Horizon 2026-12-25 日报", "summary": "hello", "language": "zh"}
        )
        body = json.loads(preview["body"])
        assert body == {
            "msgtype": "markdown",
            "markdown": {"content": "Horizon 2026-12-25 日报\n\nhello"},
        }

    def test_short_digest_is_one_markdown_message(self, monkeypatch):
        notifier = self._notifier(monkeypatch)
        messages = self._messages(notifier, _WECOM_SHORT_SUMMARY)

        assert [m["message_kind"] for m in messages] == ["summary"]
        body = json.loads(notifier.build_preview(messages[0])["body"])
        assert body["msgtype"] == "markdown"

    def test_summary_and_items_respects_overview_position(self, monkeypatch):
        notifier = self._notifier(monkeypatch, delivery="summary_and_items", overview_position="last")
        messages = self._messages(notifier, _WECOM_LONG_SUMMARY)
        assert [m["message_kind"] for m in messages] == ["item", "item", "overview"]
        assert [m["item_index"] for m in messages[:-1]] == [2, 1]

    def test_markdown_limit_counts_rendered_utf8_bytes(self, monkeypatch):
        notifier = self._notifier(monkeypatch, request_body={
            "msgtype": "markdown", "markdown": {"content": "X#{summary}"},
        })
        summary = "中" * 1365
        assert self._messages(notifier, summary)[0]["message_kind"] == "summary"
        assert self._messages(notifier, summary + "!")[0]["message_kind"] == "wecom_card"

    def test_long_digest_is_one_template_card_not_two_messages(self, monkeypatch):
        notifier = self._notifier(monkeypatch, published_url="https://example.com/#{date}/#{language}.html")
        messages = self._messages(notifier, _WECOM_LONG_SUMMARY)

        assert [m["message_kind"] for m in messages] == ["wecom_card"]
        body = json.loads(notifier.build_preview(messages[0])["body"])
        card = body["template_card"]
        assert body["msgtype"] == "template_card"
        assert card["card_type"] == "text_notice"
        rows = card["horizontal_content_list"]
        assert rows[0] == {"keyname": "#1", "value": "头条一", "type": 0}
        assert rows[1] == {"keyname": "#2", "value": "头条二", "type": 0}
        assert rows[-1]["type"] == 1
        assert rows[-1]["url"] == "https://example.com/2026-12-25/zh.html"
        assert card["card_action"]["type"] == 1
        assert card["card_action"]["url"] == "https://example.com/2026-12-25/zh.html"

    def test_long_digest_card_contains_attachment_when_no_hosted_url(self, monkeypatch):
        notifier = self._notifier(monkeypatch)
        messages = self._messages(notifier, _WECOM_LONG_SUMMARY)

        preview = notifier.build_preview(messages[0])
        body = json.loads(preview["body"])
        card = body["template_card"]
        rows = card["horizontal_content_list"]
        assert rows[-1] == {
            "keyname": "完整日报",
            "value": "Horizon-2026-12-25-zh.md",
            "type": 2,
            "media_id": "<uploaded media_id>",
        }
        assert card["card_action"]["type"] == 1
        assert card["card_action"]["url"] == "https://example.com/test"
        upload = preview["wecom_attachment_upload"]
        assert upload["url"] == "https://qyapi.weixin.qq.com/cgi-bin/webhook/upload_media"
        assert upload["filename"] == "Horizon-2026-12-25-zh.md"

    @pytest.mark.parametrize("template", ["https://:443/#{date}", "https://example.com/#{unknown}"])
    def test_card_falls_back_to_first_valid_headline(self, monkeypatch, template):
        notifier = self._notifier(monkeypatch, published_url=template)
        invalid = _make_item().model_copy(update={"url": "https://example.org:bad/story"})
        url = "https://example.org/a(b)?x=1&y=2"
        message, = self._messages(notifier, _WECOM_LONG_SUMMARY, [invalid, _make_item(url=url)])
        preview = notifier.build_preview(message)
        card = json.loads(preview["body"])["template_card"]
        assert card["card_action"]["url"] == url
        assert "wecom_attachment_upload" in preview

    def test_long_digest_uploads_attachment_then_sends_card(self, monkeypatch):
        notifier = self._notifier(monkeypatch, headers="Authorization: Bearer test\nX-Route: group")
        messages = self._messages(notifier, _WECOM_LONG_SUMMARY)
        preview = notifier.build_preview(messages[0])
        assert preview["headers"]["Authorization"] == "<redacted>"
        assert preview["headers"]["X-Route"] == "group"
        calls = []

        async def fake_request(client, method, url, **kwargs):
            calls.append((method, url, kwargs))
            if "upload_media" in url:
                return httpx.Response(200, json={"errcode": 0, "errmsg": "ok", "media_id": "MEDIA-1"})
            return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})

        monkeypatch.setattr("src.services.webhook.safe_request", fake_request)
        result = asyncio.run(notifier.notify(messages[0]))

        assert result.status == WebhookDeliveryStatus.SUCCESS
        assert len(calls) == 2
        assert calls[0][1] == _WECOM_UPLOAD_URL
        assert calls[0][2]["headers"] == {"Authorization": "Bearer test", "X-Route": "group"}
        assert calls[1][2]["headers"] == {**calls[0][2]["headers"], "Content-Type": "application/json"}
        filename, payload, content_type = calls[0][2]["files"]["media"]
        assert filename == "Horizon-2026-12-25-zh.md"
        assert content_type.startswith("text/markdown")
        assert len(payload) > 4096
        assert calls[1][1] == _WECOM_URL
        body = json.loads(calls[1][2]["content"])
        assert body["msgtype"] == "template_card"
        assert body["template_card"]["horizontal_content_list"][-1]["media_id"] == "MEDIA-1"
        assert body == json.loads(preview["body"].replace("<uploaded media_id>", "MEDIA-1"))

    @pytest.mark.parametrize("reply", [
        {"errcode": 93000}, {"errcode": 40058, "errmsg": "bad [/media]"}, {"errcode": 0}, [],
    ])
    def test_bad_upload_response_stops_before_card(self, monkeypatch, reply):
        notifier = self._notifier(monkeypatch)
        request = AsyncMock(return_value=httpx.Response(200, json=reply))
        monkeypatch.setattr("src.services.webhook.safe_request", request)
        result = asyncio.run(notifier.notify(self._messages(notifier, _WECOM_LONG_SUMMARY)[0]))
        assert result.status == WebhookDeliveryStatus.PLATFORM_FAILURE
        request.assert_awaited_once()

    def test_long_digest_with_hosted_url_does_not_upload(self, monkeypatch):
        notifier = self._notifier(monkeypatch, published_url="https://example.com/#{date}/#{language}.html")
        messages = self._messages(notifier, _WECOM_LONG_SUMMARY)
        calls = []

        async def fake_request(client, method, url, **kwargs):
            calls.append((method, url, kwargs))
            return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})

        monkeypatch.setattr("src.services.webhook.safe_request", fake_request)
        result = asyncio.run(notifier.notify(messages[0]))

        assert result.status == WebhookDeliveryStatus.SUCCESS
        assert len(calls) == 1
        assert calls[0][1] == _WECOM_URL
        body = json.loads(calls[0][2]["content"])
        assert body["template_card"]["card_action"]["url"] == "https://example.com/2026-12-25/zh.html"

    def test_small_markdown_posts_markdown_directly(self, monkeypatch):
        notifier = self._notifier(monkeypatch)
        calls = []

        async def fake_request(client, method, url, **kwargs):
            calls.append((method, url, kwargs))
            return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})

        monkeypatch.setattr("src.services.webhook.safe_request", fake_request)
        result = asyncio.run(
            notifier.notify({"message_title": "t", "summary": "short", "language": "zh"})
        )

        assert result.status == WebhookDeliveryStatus.SUCCESS
        assert len(calls) == 1
        assert calls[0][1] == _WECOM_URL
        assert json.loads(calls[0][2]["content"])["msgtype"] == "markdown"

    def test_wecom_error_response_is_platform_failure(self, monkeypatch):
        notifier = self._notifier(monkeypatch)
        monkeypatch.setattr(
            "src.services.webhook.safe_request",
            AsyncMock(return_value=httpx.Response(200, json={"errcode": 93000, "errmsg": "invalid webhook url"})),
        )
        result = asyncio.run(notifier.notify({"message_title": "t", "summary": "short"}))

        assert result.status == WebhookDeliveryStatus.PLATFORM_FAILURE
        assert "93000" in (result.detail or "")

    def test_wecom_language_filter_only_sends_zh(self, monkeypatch):
        notifier = self._notifier(monkeypatch, languages=["zh"])
        assert notifier.build_daily_summary_messages(
            summary="english", important_items=[_make_item()], all_items_count=1,
            date="2026-12-25", lang="en", summarizer=DailySummarizer(),
        ) == []
