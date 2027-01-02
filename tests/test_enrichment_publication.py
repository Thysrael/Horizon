import asyncio
from datetime import datetime, timedelta, timezone
from io import StringIO
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from rich.console import Console

from src.ai.enricher import EnrichmentBatchResult
from src.ai.tokens import record_usage, reset_usage
from src.models import (
    AIConfig,
    ArtifactSource,
    ClassificationResult,
    Config,
    ContentAnalysis,
    ContentArtifact,
    ContentBlock,
    ContentItem,
    EmailConfig,
    ProcessingResult,
    SourcesConfig,
    SourceType,
    WeChatConfig,
    WebhookConfig,
)
from src.orchestrator import HorizonOrchestrator
from src.scrapers.collector import FetchReport, SourceFetchOutcome
from src.services.pages import _escape_jekyll_liquid
from src.services.webhook import WebhookDeliveryResult, WebhookDeliveryStatus, WebhookNotifier
from src.services.wechat import WeChatDeliveryResult, WeChatDeliveryStatus, WeChatNotifier
from src.storage.manager import StorageManager


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    config = Config(
        ai=AIConfig(provider="openai", model="test", api_key_env="TEST_API_KEY", languages=["zh"]),
        sources=SourcesConfig(),
    )
    orchestrator = HorizonOrchestrator(
        config, StorageManager(str(tmp_path / "data")),
        console=Console(file=StringIO()),
    )
    items = [
        ContentItem(
            id=f"rss:test:{index}", source_type=SourceType.RSS,
            title=f"Original English title {index}",
            url=f"https://example.com/{index}",
            published_at=datetime.now(timezone.utc),
            processing=ProcessingResult(
                classification=ClassificationResult(profile="tech-news", method="source_override"),
                analysis=ContentAnalysis(score=8, reason="test", summary="English analysis fallback."),
            ),
        )
        for index in range(2)
    ]
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "success", items)])
    monkeypatch.setattr(orchestrator.collector, "fetch", AsyncMock(return_value=report))
    orchestrator.ai_client = AsyncMock()
    monkeypatch.setattr("src.ai.analyzer.ContentAnalyzer.analyze_batch", AsyncMock(return_value=items))
    monkeypatch.setattr(orchestrator, "select_digest_items", AsyncMock(return_value=SimpleNamespace(items=items)))
    orchestrator.publisher.webhook = AsyncMock()
    orchestrator.publisher.webhook.send_daily_summary.return_value = [
        WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS)
    ]
    orchestrator.publisher.wechat = AsyncMock()
    orchestrator.publisher.wechat.send_daily_summary.return_value = WeChatDeliveryResult(WeChatDeliveryStatus.SUCCESS)
    monkeypatch.chdir(tmp_path)
    return orchestrator, items


def test_run_keeps_collection_date_when_analysis_crosses_midnight(pipeline, tmp_path, monkeypatch):
    orchestrator, _ = pipeline
    orchestrator.select_digest_items.return_value.items = []
    started = datetime(2026, 12, 10, 23, 55, tzinfo=timezone.utc)
    clock = Mock()
    clock.now.return_value = started
    monkeypatch.setattr("src.orchestrator.datetime", clock)

    def analyze(items):
        clock.now.return_value = started + timedelta(minutes=7)
        return items

    orchestrator.analyzer.analyze_batch.side_effect = analyze
    asyncio.run(orchestrator.run(force_hours=24))

    orchestrator.collector.fetch.assert_awaited_once_with(started - timedelta(hours=24))
    assert (orchestrator.storage.summaries_dir / "horizon-2026-12-10-zh.md").is_file()
    assert (tmp_path / "docs/_posts/2026-12-10-summary-zh.md").is_file()
    assert orchestrator.publisher.webhook.send_daily_summary.await_args.kwargs["date"] == "2026-12-10"


def test_run_counts_current_tokens_and_skips_filtered_languages(pipeline, request):
    request.addfinalizer(reset_usage)
    orchestrator, _ = pipeline
    orchestrator.select_digest_items.return_value.items = []
    publisher = orchestrator.publisher
    publisher.webhook.send_daily_summary.return_value = []
    publisher.wechat = WeChatNotifier(WeChatConfig(enabled=True, languages=["en"]), orchestrator.storage)

    def analyze(batch):
        record_usage("openai", 1200, 30)
        return batch

    orchestrator.analyzer.analyze_batch.side_effect = analyze
    record_usage("previous-run", 50)
    asyncio.run(orchestrator.run())

    output = " ".join(orchestrator.console.file.getvalue().split())
    assert "Horizon completed successfully" in output
    assert "Analysis 2 succeeded, 0 failed" in output
    assert "Selection 0 selected" in output
    assert "Enrichment Skipped" in output
    assert "Delivery ZH Webhook skipped, WeChat skipped" in output
    assert "Tokens 1,230 (in: 1,200, out: 30) via openai" in output
    assert "previous-run" not in output
    summary = publisher.webhook.send_daily_summary.await_args.kwargs["summary"]
    assert "  \n> ◈ 1.2k tokens · ⏱\ufe0e " in summary


@pytest.mark.parametrize("channel, raises, expected", [
    ("email", False, "Email 1/2"),
    ("webhook", False, "Webhook 1/2"),
    ("wechat", False, "WeChat 0/1"),
    ("pages", False, "Pages copy failed: ZH, EN"),
    ("email", True, "Email failed, Webhook 1/1, WeChat 1/1"),
    ("webhook", True, "Email 2/2, Webhook failed, WeChat 1/1"),
    ("wechat", True, "Email 2/2, Webhook 1/1, WeChat failed"),
])
def test_run_warns_on_incomplete_delivery_without_failing_the_digest(pipeline, tmp_path, channel, raises, expected):
    orchestrator, _ = pipeline
    orchestrator.select_digest_items.return_value.items = []
    publisher = orchestrator.publisher
    publisher.languages = ["zh", "en"]
    publisher.email = Mock()
    publisher.email.config.imap_enabled = False
    for address in ("a@example.com", "b@example.com"):
        orchestrator.storage.add_subscriber(address)
    publisher.email.send_daily_summary.return_value = 2
    if raises:
        send = getattr(publisher, channel).send_daily_summary
        send.side_effect = [RuntimeError("offline"), send.return_value]
    elif channel == "email":
        publisher.email.send_daily_summary.side_effect = [1, 2]
    elif channel == "webhook":
        sent = WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS)
        publisher.webhook.send_daily_summary.side_effect = [
            [sent, WebhookDeliveryResult(WebhookDeliveryStatus.HTTP_FAILURE)],
            [sent],
        ]
    elif channel == "wechat":
        publisher.wechat.send_daily_summary.side_effect = [
            WeChatDeliveryResult(WeChatDeliveryStatus.SKIPPED, "No session"),
            WeChatDeliveryResult(WeChatDeliveryStatus.SUCCESS, chunks_sent=3),
        ]
    elif channel == "pages":
        (tmp_path / "docs").write_text("not a directory")

    asyncio.run(orchestrator.run())

    output = " ".join(orchestrator.console.file.getvalue().split())
    assert "Horizon completed with warnings" in output
    assert "Saved locally: ZH, EN" in output
    assert "Delivery EN Email 2/2, Webhook 1/1, WeChat 1/1" in output
    assert expected in output
    publisher.webhook.send_failure.assert_not_awaited()
    publisher.wechat.send_failure.assert_not_awaited()


def test_subscription_errors_do_not_block_publication_or_invent_recipient_counts(pipeline):
    orchestrator, _ = pipeline
    orchestrator.select_digest_items.return_value.items = []
    publisher = orchestrator.publisher
    publisher.languages = ["zh", "en"]
    publisher.email = Mock()
    publisher.email.config.imap_enabled = True
    publisher.email.check_subscriptions.side_effect = RuntimeError("IMAP unavailable")
    path = orchestrator.storage.data_dir / "subscribers.json"
    path.write_text("{broken")

    asyncio.run(orchestrator.run())

    output = " ".join(orchestrator.console.file.getvalue().split())
    assert "IMAP unavailable" in output
    assert "Invalid subscriber file" in output
    assert "Horizon completed with warnings" in output
    for lang in publisher.languages:
        assert f"Delivery {lang.upper()} Email failed, Webhook 1/1, WeChat 1/1" in output
        assert list(orchestrator.storage.summaries_dir.glob(f"*-{lang}.md"))
    publisher.email.send_daily_summary.assert_not_called()
    assert path.read_text() == "{broken"


def test_failure_notifications_do_not_mask_local_archive_error(pipeline, monkeypatch):
    orchestrator, _ = pipeline
    orchestrator.select_digest_items.return_value.items = []
    monkeypatch.setattr(orchestrator.storage, "save_daily_summary", Mock(side_effect=OSError("disk full")))
    publisher = orchestrator.publisher
    publisher.webhook.send_failure.side_effect = RuntimeError("webhook offline")
    publisher.wechat.send_failure.side_effect = RuntimeError("wechat offline")

    with pytest.raises(OSError, match="disk full"):
        asyncio.run(orchestrator.run())

    output = orchestrator.console.file.getvalue()
    assert "webhook offline" in output and "wechat offline" in output
    for notifier in (publisher.webhook, publisher.wechat):
        notifier.send_daily_summary.assert_not_awaited()
        assert notifier.send_failure.await_args.kwargs["error_message"] == "disk full"


def test_single_partially_translated_story_publishes_only_the_usable_language(pipeline):
    orchestrator, items = pipeline
    orchestrator.select_digest_items.return_value.items = items[:1]
    orchestrator.config.ai.languages = orchestrator.publisher.languages = ["zh", "en"]
    orchestrator.ai_client.complete.side_effect = [
        '{"tool_requests":[]}', "{", "{",
        '{"title":"Published story","blocks":['
        '{"id":"summary","title":"Summary","content":"A new release."},'
        '{"id":"background","title":"Background","content":"An older release."}]}',
    ]

    asyncio.run(orchestrator.run())

    path, = orchestrator.storage.summaries_dir.glob("*.md")
    assert path.name.endswith("-en.md") and "Published story" in path.read_text()
    assert "1 partial, 0 failed" in orchestrator.console.file.getvalue()
    assert [call.kwargs["lang"] for call in orchestrator.publisher.webhook.send_daily_summary.await_args_list] == ["en"]
    orchestrator.publisher.webhook.send_failure.assert_not_awaited()


@pytest.mark.parametrize("shared_id", [False, True])
def test_partial_enrichment_excludes_failures_from_digest_and_delivery(pipeline, tmp_path, monkeypatch, shared_id):
    orchestrator, items = pipeline
    successful, failed = items
    if shared_id:
        # The same source item can be routed to multiple processing profiles.
        failed.id = successful.id
        failed.processing.classification.profile = "tech-blog"
    successful.processing.artifacts["zh"] = ContentArtifact(
        language="zh", title="中文标题",
        blocks=[ContentBlock(id="summary", title="摘要", content="中文摘要。", primary=True)],
    )
    monkeypatch.setattr(orchestrator, "enrich_items", AsyncMock(return_value=EnrichmentBatchResult(
        succeeded_ids=[successful.id], failures=[(failed.id, "Invalid enrichment tool plan")],
    )))

    asyncio.run(orchestrator.run())

    output = " ".join(orchestrator.console.file.getvalue().split())
    assert "Horizon completed with warnings" in output
    assert "Enrichment 1 succeeded, 1 failed" in output
    summary_path, = orchestrator.storage.summaries_dir.glob("*.md")
    summary = summary_path.read_text(encoding="utf-8")
    post_path, = (tmp_path / "docs" / "_posts").glob("*.md")
    for text in (summary, post_path.read_text(encoding="utf-8")):
        assert "从 2 条内容中筛选出 1 条重要资讯" in text
        assert "中文标题" in text
        assert "中文摘要。" in text
        assert "Original English title" not in text
        assert "English analysis fallback" not in text
        assert str(failed.url) not in text
    delivery = orchestrator.publisher.webhook.send_daily_summary.await_args.kwargs
    assert delivery["summary"] == summary
    group, = delivery["important_items"].groups
    assert [entry.item for entry in group.items] == [successful]
    assert delivery["all_items_count"] == 2
    orchestrator.publisher.wechat.send_daily_summary.assert_awaited_once_with(summary, "zh")
    orchestrator.publisher.webhook.send_failure.assert_not_awaited()


def test_all_analysis_failures_abort_publication(pipeline):
    orchestrator, items = pipeline
    items[0].processing = None
    items[1].processing.analysis.score = None
    orchestrator.select_digest_items.return_value = SimpleNamespace(items=[])

    with pytest.raises(RuntimeError, match="AI analysis failed for all 2 items"):
        asyncio.run(orchestrator.run())

    orchestrator.select_digest_items.assert_not_awaited()
    assert not list(orchestrator.storage.summaries_dir.glob("*.md"))
    for notifier in (orchestrator.publisher.webhook, orchestrator.publisher.wechat):
        notifier.send_daily_summary.assert_not_awaited()
        notifier.send_failure.assert_awaited_once()


def test_brackets_in_failed_enrichment_ids_are_printed_as_text(pipeline, monkeypatch):
    orchestrator, items = pipeline
    failed_id = "gdelt:article:https://example.com/?path=[/app]"
    monkeypatch.setattr("src.orchestrator.ContentEnricher.enrich_batch", AsyncMock(return_value=EnrichmentBatchResult(
        succeeded_ids=[items[0].id], failures=[(failed_id, "Invalid enrichment tool plan")],
    )))

    asyncio.run(orchestrator.enrich_items(items))

    assert failed_id in "".join(orchestrator.console.file.getvalue().split())


def test_all_enrichment_failures_abort_publication(pipeline, tmp_path, monkeypatch):
    orchestrator, items = pipeline
    monkeypatch.setattr(orchestrator, "enrich_items", AsyncMock(return_value=EnrichmentBatchResult(
        failures=[(item.id, "Invalid enrichment tool plan") for item in items],
    )))

    with pytest.raises(RuntimeError, match="Enrichment failed for all 2 selected items"):
        asyncio.run(orchestrator.run())

    output = " ".join(orchestrator.console.file.getvalue().split())
    assert "Horizon failed" in output
    assert "Enrichment 0 succeeded, 2 failed" in output
    assert "Publication" not in output
    assert not list(orchestrator.storage.summaries_dir.glob("*.md"))
    assert not (tmp_path / "docs" / "_posts").exists()
    for notifier in (orchestrator.publisher.webhook, orchestrator.publisher.wechat):
        notifier.send_daily_summary.assert_not_awaited()
        notifier.send_failure.assert_awaited_once()


def test_empty_selection_still_publishes_empty_digest(pipeline, monkeypatch):
    orchestrator, items = pipeline
    items[0].processing.analysis.score = 0
    items[1].processing.analysis.score = None
    monkeypatch.setattr(orchestrator, "select_digest_items", AsyncMock(return_value=SimpleNamespace(items=[])))
    monkeypatch.setattr(orchestrator, "enrich_items", AsyncMock(return_value=EnrichmentBatchResult()))

    asyncio.run(orchestrator.run())

    output = " ".join(orchestrator.console.file.getvalue().split())
    assert "Horizon completed with warnings" in output
    assert "Analysis 1 succeeded, 1 failed" in output
    assert len(list(orchestrator.storage.summaries_dir.glob("*.md"))) == 1
    assert orchestrator.publisher.webhook.send_daily_summary.await_args.kwargs["important_items"].groups == []
    orchestrator.publisher.webhook.send_failure.assert_not_awaited()


def test_pages_write_failure_does_not_block_local_archive_or_delivery(pipeline, tmp_path):
    orchestrator, _ = pipeline
    (tmp_path / "docs").write_text("not a directory")
    publisher = orchestrator.publisher
    asyncio.run(publisher.publish([], total_fetched=2, date="2026-04-01"))

    summary = (orchestrator.storage.summaries_dir / "horizon-2026-04-01-zh.md").read_text(encoding="utf-8")
    assert "Failed to copy" in orchestrator.console.file.getvalue()
    publisher.webhook.send_daily_summary.assert_awaited_once()
    publisher.wechat.send_daily_summary.assert_awaited_once_with(summary, "zh")


def test_publisher_reuses_one_view_per_language_for_multipart_delivery(pipeline, monkeypatch):
    orchestrator, items = pipeline
    publisher = orchestrator.publisher
    publisher.languages = ["zh", "en"]
    monkeypatch.setenv("TEST_WEBHOOK_URL", "https://example.com/hook")
    publisher.webhook = WebhookNotifier(
        WebhookConfig(enabled=True, url_env="TEST_WEBHOOK_URL", delivery="summary_and_items")
    )
    publisher.webhook.notify = AsyncMock(return_value=WebhookDeliveryResult(WebhookDeliveryStatus.SUCCESS))
    build = Mock(wraps=publisher.summarizer.build_view)
    monkeypatch.setattr(publisher.summarizer, "build_view", build)
    for item, lang in zip(items, publisher.languages, strict=True):
        item.processing.artifacts[lang] = ContentArtifact(
            language=lang, title=f"Title {lang}",
            blocks=[ContentBlock(id="summary", title="Summary", content="Text", primary=True)],
        )

    info = "◈ 126.8k tokens · ⏱\ufe0e 2m 36s"
    asyncio.run(publisher.publish(items, total_fetched=5, date="2026-04-01", generation_info=info))

    assert [call.args for call in build.call_args_list] == [([items[0]], "zh"), ([items[1]], "en")]
    messages = [call.args[0] for call in publisher.webhook.notify.await_args_list]
    assert [(m["language"], m["message_kind"]) for m in messages] == [
        ("zh", "overview"), ("zh", "item"), ("en", "overview"), ("en", "item"),
    ]
    for message in messages:
        assert message["all_items"] == 5 and message["important_items"] == 1
        assert f"Title {message['language']}" in message["summary"]
        assert message["summary"].count(info) == int(message["message_kind"] == "overview")
    for lang in publisher.languages:
        saved = orchestrator.storage.summaries_dir / f"horizon-2026-04-01-{lang}.md"
        post = publisher.storage.data_dir.parent / "docs" / "_posts" / f"2026-04-01-summary-{lang}.md"
        for path in (saved, post):
            text = path.read_text(encoding="utf-8")
            assert text.count(info) == 1
            assert f"  \n> {info}\n\n---" in text


@pytest.mark.parametrize("enabled,imap_enabled", [(False, True), (True, False), (True, True)])
def test_email_delivery_does_not_require_imap(tmp_path, monkeypatch, enabled, imap_enabled):
    config = Config(
        ai=AIConfig(provider="openai", model="test", api_key_env="TEST_API_KEY"),
        sources=SourcesConfig(),
        email=EmailConfig(
            enabled=enabled, imap_enabled=imap_enabled, email_address="news@example.com",
            smtp_server="smtp.example.com", imap_server="imap.example.com",
        ),
    )
    storage = StorageManager(str(tmp_path / "data"))
    storage.add_subscriber("reader@example.com")
    check, send = Mock(), Mock(return_value=1)
    monkeypatch.setattr("src.services.email.EmailManager.check_subscriptions", check)
    monkeypatch.setattr("src.services.email.EmailManager.send_daily_summary", send)
    publisher = HorizonOrchestrator(config, storage).publisher
    monkeypatch.chdir(tmp_path)
    publisher.check_subscriptions()
    asyncio.run(publisher.publish([], total_fetched=2, date="2026-04-01"))

    assert check.called == (enabled and imap_enabled)
    if enabled:
        summary = (storage.summaries_dir / "horizon-2026-04-01-en.md").read_text(encoding="utf-8")
        send.assert_called_once_with(
            summary, "Horizon Summary (EN) - 2026-04-01", ["reader@example.com"], language="en"
        )
    else:
        send.assert_not_called()


_LIQUID_ENDRAW_RE = re.compile(r"\{%-?\s*endraw\s*-?%\}", re.IGNORECASE)
_LIQUID_RAW_RE = re.compile(r"\{%-?\s*raw\s*-?%\}", re.IGNORECASE)


def _assert_no_unescaped_liquid_outside_raw(body: str) -> None:
    """Verify every token outside {% raw %}...{% endraw %} is empty or our safe '{%' literal."""
    pos = 0
    for raw_match in _LIQUID_RAW_RE.finditer(body):
        outside = body[pos:raw_match.start()]
        assert (
            outside.strip() == ""
            or re.fullmatch(r"\{\{\s*'\{%'\s*\}\}-?\s*endraw\s*-?%\}", outside.strip(), re.IGNORECASE)
        ), f"Unsafe content outside raw block: {outside!r}"
        end_match = _LIQUID_ENDRAW_RE.search(body, raw_match.end())
        assert end_match is not None, "Unclosed {% raw %} block"
        pos = end_match.end()
    trailing = body[pos:]
    assert trailing.strip() == "", f"Unsafe trailing content outside raw block: {trailing!r}"


def test_escape_jekyll_liquid_neutralizes_endraw_breakouts():
    assert _escape_jekyll_liquid("") == ""

    plain = _escape_jekyll_liquid("Hello {{ site.github.token }} and {% include x.html %}")
    assert plain.startswith("{% raw %}\n")
    assert plain.endswith("\n{% endraw %}\n")
    _assert_no_unescaped_liquid_outside_raw(plain)

    breakout_payload = (
        "Before {% endraw %}{{ site.time }}"
        " middle {%- endraw -%}{{ 7*7 }}"
        " upper {% ENDRAW %}{% assign x = 1 %}"
        " multi {% \n endraw \n %}{{ x }}"
    )
    escaped = _escape_jekyll_liquid(breakout_payload)
    _assert_no_unescaped_liquid_outside_raw(escaped)
    assert "site.time" in escaped
    assert "{% endraw %}{{ '{%' }} endraw %}" in escaped


@pytest.mark.parametrize("lang", ["pa", "si", "ar"])
def test_only_pages_styles_source_and_tags(pipeline, tmp_path, lang):
    from src.ai.localization import get_labels

    orchestrator, items = pipeline
    publisher = orchestrator.publisher
    publisher.languages = [lang]
    item = items[0]
    item.source_type = SourceType.GOOGLE_NEWS
    item.author = "Publisher"
    item.metadata["discussion_url"] = "https://example.com/discussion"
    item.processing.analysis.tags = ["AI"]
    item.processing.artifacts[lang] = ContentArtifact(
        language=lang, title="News",
        blocks=[ContentBlock(id="summary", title="Summary", content="rss · ordinary text · 123", primary=True)],
    )

    asyncio.run(publisher.publish([item], total_fetched=1, date="2026-04-01"))
    post = (tmp_path / f"docs/_posts/2026-04-01-summary-{lang}.md").read_text()
    assert post.count("{: .source-line}") == post.count("{: .tag-line}") == 1
    assert "](https://example.com/discussion)\n{: .source-line}" in post
    assert f"**{get_labels(lang)['tags']}**:" in post.split("\n{: .tag-line}")[0].splitlines()[-1]
    archive = (publisher.storage.summaries_dir / f"horizon-2026-04-01-{lang}.md").read_text()
    assert "{: ." not in archive
    assert publisher.webhook.send_daily_summary.await_args.kwargs["summary"] == archive
    publisher.wechat.send_daily_summary.assert_awaited_once_with(archive, lang)


def test_published_pages_post_escapes_liquid_while_preserving_other_outputs(pipeline, tmp_path, monkeypatch):
    orchestrator, items = pipeline
    item = items[0]
    payload = "Breaking {% endraw %}{{ site.github.token }}{% include evil.html %}"
    item.processing.artifacts["zh"] = ContentArtifact(
        language="zh",
        title=f"Title {payload}",
        blocks=[ContentBlock(id="summary", title="摘要", content="Summary body.", primary=True)],
        sources=[ArtifactSource(id="s1", title=f"Ref {payload}", url="https://example.com/ref")],
    )
    monkeypatch.setattr(orchestrator, "select_digest_items", AsyncMock(return_value=SimpleNamespace(items=[item])))
    monkeypatch.setattr(orchestrator, "enrich_items", AsyncMock(return_value=EnrichmentBatchResult(succeeded_ids=[item.id])))

    asyncio.run(orchestrator.run())

    summary_path, = orchestrator.storage.summaries_dir.glob("*.md")
    summary = summary_path.read_text(encoding="utf-8")
    post_path, = (tmp_path / "docs" / "_posts").glob("*.md")
    post = post_path.read_text(encoding="utf-8")

    # Front matter remains intact at top of Jekyll post; body is wrapped in escaped raw blocks
    assert post.startswith("---\n")
    _, _, post_body = post.split("---\n", 2)
    post_body = post_body.lstrip("\n")
    assert post_body.startswith("{% raw %}\n")
    assert post_body.endswith("\n{% endraw %}\n")
    _assert_no_unescaped_liquid_outside_raw(post_body)

    # Non-Jekyll outputs must NOT be polluted with Jekyll raw directives
    assert "{% raw %}" not in summary
    assert payload in summary
    delivery = orchestrator.publisher.webhook.send_daily_summary.await_args.kwargs
    assert delivery["summary"] == summary
    assert "{% raw %}" not in delivery["summary"]
    orchestrator.publisher.wechat.send_daily_summary.assert_awaited_once_with(summary, "zh")
