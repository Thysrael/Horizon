"""Webhook notification service for Horizon."""

import asyncio
import json
import logging
import re
from collections.abc import Callable
from rich.console import Console
from dataclasses import asdict, dataclass
from enum import Enum
from urllib.parse import quote, urlsplit, urlunsplit
from datetime import datetime, timezone
from typing import Any, List, Optional, Union, cast
import httpx

from ..common.environment import getenv
from ..ai.localization import get_labels
from ..ai.markdown_utils import clean_app_summary_markdown
from ..ai.summarizer import DailySummarizer, DailySummaryView
from ..cli.icons import get_icons
from ..common.retry import retry_delay_within_budget
from ..common.url_security import UnsafeURLError, safe_request, validate_http_url
from ..models import ContentItem, WebhookConfig, language_allowed
from . import feishu, wecom

logger = logging.getLogger(__name__)

_MAX_RESPONSE_DETAIL_CHARS = 500
RATE_LIMIT_RETRIES = 3


@dataclass
class _RetryBudget:
    """Total sleep allowance for one delivery batch, not per message."""

    remaining: float = 60.0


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


def _render_encoded(
    template: str, variables: dict, escape: Callable[[str], str] = lambda value: quote(value, safe="")
) -> str:
    """Encode substituted values without escaping the template's own delimiters."""

    def encode(match: re.Match) -> str:
        value = cast(str, _render(match.group(), variables))
        # Unknown placeholders stay unchanged.
        return value if value == match.group() else escape(value)

    return _PLACEHOLDER_RE.sub(encode, template)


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


def _escape_json(value: str) -> str:
    """Escape a value for use inside a JSON string."""
    return json.dumps(value, ensure_ascii=False)[1:-1]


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


def _host_matches_domains(host: str, domains: tuple[str, ...]) -> bool:
    """Return True if host equals or is a subdomain of any domain in domains."""
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def redact_url(url: str) -> str:
    """Return a log-safe URL without query strings, fragments, credentials, or known webhook tokens."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    if not parts.scheme or not parts.netloc:
        return "<redacted-url>"

    netloc = parts.netloc
    if "@" in netloc:
        hostport = netloc.rsplit("@", 1)[1]
        if not hostport:
            return "<redacted-url>"
        netloc = f"<redacted>@{hostport}"

    path = parts.path
    host = (parts.hostname or "").lower().rstrip(".")
    if _host_matches_domains(host, ("discord.com", "discordapp.com")):
        path = re.sub(
            r"(?i)(/api/(?:v\d+/)?webhooks/\d+/)[^/]+",
            r"\1<redacted>",
            path,
        )
    elif host in {"hooks.slack.com", "hooks.slack-gov.com"} and path.lower().startswith(
        "/services/"
    ):
        path = "/services/<redacted>"
    elif _host_matches_domains(host, ("feishu.cn", "larksuite.com", "larkoffice.com")):
        path = re.sub(
            r"(?i)(/open-apis/bot/v\d+/hook/)[^/]+",
            r"\1<redacted>",
            path,
        )

    return urlunsplit((parts.scheme, netloc, path, "", ""))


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
            ValueError: If the URL has wrong scheme, no hostname,
                        or is structurally invalid
        """
        url = url.strip()
        # Remove shell escape artifacts: \? \= \& \% before query chars
        url = re.sub(r"\\([?=&%])", r"\1", url)
        try:
            validate_http_url(url)
            httpx.URL(url)
        except (httpx.InvalidURL, UnsafeURLError) as e:
            raise ValueError(
                f"Webhook URL is structurally invalid: '{redact_url(url)}' — {e} "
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

        raw_url = getenv(self.config.url_env, "")
        if not raw_url.strip():
            # env var name configured, but the env var itself doesn't exist or is empty
            logger.warning(
                "Webhook enabled but env var '%s' is not set or empty, skipping notification.",
                self.config.url_env,
            )
            self.console.print(
                f"Webhook enabled but env var '{self.config.url_env}' is not set or empty "
                "in your environment. Skipping notification.", style="yellow", markup=False,
            )
            return

        # env var has a value — validate the URL value (strip + scheme + hostname + httpx check)
        self.url = self._validate_url(raw_url)

    def _render_request_components(
        self, variables: dict
    ) -> tuple[str, str | None, dict[str, str]]:
        """Render the final request URL, body, and headers for the given variables."""

        request_url = _render_encoded(self.url or "", variables)
        headers = _extract_headers(self.config.headers)
        headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}
        card = variables.get("_wecom_card")
        if card is not None:
            headers["Content-Type"] = "application/json"
            return request_url, card.render(), headers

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
            elif isinstance(raw_body, str) and re.match(r"[\w.%+~\[\]-]+=", raw_body):
                # Detect field=value on the template: a raw #{summary} can itself contain "=".
                body_content = _render_encoded(raw_body, body_variables)
            elif isinstance(raw_body, str) and raw_body.strip():
                rendered = cast(str, _render(raw_body, body_variables))
                body_content = rendered
                if _isjson(rendered):
                    # A quote or line break in a value would break a JSON template. A value
                    # that is JSON itself only parses as it is.
                    escaped = _render_encoded(raw_body, body_variables, _escape_json)
                    for candidate in (escaped, rendered):
                        try:
                            json.loads(candidate)
                        except json.JSONDecodeError:
                            continue
                        body_content, content_type = candidate, "application/json"
                        break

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
        request_url, body_content, headers = self._render_request_components(variables)
        preview = {
            "url": redact_url(request_url),
            "body": body_content,
            "headers": redact_headers(headers),
        }
        card = variables.get("_wecom_card")
        if card and card.filename and body_content:
            upload_url = wecom.upload_media_url(request_url)
            preview["wecom_attachment_upload"] = {
                "url": redact_url(upload_url) if upload_url else None,
                "filename": card.filename,
            }
        return preview

    def build_daily_summary_messages(
        self,
        summary: str,
        important_items: List[ContentItem] | DailySummaryView,
        all_items_count: int,
        date: str,
        lang: str,
        summarizer: DailySummarizer,
    ) -> List[dict[str, Any]]:
        """Build the variables for all webhook messages for one language."""
        if not language_allowed(lang, self.config.languages):
            return []

        # The publisher already grouped this language's items for the Markdown digest.
        if isinstance(important_items, DailySummaryView):
            view = important_items
            if view.language != lang:
                raise ValueError("Summary view language does not match the webhook language")
        else:
            view = summarizer.build_view(important_items, lang)

        base_vars = {
            "date": date,
            "language": lang,
            "important_items": view.item_count,
            "all_items": all_items_count,
            "result": "success",
            "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
        }

        if self._can_use_feishu_collapsible():
            message = feishu.build_collapsible_message(
                view=view,
                all_items_count=all_items_count,
                date=date,
                summarizer=summarizer,
            )
            return [{**base_vars, **message}]

        if self.config.delivery == "summary_and_items":
            item_messages: List[dict[str, Any]] = []
            overview_message = {
                **base_vars,
                "message_title": get_labels(lang)["title_overview"].format(date=date),
                "message_kind": "overview",
                "summary": summarizer.render_view(view, date, all_items_count, overview=True),
            }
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

        message = {
            **base_vars,
            "message_title": get_labels(lang)["title_daily"].format(date=date),
            "message_kind": "summary",
            "summary": summary,
        }
        if self._is_wecom():
            _, body, _ = self._render_request_components(message)
            if wecom.needs_card(body):
                message["message_kind"] = "wecom_card"
                message["_wecom_card"] = wecom.build_digest_card(
                    message, view, self.config.published_url
                )
        return [message]

    async def notify(self, variables: dict, *, budget: _RetryBudget | None = None) -> WebhookDeliveryResult:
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
                "Webhook enabled but URL is empty (env var %s not set or empty), skipping notification.",
                self.config.url_env,
            )
            self.console.print(
                "Webhook enabled but URL is empty — "
                f"env var '{self.config.url_env}' is not set or empty. Skipping notification.", style="yellow", markup=False,
            )
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.SKIPPED,
                detail=f"Webhook URL environment variable '{self.config.url_env}' is not set or empty.",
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
                card = variables.get("_wecom_card")
                if card and not body_content:
                    return WebhookDeliveryResult(
                        WebhookDeliveryStatus.SKIPPED, detail="WeCom card requires a link to open."
                    )
                if card and card.filename:
                    upload_url = wecom.upload_media_url(request_url)
                    if not upload_url:
                        return WebhookDeliveryResult(
                            WebhookDeliveryStatus.SKIPPED, detail="Cannot derive WeCom upload URL."
                        )
                    upload = await safe_request(
                        client, "POST", upload_url, **card.upload_options(variables["summary"], headers)
                    )
                    if not upload.is_success:
                        return self._handle_response_status(upload, redact_url(upload_url))
                    media_id = wecom.uploaded_media_id(upload.text)
                    if not media_id:
                        detail = self._check_body_error_code(upload.text) or "WeCom upload returned no media_id."
                        detail = detail[:_MAX_RESPONSE_DETAIL_CHARS]
                        self.console.print(detail, style="yellow", markup=False)
                        return WebhookDeliveryResult(
                            WebhookDeliveryStatus.PLATFORM_FAILURE, status_code=upload.status_code, detail=detail,
                        )
                    body_content = card.render(media_id)
                budget = budget or _RetryBudget()
                method = "GET" if body_content is None else "POST"
                body_kwargs = {} if body_content is None else {"content": body_content.encode("utf-8")}
                for attempt in range(RATE_LIMIT_RETRIES + 1):
                    response = await safe_request(client, method, request_url, headers=headers, **body_kwargs)
                    if response.status_code != 429 or attempt == RATE_LIMIT_RETRIES:
                        break
                    wait = retry_delay_within_budget(response.headers.get("Retry-After"), budget=budget.remaining)
                    if wait is None:
                        break
                    budget.remaining -= wait
                    self.console.print(f"[yellow]Webhook rate limited, retrying in {wait:g}s[/yellow]")
                    await asyncio.sleep(wait)

            return self._handle_response_status(response, safe_url)

        except (httpx.InvalidURL, UnsafeURLError) as e:
            self.console.print(
                f"Webhook URL is invalid: {e}", style="red", markup=False
            )
            logger.error("Webhook URL invalid: %s, env var: %s", e, self.config.url_env)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="invalid_url",
            )
        except httpx.ConnectError as e:
            self.console.print(
                f"Webhook connection failed: {e}", style="red", markup=False
            )
            logger.error("Webhook connection failed: URL=%s, error=%s", safe_url, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="connect",
            )
        except httpx.TimeoutException as e:
            self.console.print(
                f"Webhook request timed out: {e}", style="red", markup=False
            )
            logger.error("Webhook timeout: URL=%s, error=%s", safe_url, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.NETWORK_FAILURE,
                detail=str(e),
                error_type="timeout",
            )
        except Exception as e:
            self.console.print(
                f"Webhook call failed unexpectedly: {type(e).__name__}: {e}", style="red", markup=False
            )
            logger.error("Webhook unexpected error: URL=%s, type=%s, error=%s", safe_url, type(e).__name__, e)
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.INTERNAL_FAILURE,
                detail=str(e),
                error_type=type(e).__name__,
            )

    def _check_body_error_code(self, body: str) -> Optional[str]:
        """Check if a 2xx response body contains a platform-specific error code.

        Returns a descriptive string if an error is detected, or None if the
        response appears successful.

        Checked patterns:
        - WeCom: {"errcode": non-zero, "errmsg": "..."}
        - Feishu/Lark: {"code": non-zero, "msg": "..."} or {"StatusCode": non-zero};
          code 200 is a success for generic webhooks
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
            # Services outside Feishu, such as Bark, answer {"code": 200} on success.
            accepted = (None, 0, 200) if check_all else (None, 0)
            if code not in accepted:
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
                    f"Webhook response failed (status={status}): {error_hint}", style="yellow", markup=False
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
                f"Webhook unexpected status={status}: {body}", style="red", markup=False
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
        important_items: List[ContentItem] | DailySummaryView,
        all_items_count: int,
        date: str,
        lang: str,
        summarizer: DailySummarizer,
    ) -> list[WebhookDeliveryResult]:
        """Return one result per message in delivery order, or [] for a filtered language.

        Args:
            summary: Full markdown summary text
            important_items: Localized summary view or enriched items for a standalone delivery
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
                "(filtered by webhook.languages)", markup=False,
            )
            return []

        self.console.print(
            f"{self.icons['webhook']} Sending {lang.upper()} webhook notification...", markup=False,
        )
        budget = _RetryBudget()
        results = []
        for message in messages:
            result = await self.notify(message, budget=budget)
            results.append(result)
            if result.status_code == 429:
                remaining = len(messages) - len(results)
                if remaining:
                    detail = "Not sent because the webhook is still rate limited."
                    self.console.print(f"Skipping {remaining} webhook messages: rate limit.", style="yellow")
                    results.extend([WebhookDeliveryResult(WebhookDeliveryStatus.SKIPPED, detail=detail)] * remaining)
                break
        return results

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
