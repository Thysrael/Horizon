"""Webhook notification service for Horizon."""

import json
import logging
import os
import re
from rich.console import Console
from dataclasses import asdict, dataclass
from enum import Enum
from urllib.parse import urlsplit, urlunsplit
from datetime import datetime, timezone
from typing import Any, List, Optional, Union, cast
import httpx

from ..ai.localization import get_labels
from ..ai.markdown_utils import clean_app_summary_markdown
from ..ai.summarizer import DailySummarizer
from ..cli.icons import get_icons
from ..common.url_security import UnsafeURLError, safe_request, validate_http_url
from ..models import ContentItem, WebhookConfig
from . import feishu, wecom

logger = logging.getLogger(__name__)

_MAX_RESPONSE_DETAIL_CHARS = 500


class WebhookDeliveryStatus(str, Enum):
    DISABLED = "disabled"
    SKIPPED = "skipped"
    SUCCESS = "success"
    HTTP_FAILURE = "http_failure"
    PLATFORM_FAILURE = "platform_failure"
    NETWORK_FAILURE = "network_failure"
    INTERNAL_FAILURE = "internal_failure"


@dataclass(frozen=True)
class WebhookDeliveryResult:
    status: WebhookDeliveryStatus
    status_code: int | None = None
    detail: str | None = None
    error_type: str | None = None

    @property
    def sent(self) -> bool:
        return self.status == WebhookDeliveryStatus.SUCCESS

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["status"] = self.status.value
        result["sent"] = self.sent
        return result


# Pattern: #{key} or #{key?param1=val1&param2=val2}
_PLACEHOLDER_RE = re.compile(r"#\{(\w+)(\?\w+=[^}]+)?\}")
_SENSITIVE_HEADER_RE = re.compile(
    r"(authorization|token|secret|signature|key|password)", re.IGNORECASE
)


def _truncate(value: str, limit: int, split: str) -> str:
    """Truncate a string to at most *limit* characters by splitting on *split*.

    Segments are accumulated in order until adding the next one would
    exceed *limit* characters.  Remaining segments are dropped.

    Args:
        value: The full text to truncate
        limit: Maximum number of characters allowed
        split: Delimiter to split value into segments

    Returns:
        Truncated text
    """
    segments = value.split(split)
    kept: list[str] = []
    current_chars = 0

    for seg in segments:
        # +len(split) for the delimiter that will be re-joined
        seg_chars = len(seg) + (len(split) if kept else 0)
        if kept and current_chars + seg_chars > limit:
            break
        kept.append(seg)
        current_chars += seg_chars

    return split.join(kept)


def _render(
    template: Union[str, dict, list], variables: dict
) -> Union[str, dict, list]:
    """Replace #{key} and #{key?params} placeholders in a template.

    Supports strings, dicts, and lists.  For dicts/lists, walks all
    string values recursively and replaces placeholders.

    Parameterized syntax: #{key?limit=N&split=DELIM}
      - limit: maximum number of output characters
      - split: delimiter to split the value into segments before
               accumulating up to *limit* characters

    Args:
        template: Template with #{key} placeholders — str, dict, or list
        variables: Dict mapping placeholder keys to replacement values

    Returns:
        Same type as template, with placeholders replaced
    """
    if isinstance(template, dict):
        return {k: _render(v, variables) for k, v in template.items()}
    if isinstance(template, list):
        return [_render(item, variables) for item in template]
    if isinstance(template, str):

        def _replace(match: re.Match) -> str:
            key = match.group(1)
            params_str = match.group(2)  # e.g. "?limit=500&split=---"

            value = variables.get(key)
            if value is None:
                return match.group(0)  # leave placeholder unchanged

            if not params_str:
                return str(value)

            # Parse params: ?limit=500&split=---
            raw_params = params_str.lstrip("?")
            params: dict[str, str] = {}
            for pair in raw_params.split("&"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    params[k] = v

            limit = int(params.get("limit", "0")) if "limit" in params else 0
            split_delim = params.get("split", "---")

            if limit and split_delim:
                return _truncate(str(value), limit, split_delim)

            return str(value)

        return _PLACEHOLDER_RE.sub(_replace, template)
    # int, float, bool, None — return as-is
    return template


def _format_markdown_for_webhook(value: str) -> str:
    """Flatten HTML constructs that chat/webhook Markdown often cannot render."""
    return clean_app_summary_markdown(value)


def _prepare_variables_for_body(
    raw_body: Union[str, dict, list, None], variables: dict
) -> dict:
    """Apply webhook-safe variable formatting before body rendering."""
    if raw_body is None or "summary" not in variables:
        return variables

    prepared = dict(variables)
    prepared["summary"] = _format_markdown_for_webhook(str(variables["summary"]))
    return prepared


def _isjson(s: str) -> bool:
    """Return True if the string starts with a JSON open brace."""
    s = s.strip()
    return s.startswith("{") or s.startswith("[")


def _extract_headers(headers_str: Optional[str]) -> dict:
    """Parse custom headers from a multi-line "Key: Value" string.

    Args:
        headers_str: Multi-line string, each line "Key: Value"

    Returns:
        dict: Parsed headers as key-value pairs
    """
    if not headers_str:
        return {}

    headers = {}
    for line in headers_str.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(":", 1)
        if len(parts) != 2:
            logger.warning("Invalid webhook header line: %s", line)
            continue
        k, v = parts[0].strip(), parts[1].strip()
        headers[k] = v

    return headers


def redact_url(url: str) -> str:
    """Return a log-safe URL without query strings, fragments, or known webhook tokens."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    if not parts.scheme or not parts.netloc:
        return "<redacted-url>"

    path = parts.path
    host = (parts.hostname or "").lower().rstrip(".")
    if host in {"discord.com", "discordapp.com"} or host.endswith(
        (".discord.com", ".discordapp.com")
    ):
        path = re.sub(
            r"(?i)(/api/(?:v\d+/)?webhooks/\d+/)[^/]+",
            r"\1<redacted>",
            path,
        )
    elif host in {"hooks.slack.com", "hooks.slack-gov.com"} and path.lower().startswith(
        "/services/"
    ):
        path = "/services/<redacted>"

    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    """Mask sensitive header values for logs and dry-run output."""
    return {
        key: "<redacted>" if _SENSITIVE_HEADER_RE.search(key) else value
        for key, value in headers.items()
    }


class WebhookNotifier:
    """Sends webhook notifications after pipeline completion or failure."""

    def __init__(self, config: WebhookConfig, console=None, icons=None):
        self.config = config
        self.console = console if console is not None else Console(stderr=True)
        self.icons = icons if icons is not None else get_icons()
        self.url = None
        self._validate_config()  # sets self.url or raises ValueError

    def _validate_url(self, url: str) -> str:
        """Validate webhook URL has a valid scheme (http/https) and hostname.
        Raises:
            ValueError: If the URL is empty, has wrong scheme, no hostname,
                        or is structurally invalid
        """
        url = url.strip()
        # Remove shell escape artifacts: \? \= \& \% before query chars
        url = re.sub(r"\\([?=&%])", r"\1", url)
        if not url:
            raise ValueError(
                f"Webhook URL is empty (env var '{self.config.url_env}' is set but empty)"
            )
        try:
            validate_http_url(url)
            httpx.URL(url)
        except (httpx.InvalidURL, UnsafeURLError) as e:
            raise ValueError(
                f"Webhook URL is structurally invalid: '{url}' — {e} "
                f"(env var '{self.config.url_env}')"
            ) from e
        return url

    def _validate_config(self) -> None:
        """Validate webhook URL configuration and print warnings for skip scenarios.

        Raises ValueError when URL is present but invalid.
        Sets self.url to the validated URL, or leaves it None for skip scenarios.
        """
        if not self.config.url_env:
            # url_env not configured at all
            logger.warning("Webhook enabled but url_env is not configured, skipping notification.")
            self.console.print(
                "[yellow]Webhook enabled but 'url_env' is not set in config. "
                "No notification URL available, skipping.[/yellow]"
            )
            return

        raw_url = os.getenv(self.config.url_env)
        if raw_url is None:
            # env var name configured, but the env var itself doesn't exist
            logger.warning(
                "Webhook enabled but env var '%s' is not set, skipping notification.",
                self.config.url_env,
            )
            self.console.print(
                f"[yellow]Webhook enabled but env var '{self.config.url_env}' is not set "
                f"in your environment. Skipping notification.[/yellow]"
            )
            return

        # env var exists — validate the URL value (strip + scheme + hostname + httpx check)
        self.url = self._validate_url(raw_url)

    def _render_request_components(
        self, variables: dict
    ) -> tuple[str, str | None, dict[str, str]]:
        """Render the final request URL, body, and headers for the given variables."""
        request_url = cast(str, _render(self.url or "", variables))

        content_type = "application/x-www-form-urlencoded"
        body_content = None
        raw_body = variables.get("_request_body_override", self.config.request_body)
        if not raw_body and self._can_use_feishu_collapsible():
            # Failure and manual notifications carry no pre-built card.
            raw_body = feishu.TEXT_CARD_TEMPLATE
        if not raw_body and self._is_wecom():
            raw_body = wecom.DEFAULT_MARKDOWN_BODY
        body_variables = _prepare_variables_for_body(raw_body, variables)

        if raw_body:
            if isinstance(raw_body, (dict, list)):
                rendered_obj = _render(raw_body, body_variables)
                body_content = json.dumps(rendered_obj, ensure_ascii=False)
                content_type = "application/json"
            elif isinstance(raw_body, str) and raw_body.strip():
                rendered = cast(str, _render(raw_body, body_variables))
                body_content = rendered
                if _isjson(rendered):
                    try:
                        json.loads(rendered)
                        content_type = "application/json"
                    except json.JSONDecodeError:
                        pass

        headers = _extract_headers(self.config.headers)
        headers["Content-Type"] = content_type
        return request_url, body_content, headers

    def _can_use_feishu_collapsible(self) -> bool:
        """Return whether this notifier should render Feishu collapsible cards."""
        return (
            self.config.platform in {"feishu", "lark"}
            and self.config.layout == "collapsible"
        )

    def _is_wecom(self) -> bool:
        """Return whether this notifier targets a WeCom group robot webhook."""
        return self.config.platform == "wecom"

    def build_preview(self, variables: dict) -> dict[str, Any]:
        """Build the fully rendered request for dry-run preview."""
        if self._is_wecom() and variables.get("message_kind") == "wecom_card":
            request_url = cast(str, _render(self.url or "", variables))
            return self._preview_wecom_card(request_url, variables)
        request_url, body_content, headers = self._render_request_components(variables)
        return {
            "url": redact_url(request_url),
            "body": body_content,
            "headers": redact_headers(headers),
        }

    def _preview_wecom_card(self, request_url: str, variables: dict) -> dict[str, Any]:
        """Preview the WeCom template card request for a long digest."""
        card_vars = self._wecom_card_variables(variables)
        published_url = card_vars["published_url"]
        attachment_name = None
        attachment_media_id = None
        upload_url = None
        if not published_url:
            upload_url = wecom.upload_media_url(request_url)
            attachment_name = wecom.digest_filename(variables)
            attachment_media_id = "<uploaded media_id>"
        labels = get_labels(str(variables.get("language") or ""))
        payload = wecom.build_digest_card(
            title=str(variables.get("message_title") or ""),
            desc=self._wecom_card_desc(variables),
            headlines=card_vars["headlines"],
            digest_label=labels["card_digest_label"],
            read_digest_text=labels["card_read_text"],
            published_url=published_url,
            attachment_name=attachment_name,
            attachment_media_id=attachment_media_id,
        )
        body = json.dumps(payload, ensure_ascii=False) if payload else None
        preview: dict[str, Any] = {
            "url": redact_url(request_url),
            "body": body,
            "headers": {"Content-Type": "application/json"},
        }
        if not published_url:
            preview["wecom_attachment_upload"] = {
                "url": redact_url(upload_url) if upload_url else None,
                "filename": attachment_name,
            }
        return preview

    def build_daily_summary_messages(
        self,
        summary: str,
        important_items: List[ContentItem],
        all_items_count: int,
        date: str,
        lang: str,
        summarizer: DailySummarizer,
    ) -> List[dict[str, Any]]:
        """Build the variables for all webhook messages for one language."""
        if self.config.languages and lang not in self.config.languages:
            return []

        base_vars = {
            "date": date,
            "language": lang,
            "important_items": len(important_items),
            "all_items": all_items_count,
            "result": "success",
            "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
        }

        if self._can_use_feishu_collapsible():
            message = feishu.build_collapsible_message(
                important_items=important_items,
                all_items_count=all_items_count,
                date=date,
                lang=lang,
                summarizer=summarizer,
            )
            return [{**base_vars, **message}]

        if self._is_wecom():
            digest_message = {
                **base_vars,
                "message_title": get_labels(lang)["title_daily"].format(date=date),
                "message_kind": "summary",
                "summary": summary,
            }
            if self._wecom_digest_fits_markdown(digest_message):
                return [digest_message]
            # WeCom rejects markdown over 4096 bytes; long digests go out as
            # one template card: top headlines plus the full digest itself.
            return [
                {
                    **digest_message,
                    "message_kind": "wecom_card",
                    "card_items": important_items,
                    "summarizer": summarizer,
                }
            ]

        if self.config.delivery == "summary_and_items":
            item_messages: List[dict[str, Any]] = []
            overview = summarizer.generate_webhook_overview(
                important_items,
                date,
                all_items_count,
                language=lang,
            )
            overview_message = {
                **base_vars,
                "message_title": get_labels(lang)["title_overview"].format(date=date),
                "message_kind": "overview",
                "summary": overview,
            }
            view = summarizer.build_view(important_items, lang)
            for group in view.groups:
                for view_item in group.items:
                    item_summary = summarizer.generate_webhook_item(
                        view_item.item,
                        language=lang,
                        index=view_item.index,
                        total=view_item.group_count,
                        title=view_item.title,
                        score=view_item.score,
                    )
                    item_messages.append(
                        {
                            **base_vars,
                            "message_title": (
                                f"{group.name} {view_item.index}/"
                                f"{view_item.group_count} {view_item.title}"
                            ),
                            "message_kind": "item",
                            "item_index": view_item.global_index,
                            "item_count": view.item_count,
                            "profile_item_index": view_item.index,
                            "profile_item_count": view_item.group_count,
                            "item_profile": group.profile_id,
                            "item_profile_name": group.name,
                            "item_title": view_item.title,
                            "item_url": str(view_item.item.url),
                            "item_score": (
                                view_item.score if view_item.score != "?" else ""
                            ),
                            "summary": item_summary,
                        }
                    )

            if self.config.overview_position == "last":
                return list(reversed(item_messages)) + [overview_message]

            return [overview_message] + item_messages

        return [
            {
                **base_vars,
                "message_title": get_labels(lang)["title_daily"].format(date=date),
                "message_kind": "summary",
                "summary": summary,
            }
        ]

    async def notify(self, variables: dict) -> WebhookDeliveryResult:
        """Send a webhook notification with template variable substitution.

        If request_body is empty, sends a GET request.
        If request_body is provided, sends a POST request with
        auto-detected content-type

        Args:
            variables: Dict of template variable values to replace
                       in URL, request_body, and headers.
        """
        if not self.config.enabled:
            self.console.print("[yellow]Webhook is disabled, skipping notification.[/yellow]")
            return WebhookDeliveryResult(WebhookDeliveryStatus.DISABLED)

        if not self.url:
            logger.warning(
                "Webhook enabled but URL is empty (env var %s not set), skipping notification.",
                self.config.url_env,
            )
            self.console.print(
                f"[yellow]Webhook enabled but URL is empty — "
                f"env var '{self.config.url_env}' is not set. Skipping notification.[/yellow]"
            )
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.SKIPPED,
                detail=f"Webhook URL environment variable '{self.config.url_env}' is not set.",
            )

        request_url, body_content, headers = self._render_request_components(variables)
        safe_url = redact_url(request_url)
        if body_content is not None:
            logger.debug(
                "Webhook POST body prepared (%d chars)",
                len(body_content or ""),
            )

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                if body_content is None:
                    response = await safe_request(
                        client, "GET", request_url, headers=headers
                    )
                elif variables.get("message_kind") == "wecom_card":
                    return await self._send_wecom_card(
                        client, request_url, variables
                    )
                else:
                    response = await safe_request(
                        client,
                        "POST",
                        request_url,
                        content=body_content.encode("utf-8"),
                        headers=headers,
                    )

            return self._handle_response_status(response, safe_url)

        except (httpx.InvalidURL, UnsafeURLError) as e:
            self.console.print(
                f"[red]Webhook URL is invalid: {e}[/red]"
            )
            logger.error("Webhook URL invalid: %s, env var: %s", e, self.config.url_env)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="invalid_url",
            )
        except httpx.ConnectError as e:
            self.console.print(
                f"[red]Webhook connection failed: {e}[/red]"
            )
            logger.error("Webhook connection failed: URL=%s, error=%s", safe_url, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="connect",
            )
        except httpx.TimeoutException as e:
            self.console.print(
                f"[red]Webhook request timed out: {e}[/red]"
            )
            logger.error("Webhook timeout: URL=%s, error=%s", safe_url, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="timeout",
            )
        except Exception as e:
            self.console.print(
                f"[red]Webhook call failed unexpectedly: {type(e).__name__}: {e}[/red]"
            )
            logger.error("Webhook unexpected error: URL=%s, type=%s, error=%s", safe_url, type(e).__name__, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.INTERNAL_FAILURE,
                detail=str(e),
                error_type=type(e).__name__,
            )

    def _wecom_digest_fits_markdown(self, variables: dict) -> bool:
        """Return True when the digest fits in one WeCom markdown message."""
        _, body_content, _ = self._render_request_components(variables)
        if body_content is None:
            return False
        content = wecom.markdown_content_from_body(body_content)
        if content is None:
            # Custom non-markdown request bodies cannot be size-checked here;
            # treat them as fitting so the configured template is used.
            return True
        return not wecom.exceeds_markdown_limit(content)

    def _wecom_card_variables(self, variables: dict) -> dict[str, Any]:
        """Collect headline rows and the full digest text for a WeCom card."""
        important_items = variables.get("card_items") or []
        summarizer = variables.get("summarizer")
        lang = str(variables.get("language") or "")
        headlines: list[dict[str, str]] = []
        if summarizer is not None:
            view = summarizer.build_view(important_items, lang)
            for group in view.groups:
                for view_item in group.items:
                    url = wecom.safe_headline_url(view_item.item.url)
                    if url:
                        headlines.append({"title": view_item.title, "url": url})
        return {
            **variables,
            "headlines": headlines,
            "published_url": wecom.published_digest_url(
                self.config.published_url, variables
            ),
        }

    async def _send_wecom_card(
        self,
        client: httpx.AsyncClient,
        request_url: str,
        variables: dict,
    ) -> WebhookDeliveryResult:
        """Send one ``template_card`` for a long digest (no second message)."""
        card_vars = self._wecom_card_variables(variables)
        safe_url = redact_url(request_url)
        published_url = card_vars["published_url"]
        attachment_name = None
        attachment_media_id = None
        body_content = str(variables.get("summary") or "")
        if not published_url:
            upload_url = wecom.upload_media_url(request_url)
            if upload_url:
                attachment_name = wecom.digest_filename(variables)
                upload_result, attachment_media_id = await self._wecom_upload_digest(
                    client, upload_url, attachment_name, body_content
                )
                if upload_result is not None:
                    return upload_result
        labels = get_labels(str(variables.get("language") or ""))
        payload = wecom.build_digest_card(
            title=str(variables.get("message_title") or ""),
            desc=self._wecom_card_desc(variables),
            headlines=card_vars["headlines"],
            digest_label=labels["card_digest_label"],
            read_digest_text=labels["card_read_text"],
            published_url=published_url,
            attachment_name=attachment_name,
            attachment_media_id=attachment_media_id,
        )
        if payload is None:
            self.console.print(
                "[yellow]WeCom card has no link or attachment to open the digest.[/yellow]"
            )
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.SKIPPED,
                detail="WeCom template card needs a published digest URL or attachment.",
            )
        response = await safe_request(
            client,
            "POST",
            request_url,
            content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        return self._handle_response_status(response, safe_url)

    @staticmethod
    def _wecom_card_desc(variables: dict) -> str:
        labels = get_labels(str(variables.get("language") or ""))
        return labels["overview_selected"].format(
            selected=variables.get("important_items", 0),
            total=variables.get("all_items", 0),
        )

    async def _wecom_upload_digest(
        self,
        client: httpx.AsyncClient,
        upload_url: str,
        filename: str,
        content: str,
    ) -> tuple[Optional[WebhookDeliveryResult], Optional[str]]:
        """Upload the digest markdown as a WeCom attachment; return its media_id."""
        safe_upload = redact_url(upload_url)
        try:
            upload_response = await safe_request(
                client,
                "POST",
                upload_url,
                files={
                    "media": (
                        filename,
                        content.encode("utf-8"),
                        "text/markdown; charset=utf-8",
                    )
                },
            )
        except (httpx.InvalidURL, UnsafeURLError) as e:
            logger.error("WeCom upload URL invalid: %s", safe_upload)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="invalid_url",
            ), None
        except httpx.ConnectError as e:
            logger.error("WeCom upload connection failed: URL=%s, error=%s", safe_upload, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="connect",
            ), None
        except httpx.TimeoutException as e:
            logger.error("WeCom upload timeout: URL=%s, error=%s", safe_upload, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="timeout",
            ), None
        if upload_response.status_code != 200:
            return self._handle_response_status(upload_response, safe_upload), None
        try:
            upload_data = upload_response.json()
        except (json.JSONDecodeError, ValueError):
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.PLATFORM_FAILURE,
                status_code=upload_response.status_code,
                detail=upload_response.text[:_MAX_RESPONSE_DETAIL_CHARS],
            ), None
        if not isinstance(upload_data, dict) or upload_data.get("errcode") not in (0, None) or not upload_data.get("media_id"):
            detail = f"WeCom upload failed: {str(upload_data)[:_MAX_RESPONSE_DETAIL_CHARS]}"
            logger.error("WeCom upload error: %s", detail)
            self.console.print(f"[yellow]Webhook response failed: {detail}[/yellow]")
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.PLATFORM_FAILURE,
                status_code=upload_response.status_code,
                detail=detail,
            ), None
        return None, str(upload_data["media_id"])

    def _check_body_error_code(self, body: str) -> Optional[str]:
        """Check if a 2xx response body contains a platform-specific error code.

        Returns a descriptive string if an error is detected, or None if the
        response appears successful.

        Checked patterns:
        - WeCom: {"errcode": non-zero, "errmsg": "..."}
        - Feishu/Lark: {"code": non-zero, "msg": "..."} or {"StatusCode": non-zero}
        - DingTalk: {"errcode": non-zero, "errmsg": "..."}
        - Slack/Discord: {"ok": false}
        """
        try:
            data = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return None
        if not isinstance(data, dict):
            return None

        platform = self.config.platform
        check_all = platform == "generic"

        if platform in ("feishu", "lark") or check_all:
            code = data.get("code") or data.get("StatusCode")
            if code is not None and code != 0:
                msg = data.get("msg") or data.get("StatusMessage") or ""
                return f"Feishu/Lark error (code={code}): {msg}"

        if platform == "wecom":
            errcode = data.get("errcode")
            if errcode is not None and errcode != 0:
                msg = data.get("errmsg") or ""
                return f"WeCom error (errcode={errcode}): {msg}"

        if platform == "dingtalk" or check_all:
            errcode = data.get("errcode")
            if errcode is not None and errcode != 0:
                msg = data.get("errmsg") or ""
                return f"DingTalk error (errcode={errcode}): {msg}"

        if platform in ("slack", "discord") or check_all:
            if data.get("ok") is False:
                error = data.get("error") or ""
                return f"Slack/Discord error: {error}"

        return None

    def _handle_response_status(
        self, response: httpx.Response, safe_url: str
    ) -> WebhookDeliveryResult:
        """Log and display HTTP response status by category.

        Even 2xx responses may contain platform-specific error codes
        in the JSON body (e.g. Feishu code=19001, DingTalk errcode=400,
        Slack ok=false).
        """
        status = response.status_code

        if 200 <= status < 300:
            # Truncating JSON before parsing can hide a platform error.
            error_hint = self._check_body_error_code(response.text)
            if error_hint:
                error_hint = error_hint[:_MAX_RESPONSE_DETAIL_CHARS]
                logger.warning(
                    "Webhook 2xx but body contains error: URL=%s, status=%d, error=%s",
                    safe_url, status, error_hint,
                )
                self.console.print(
                    f"[yellow]Webhook response failed (status={status}): {error_hint}[/yellow]"
                )
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.PLATFORM_FAILURE,
                    status_code=status,
                    detail=error_hint,
                )
            else:
                logger.info("Webhook sent OK. URL: %s, status=%d", safe_url, status)
                self.console.print(
                    f"[green]Webhook sent successfully (status={status})[/green]"
                )
                return WebhookDeliveryResult(
                    WebhookDeliveryStatus.SUCCESS,
                    status_code=status,
                )

        body = response.text[:_MAX_RESPONSE_DETAIL_CHARS]
        if 300 <= status < 400:
            location = response.headers.get("location", "")
            self.console.print(
                f"[yellow]Webhook received redirect (status={status})[/yellow]"
            )
            logger.warning(
                "Webhook redirect: URL=%s, status=%d, location=%s",
                safe_url, status, location,
            )
        elif 400 <= status < 500:
            self.console.print(
                f"[red]Webhook client error (status={status})[/red]"
            )
            logger.error(
                "Webhook client error: URL=%s, status=%d",
                safe_url, status,
            )
        elif 500 <= status < 600:
            self.console.print(
                f"[red]Webhook server error (status={status})[/red]"
            )
            logger.error(
                "Webhook server error: URL=%s, status=%d",
                safe_url, status,
            )
        else:
            self.console.print(
                f"[red]Webhook unexpected status={status}: {body}[/red]"
            )
            logger.error("Webhook unexpected status: URL=%s, status=%d", safe_url, status)

        return WebhookDeliveryResult(
            WebhookDeliveryStatus.HTTP_FAILURE,
            status_code=status,
            detail=body,
        )

    async def send_daily_summary(
        self,
        summary: str,
        important_items: List[ContentItem],
        all_items_count: int,
        date: str,
        lang: str,
        summarizer: DailySummarizer,
    ) -> list[WebhookDeliveryResult]:
        """Return one result per message in delivery order, or [] for a filtered language.

        Args:
            summary: Full markdown summary text
            important_items: List of important content items
            all_items_count: Total number of items fetched
            date: Date string (YYYY-MM-DD)
            lang: Language code ("en" or "zh")
            summarizer: DailySummarizer instance for generating webhook overviews
        """
        messages = self.build_daily_summary_messages(
            summary=summary,
            important_items=important_items,
            all_items_count=all_items_count,
            date=date,
            lang=lang,
            summarizer=summarizer,
        )
        if not messages:
            self.console.print(
                f"{self.icons['webhook_skip']} Skipping {lang.upper()} webhook notification "
                f"(filtered by webhook.languages)"
            )
            return []

        self.console.print(
            f"{self.icons['webhook']} Sending {lang.upper()} webhook notification..."
        )
        return [await self.notify(message) for message in messages]

    async def send_failure(
        self,
        date: str,
        error_message: str,
    ) -> None:
        """Send webhook notification when the pipeline fails.

        Args:
            date: Date string (YYYY-MM-DD)
            error_message: Description of the failure
        """
        self.console.print(
            f"{self.icons['webhook']} Sending webhook failure notification..."
        )
        await self.notify(
            {
                "date": date,
                "language": "",
                "important_items": 0,
                "all_items": 0,
                "result": "failed",
                "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
                "message_title": "Horizon generation failed",
                "message_kind": "failure",
                "summary": f"generation failed: {error_message}",
            }
        )
