"""Unit tests for webhook notification service."""

import asyncio
import json
import os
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


class TestRender:
    def test_simple_replacement(self):
        template = "Hello #{name}, today is #{date}"
        variables = {"name": "Horizon", "date": "2026-04-24"}
        assert _render(template, variables) == "Hello Horizon, today is 2026-04-24"

    def test_no_matching_vars(self):
        template = "Hello #{unknown}"
        variables = {"name": "Horizon"}
        assert _render(template, variables) == "Hello #{unknown}"

    def test_empty_template(self):
        assert _render("", {"date": "2026-04-24"}) == ""

    def test_empty_vars(self):
        assert _render("Hello #{name}", {}) == "Hello #{name}"

    def test_numeric_values(self):
        template = "#{item_count} items, #{timestamp} seconds"
        variables = {"item_count": 15, "timestamp": 1745500000}
        assert _render(template, variables) == "15 items, 1745500000 seconds"

    def test_summary_with_multiline_content(self):
        template = '{"text": "#{summary}"}'
        summary = "## Title\n\nLine 1\nLine 2"
        variables = {"summary": summary}
        result = _render(template, variables)
        assert summary in result


class TestRenderDictAndList:
    def test_simple_dict(self):
        obj = {"title": "Horizon #{date}", "count": "#{item_count} items"}
        variables = {"date": "2026-04-24", "item_count": 15}
        result = _render(obj, variables)
        assert result == {"title": "Horizon 2026-04-24", "count": "15 items"}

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

    def test_list(self):
        obj = ["#{date}", "#{result}", "static"]
        variables = {"date": "2026-04-24", "result": "success"}
        result = _render(obj, variables)
        assert result == ["2026-04-24", "success", "static"]

    def test_non_string_values_preserved(self):
        obj = {"count": 10, "flag": True, "extra": None, "text": "#{date}"}
        variables = {"date": "2026-04-24"}
        result = _render(obj, variables)
        assert result["count"] == 10
        assert result["flag"] is True
        assert result["extra"] is None
        assert result["text"] == "2026-04-24"

    def test_no_matching_vars(self):
        obj = {"key": "#{unknown}"}
        result = _render(obj, {"name": "test"})
        assert result == {"key": "#{unknown}"}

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


class TestRenderParameterized:
    def test_plain_key_without_params(self):
        """#{summary} without params works as before."""
        template = "#{summary}"
        result = _render(template, {"summary": "hello world"})
        assert result == "hello world"

    def test_key_with_limit_and_split(self):
        """#{summary?limit=10&split=---} truncates by character count."""
        # "aaa---bbb---ccc" → keep "aaa---bbb" (9 chars ≤ 10), drop "ccc"
        summary = "aaa---bbb---ccc"
        template = "#{summary?limit=10&split=---}"
        result = _render(template, {"summary": summary})
        assert result == "aaa---bbb"

    def test_key_with_limit_no_truncation_needed(self):
        """When value fits within limit, no truncation occurs."""
        summary = "short text"
        template = "#{summary?limit=100&split=---}"
        result = _render(template, {"summary": summary})
        assert result == summary

    def test_missing_variable_with_params(self):
        """#{unknown?limit=5&split=---} with missing key leaves placeholder."""
        template = "#{unknown?limit=5&split=---}"
        result = _render(template, {"date": "2026-04-24"})
        assert result == "#{unknown?limit=5&split=---}"

    def test_param_in_dict_body(self):
        """#{summary?limit=10&split=---} works inside dict request_body."""
        obj = {"content": "#{summary?limit=10&split=---}", "title": "#{date}"}
        summary = "aaa---bbb---ccc"
        result = _render(obj, {"summary": summary, "date": "2026-04-24"})
        assert result["title"] == "2026-04-24"
        assert result["content"] == "aaa---bbb"

    def test_mix_of_plain_and_parameterized(self):
        """Plain #{date} and parameterized #{summary?...} in same template."""
        template = "#{date}: #{summary?limit=20&split=---}"
        summary = "aaa---bbb---ccc"
        result = _render(template, {"date": "2026-04-24", "summary": summary})
        assert result == "2026-04-24: aaa---bbb---ccc"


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

    def test_details_references_with_unsafe_href_remain_plain_text(self):
        summary = """## Item

<details><summary>References</summary>
<ul>
<li><a href="javascript:alert(1)">click [me](https://evil.example)</a></li>
</ul>
</details>
"""

        result = _format_markdown_for_webhook(summary)

        assert "javascript:alert(1)" not in result
        assert "[click](javascript:alert(1))" not in result
        assert "- click \\[me\\]\\(https://evil.example\\)" in result

    def test_details_references_with_malformed_http_href_remain_plain_text(self):
        summary = """## Item

<details><summary>References</summary>
<ul>
<li><a href="https://safe.example/) [bad](javascript:alert(1))">click</a></li>
</ul>
</details>
"""

        result = _format_markdown_for_webhook(summary)

        assert "javascript:alert(1)" not in result
        assert "[click](https://safe.example/)" not in result
        assert "- click" in result

    def test_details_references_allow_balanced_parentheses_in_href(self):
        summary = """## Item

<details><summary>References</summary>
<ul>
<li><a href="https://en.wikipedia.org/wiki/Colossus_(supercomputer)">Colossus</a></li>
</ul>
</details>
"""

        result = _format_markdown_for_webhook(summary)

        assert (
            "- [Colossus](https://en.wikipedia.org/wiki/Colossus_(supercomputer))"
            in result
        )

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
    def test_build_preview_uses_same_summary_formatting_as_send_path(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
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
        del os.environ[_TEST_URL_ENV]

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


class TestExtractHeaders:
    def test_single_header(self):
        assert _extract_headers("Content-Type: application/json") == {
            "Content-Type": "application/json"
        }

    def test_multiple_headers(self):
        result = _extract_headers("Authorization: Bearer abc\nX-Custom: value")
        assert result == {"Authorization": "Bearer abc", "X-Custom": "value"}

    def test_empty_string(self):
        assert _extract_headers("") == {}

    def test_none(self):
        assert _extract_headers(None) == {}

    def test_blank_lines(self):
        result = _extract_headers("Key: val\n\nAnother: val2")
        assert result == {"Key": "val", "Another": "val2"}

    def test_invalid_line(self):
        result = _extract_headers("NoColonHere\nValid: yes")
        assert result == {"Valid": "yes"}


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

    def test_redact_headers_masks_sensitive_values(self):
        assert redact_headers({"Authorization": "Bearer secret", "X-Trace": "ok"}) == {
            "Authorization": "<redacted>",
            "X-Trace": "ok",
        }


# ── WebhookNotifier ──


def _run_async(coro):
    """Helper to run async coroutine in tests."""
    return asyncio.run(coro)


@pytest.mark.usefixtures("webhook_dns")
class TestWebhookNotifier:
    def test_disabled_skips(self):
        config = WebhookConfig(enabled=False, url_env=_TEST_URL_ENV)
        os.environ[_TEST_URL_ENV] = _TEST_URL
        notifier = WebhookNotifier(config)
        assert notifier.config.enabled is False
        del os.environ[_TEST_URL_ENV]

    def test_disabled_webhook_skips_notification(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(enabled=False, url_env=_TEST_URL_ENV)
        notifier = WebhookNotifier(config)
        with patch("httpx.AsyncClient") as mock_client:
            result = _run_async(notifier.notify({"date": "2026-04-24"}))
            mock_client.assert_not_called()
            assert result.status == WebhookDeliveryStatus.DISABLED
            assert result.sent is False
        del os.environ[_TEST_URL_ENV]

    def test_empty_url_env_skips_notification(self):
        # url_env not set in environment
        config = WebhookConfig(enabled=True, url_env=_TEST_URL_ENV)
        notifier = WebhookNotifier(config)
        assert notifier.url is None
        with patch("httpx.AsyncClient") as mock_client:
            result = _run_async(notifier.notify({"date": "2026-04-24"}))
            mock_client.assert_not_called()
            assert result.status == WebhookDeliveryStatus.SKIPPED
            assert result.sent is False

    def test_get_request_when_no_body(self, monkeypatch, webhook_dns):
        monkeypatch.setenv(_TEST_URL_ENV, "https://example.com/#{date}?title=#{title}&url=#{item_url}")
        notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV))
        variables = {"date": "2026-04-24", "title": "R&D in C#", "item_url": "https://example.org/?a=1&b=2"}
        requests = []

        def handle(request):
            requests.append(request)
            return httpx.Response(204)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        with patch("httpx.AsyncClient", return_value=client):
            result = _run_async(notifier.notify(variables))

        assert result.sent
        request, = requests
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

    def test_post_request_with_json_body(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body='{"msg_type": "post", "content": "Horizon #{date} #{item_count} items"}',
        )
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            _run_async(notifier.notify({"date": "2026-04-24", "item_count": 15}))
            mock_client.send.assert_called_once()

            sent_request = mock_client.send.call_args[0][0]
            assert sent_request.headers["Content-Type"] == "application/json"

            body_bytes = sent_request.content
            body_str = body_bytes.decode("utf-8")
            parsed = json.loads(body_str)
            assert parsed["content"] == "Horizon 2026-04-24 15 items"
        del os.environ[_TEST_URL_ENV]

    def test_post_request_with_json_str_body_containing_summary(self):
        """String JSON body with #{summary} that contains special characters.

        Note: when request_body is a string, #{summary} is replaced via
        simple string substitution. If #{summary} contains unescaped quotes
        or newlines, the resulting JSON string may become invalid. This test
        documents that known limitation — use dict request_body for safe
        handling of #{summary}.
        """
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body='{"msg_type": "post", "content": "#{summary}"}',
        )
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            # summary without special chars — should parse fine
            summary = "Horizon daily report: 10 items"
            _run_async(notifier.notify({"summary": summary}))
            mock_client.send.assert_called_once()

            sent_request = mock_client.send.call_args[0][0]
            body_str = sent_request.content.decode("utf-8")
            parsed = json.loads(body_str)
            assert parsed["content"] == summary
        del os.environ[_TEST_URL_ENV]

    def test_post_request_with_json_str_body_summary_with_quotes_breaks_json(self):
        """String JSON body where #{summary} has quotes — JSON becomes invalid.

        This demonstrates the limitation: with string request_body, #{summary}
        containing quotes will break the JSON structure. The Content-Type falls
        back to application/x-www-form-urlencoded because json.loads fails.
        Use dict request_body instead for safe handling of #{summary}.
        """
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body='{"msg_type": "post", "content": "#{summary}"}',
        )
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            summary = 'AI called "GPT-5" is great'
            _run_async(notifier.notify({"summary": summary}))
            mock_client.send.assert_called_once()

            sent_request = mock_client.send.call_args[0][0]
            # json.loads fails on the rendered string, so content-type
            # falls back to form-urlencoded
            assert (
                sent_request.headers["Content-Type"]
                == "application/x-www-form-urlencoded"
            )
        del os.environ[_TEST_URL_ENV]

    def test_post_request_with_form_body(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body="date=#{date}&result=#{result}",
        )
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            _run_async(notifier.notify({"date": "2026-04-24", "result": "success"}))
            mock_client.send.assert_called_once()

            sent_request = mock_client.send.call_args[0][0]
            assert (
                sent_request.headers["Content-Type"]
                == "application/x-www-form-urlencoded"
            )
        del os.environ[_TEST_URL_ENV]

    def test_custom_headers(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body='{"key": "value"}',
            headers="X-Auth: token123\nX-Secret: abc",
        )
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            _run_async(notifier.notify({"date": "2026-04-24"}))
            sent_request = mock_client.send.call_args[0][0]
            assert sent_request.headers["X-Auth"] == "token123"
            assert sent_request.headers["X-Secret"] == "abc"
        del os.environ[_TEST_URL_ENV]

    def test_post_request_with_dict_body(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body={
                "msg_type": "interactive",
                "card": {
                    "schema": "2.0",
                    "header": {"title": "Horizon #{date}"},
                    "body": {
                        "elements": [{"tag": "markdown", "content": "#{summary}"}]
                    },
                },
            },
        )
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            _run_async(
                notifier.notify({"date": "2026-04-24", "summary": "## News\nLine 1"})
            )
            mock_client.send.assert_called_once()

            sent_request = mock_client.send.call_args[0][0]
            assert sent_request.headers["Content-Type"] == "application/json"

            body_str = sent_request.content.decode("utf-8")
            parsed = json.loads(body_str)
            assert parsed["card"]["header"]["title"] == "Horizon 2026-04-24"
            assert parsed["card"]["body"]["elements"][0]["content"] == "## News\nLine 1"
        del os.environ[_TEST_URL_ENV]

    def test_post_request_with_dict_body_and_special_chars(self):
        """Summary containing quotes should be properly serialized."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            request_body={"content": "#{summary}"},
        )
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            summary = 'AI called "GPT-5" is great'
            _run_async(notifier.notify({"summary": summary}))
            mock_client.send.assert_called_once()

            body_str = mock_client.send.call_args[0][0].content.decode("utf-8")
            parsed = json.loads(body_str)
            assert parsed["content"] == summary
        del os.environ[_TEST_URL_ENV]

    def test_request_body_override_sends_post_without_configured_body(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(enabled=True, url_env=_TEST_URL_ENV)
        notifier = WebhookNotifier(config)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = "OK"
        mock_response.next_request = None

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.build_request = MagicMock(side_effect=httpx.Request)
            mock_client.send = AsyncMock(return_value=mock_response)
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client_cls.return_value = mock_client

            _run_async(
                notifier.notify({"_request_body_override": {"content": "override"}})
            )

        mock_client.send.assert_called_once()
        body = json.loads(mock_client.send.call_args[0][0].content.decode("utf-8"))
        assert body == {"content": "override"}
        del os.environ[_TEST_URL_ENV]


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


class TestSendDailySummary:
    def test_summary_delivery_calls_notify_once(self):
        """delivery='summary' sends a single notify call with message_kind='summary'."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [_make_item()]
        summary = "# Horizon Daily\nTest summary"

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_daily_summary(
                    summary=summary,
                    important_items=items,
                    all_items_count=10,
                    date="2026-04-24",
                    lang="en",
                    summarizer=summarizer,
                )
            )
            mock_notify.assert_called_once()
            vars = mock_notify.call_args[0][0]
            assert vars["message_kind"] == "summary"
            assert vars["message_title"] == "Horizon 2026-04-24 Daily"
            assert vars["summary"] == summary
            assert vars["important_items"] == 1
            assert vars["all_items"] == 10
            assert vars["result"] == "success"
            assert vars["language"] == "en"
        del os.environ[_TEST_URL_ENV]

    def test_summary_delivery_zh_lang(self):
        """Chinese lang uses '日报' in message_title."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [_make_item()]

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_daily_summary(
                    summary="## 测试摘要",
                    important_items=items,
                    all_items_count=5,
                    date="2026-04-24",
                    lang="zh",
                    summarizer=summarizer,
                )
            )
            vars = mock_notify.call_args[0][0]
            assert vars["message_title"] == "Horizon 2026-04-24 日报"
            assert vars["language"] == "zh"
        del os.environ[_TEST_URL_ENV]

    def test_summary_and_items_delivery_calls_notify_multiple_times(self):
        """delivery='summary_and_items' sends overview + N item notifications."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary_and_items",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [
            _make_item(title="Item A"),
            _make_item(title="Item B", url="https://example.com/b"),
        ]
        summary = "# Full summary"
        expected = [
            WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS, status_code=200),
            WebhookDeliveryResult(WebhookDeliveryStatus.HTTP_FAILURE, status_code=503),
            WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS, status_code=204),
        ]

        with patch.object(notifier, "notify", side_effect=expected) as mock_notify:
            results = _run_async(
                notifier.send_daily_summary(
                    summary=summary,
                    important_items=items,
                    all_items_count=20,
                    date="2026-04-24",
                    lang="en",
                    summarizer=summarizer,
                )
            )
            # 1 overview + 2 items = 3 calls
            assert mock_notify.await_count == 3
            assert results == expected

            # First call: overview
            overview_vars = mock_notify.call_args_list[0][0][0]
            assert overview_vars["message_kind"] == "overview"
            assert overview_vars["message_title"] == "Horizon 2026-04-24 Overview"

            # Second call: first item
            item1_vars = mock_notify.call_args_list[1][0][0]
            assert item1_vars["message_kind"] == "item"
            assert item1_vars["item_index"] == 1
            assert item1_vars["item_count"] == 2
            assert item1_vars["item_url"] == "https://example.com/test"

            # Third call: second item
            item2_vars = mock_notify.call_args_list[2][0][0]
            assert item2_vars["message_kind"] == "item"
            assert item2_vars["item_index"] == 2
            assert item2_vars["item_url"] == "https://example.com/b"
        del os.environ[_TEST_URL_ENV]

    def test_summary_and_items_overview_last_sends_reversed_items_then_overview(self):
        """overview_position='last' keeps overview as newest chat message."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary_and_items",
            overview_position="last",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [
            _make_item(title="Item A"),
            _make_item(title="Item B", url="https://example.com/b"),
        ]

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_daily_summary(
                    summary="# Full summary",
                    important_items=items,
                    all_items_count=20,
                    date="2026-04-24",
                    lang="en",
                    summarizer=summarizer,
                )
            )

            assert mock_notify.call_count == 3

            first_vars = mock_notify.call_args_list[0][0][0]
            second_vars = mock_notify.call_args_list[1][0][0]
            third_vars = mock_notify.call_args_list[2][0][0]

            assert first_vars["message_kind"] == "item"
            assert first_vars["item_index"] == 2
            assert first_vars["item_url"] == "https://example.com/b"
            assert second_vars["message_kind"] == "item"
            assert second_vars["item_index"] == 1
            assert second_vars["item_url"] == "https://example.com/test"
            assert third_vars["message_kind"] == "overview"
            assert third_vars["message_title"] == "Horizon 2026-04-24 Overview"
        del os.environ[_TEST_URL_ENV]

    @pytest.mark.parametrize("platform", ["feishu", "lark"])
    def test_feishu_collapsible_layout_builds_single_card_message(self, platform):
        """Feishu collapsible layout sends one card with collapsed item panels."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary_and_items",
            platform=platform,
            layout="collapsible",
        )
        notifier = WebhookNotifier(config)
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
        del os.environ[_TEST_URL_ENV]

    def test_feishu_collapsible_groups_profiles_and_resets_numbering(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            platform="feishu",
            layout="collapsible",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer(
            profile_names={
                "tech-news": {"default": "Technology News", "zh": "科技新闻"},
                "tech-blog": {"default": "Technology Blog", "zh": "科技博客"},
            }
        )
        news = _make_item(title="News")
        blog = _make_item(title="Blog", url="https://example.com/blog")
        blog.profile = "tech-blog"
        blog.processing.classification.profile = "tech-blog"

        messages = notifier.build_daily_summary_messages(
            summary="# Full summary",
            important_items=[news, blog],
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
        del os.environ[_TEST_URL_ENV]

    def test_summary_and_items_keeps_global_and_profile_local_positions(self):
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary_and_items",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        news = _make_item(title="News")
        blog = _make_item(title="Blog", url="https://example.com/blog")
        blog.profile = "tech-blog"
        blog.processing.classification.profile = "tech-blog"

        messages = notifier.build_daily_summary_messages(
            summary="# Full summary",
            important_items=[news, blog],
            all_items_count=2,
            date="2026-04-24",
            lang="en",
            summarizer=summarizer,
        )

        news_message, blog_message = messages[1:]
        assert news_message["item_index"] == 1
        assert blog_message["item_index"] == 2
        assert news_message["item_count"] == 2
        assert blog_message["item_count"] == 2
        assert news_message["profile_item_index"] == 1
        assert blog_message["profile_item_index"] == 1
        assert news_message["profile_item_count"] == 1
        assert blog_message["profile_item_count"] == 1
        del os.environ[_TEST_URL_ENV]

    def test_language_filter_skips_non_matching_lang(self):
        """webhook.languages=['zh'] skips 'en' language."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary",
            languages=["zh"],
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [_make_item()]

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            results = _run_async(
                notifier.send_daily_summary(
                    summary="English summary",
                    important_items=items,
                    all_items_count=10,
                    date="2026-04-24",
                    lang="en",
                    summarizer=summarizer,
                )
            )
            mock_notify.assert_not_called()
            assert results == []
        del os.environ[_TEST_URL_ENV]

    def test_language_filter_passes_matching_lang(self):
        """webhook.languages=['zh'] allows 'zh' language."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary",
            languages=["zh"],
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [_make_item()]

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_daily_summary(
                    summary="中文摘要",
                    important_items=items,
                    all_items_count=10,
                    date="2026-04-24",
                    lang="zh",
                    summarizer=summarizer,
                )
            )
            mock_notify.assert_called_once()
        del os.environ[_TEST_URL_ENV]

    def test_no_language_filter_sends_all(self):
        """webhook.languages=None sends for all languages."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary",
            languages=None,
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [_make_item()]

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_daily_summary(
                    summary="English summary",
                    important_items=items,
                    all_items_count=10,
                    date="2026-04-24",
                    lang="en",
                    summarizer=summarizer,
                )
            )
            mock_notify.assert_called_once()
        del os.environ[_TEST_URL_ENV]

    def test_timestamp_is_current_utc(self):
        """timestamp variable reflects the current UTC time."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [_make_item()]

        before = int(datetime.now(timezone.utc).timestamp())
        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_daily_summary(
                    summary="test",
                    important_items=items,
                    all_items_count=5,
                    date="2026-04-24",
                    lang="en",
                    summarizer=summarizer,
                )
            )
            after = int(datetime.now(timezone.utc).timestamp())
            vars = mock_notify.call_args[0][0]
            ts = int(vars["timestamp"])
            assert before <= ts <= after
        del os.environ[_TEST_URL_ENV]

    def test_summary_and_items_zh_overview_title(self):
        """summary_and_items with zh lang uses '总览' in overview title."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
            delivery="summary_and_items",
        )
        notifier = WebhookNotifier(config)
        summarizer = DailySummarizer()
        items = [_make_item()]

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_daily_summary(
                    summary="中文摘要",
                    important_items=items,
                    all_items_count=10,
                    date="2026-04-24",
                    lang="zh",
                    summarizer=summarizer,
                )
            )
            overview_vars = mock_notify.call_args_list[0][0][0]
            assert overview_vars["message_title"] == "Horizon 2026-04-24 总览"
        del os.environ[_TEST_URL_ENV]

    def test_russian_message_titles_are_localized(self):
        """Every delivery mode uses Russian message titles for lang='ru'."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        summarizer = DailySummarizer()
        items = [_make_item()]

        def titles(**config_kwargs):
            notifier = WebhookNotifier(
                WebhookConfig(enabled=True, url_env=_TEST_URL_ENV, **config_kwargs)
            )
            messages = notifier.build_daily_summary_messages(
                summary="# Сводка",
                important_items=items,
                all_items_count=10,
                date="2026-04-24",
                lang="ru",
                summarizer=summarizer,
            )
            return [message["message_title"] for message in messages]

        assert titles() == ["Horizon 2026-04-24: ежедневный дайджест"]
        assert titles(delivery="summary_and_items")[0] == "Horizon 2026-04-24: обзор"
        assert titles(platform="feishu", layout="collapsible") == [
            "Horizon 2026-04-24: дайджест с панелями"
        ]
        del os.environ[_TEST_URL_ENV]

    def test_russian_feishu_collapsible_card_is_localized(self):
        """Feishu collapsible card header and overview use Russian labels."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        notifier = WebhookNotifier(
            WebhookConfig(
                enabled=True,
                url_env=_TEST_URL_ENV,
                platform="feishu",
                layout="collapsible",
            )
        )
        summarizer = DailySummarizer()

        messages = notifier.build_daily_summary_messages(
            summary="# Сводка",
            important_items=[_make_item()],
            all_items_count=10,
            date="2026-04-24",
            lang="ru",
            summarizer=summarizer,
        )
        card = messages[0]["_request_body_override"]["card"]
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
        del os.environ[_TEST_URL_ENV]

# ── send_failure_notification ──


class TestSendFailureNotification:
    def test_failure_calls_notify_with_failure_vars(self):
        """send_failure_notification sends notify with correct failure vars."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
        )
        notifier = WebhookNotifier(config)

        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_failure(
                    date="2026-04-24",
                    error_message="something went wrong",
                )
            )
            mock_notify.assert_called_once()
            vars = mock_notify.call_args[0][0]
            assert vars["date"] == "2026-04-24"
            assert vars["result"] == "failed"
            assert vars["language"] == ""
            assert vars["important_items"] == 0
            assert vars["all_items"] == 0
            assert vars["message_kind"] == "failure"
            assert vars["message_title"] == "Horizon generation failed"
            assert "something went wrong" in vars["summary"]
        del os.environ[_TEST_URL_ENV]

    def test_failure_timestamp_is_current_utc(self):
        """Failure notification timestamp reflects current UTC time."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(
            enabled=True,
            url_env=_TEST_URL_ENV,
        )
        notifier = WebhookNotifier(config)

        before = int(datetime.now(timezone.utc).timestamp())
        with patch.object(notifier, "notify", new_callable=AsyncMock) as mock_notify:
            _run_async(
                notifier.send_failure(
                    date="2026-04-24",
                    error_message="error",
                )
            )
            after = int(datetime.now(timezone.utc).timestamp())
            vars = mock_notify.call_args[0][0]
            ts = int(vars["timestamp"])
            assert before <= ts <= after
        del os.environ[_TEST_URL_ENV]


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
        result = _run_async(notifier.notify({}))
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
            result = _run_async(notifier.notify({"date": "2026-04-24"}))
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
        results = _run_async(notifier.send_daily_summary(
            "# News", [_make_item(title="A"), _make_item(title="B")], 2, "2026-04-24", "en", DailySummarizer()
        ))
        assert [r.status for r in results] == [
            WebhookDeliveryStatus.SUCCESS, WebhookDeliveryStatus.HTTP_FAILURE, WebhookDeliveryStatus.SKIPPED,
        ]
        assert request.await_count == 3
        sleep.assert_awaited_once_with(40)
        assert _run_async(notifier.notify({})).sent  # A new delivery has a fresh budget.


def test_rate_limit_retries_are_bounded_even_for_zero_delay(monkeypatch):
    monkeypatch.setenv(_TEST_URL_ENV, _TEST_URL)
    notifier = WebhookNotifier(WebhookConfig(enabled=True, url_env=_TEST_URL_ENV), console=MagicMock())
    with patch("src.services.webhook.safe_request", return_value=httpx.Response(429, headers={"Retry-After": "0"})) as request:
        assert _run_async(notifier.notify({})).status_code == 429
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
            result = _run_async(notifier.notify({"date": "2026-04-24"}))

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


class TestSkipConsoleOutput:
    def test_disabled_webhook_prints_warning(self):
        """When webhook is disabled, notify() prints a yellow warning."""
        os.environ[_TEST_URL_ENV] = _TEST_URL
        config = WebhookConfig(enabled=False, url_env=_TEST_URL_ENV)
        notifier = WebhookNotifier(config)
        mock_console = MagicMock()
        notifier.console = mock_console

        _run_async(notifier.notify({"date": "2026-04-24"}))

        mock_console.print.assert_called_once()
        printed = str(mock_console.print.call_args)
        assert "disabled" in printed.lower()
        del os.environ[_TEST_URL_ENV]

    def test_empty_url_prints_warning(self):
        """When URL is empty (env var not set), notify() prints a yellow warning."""
        config = WebhookConfig(enabled=True, url_env=_TEST_URL_ENV)
        os.environ.pop(_TEST_URL_ENV, None)
        notifier = WebhookNotifier(config)
        mock_console = MagicMock()
        notifier.console = mock_console

        _run_async(notifier.notify({"date": "2026-04-24"}))

        # notify() prints warning when URL is empty
        assert mock_console.print.call_count >= 1
        printed = " ".join(str(c) for c in mock_console.print.call_args_list)
        assert "not set" in printed.lower() or "empty" in printed.lower()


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
        result = _run_async(notifier.notify(messages[0]))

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
        result = _run_async(notifier.notify(self._messages(notifier, _WECOM_LONG_SUMMARY)[0]))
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
        result = _run_async(notifier.notify(messages[0]))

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
        result = _run_async(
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
        result = _run_async(notifier.notify({"message_title": "t", "summary": "short"}))

        assert result.status == WebhookDeliveryStatus.PLATFORM_FAILURE
        assert "93000" in (result.detail or "")

    def test_wecom_language_filter_only_sends_zh(self, monkeypatch):
        notifier = self._notifier(monkeypatch, languages=["zh"])
        assert notifier.build_daily_summary_messages(
            summary="english", important_items=[_make_item()], all_items_count=1,
            date="2026-12-25", lang="en", summarizer=DailySummarizer(),
        ) == []
