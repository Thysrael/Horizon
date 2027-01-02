"""Publish localized digests and notify subscribers about failed runs."""

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone

from rich.console import Console

from ..ai.summarizer import DailySummarizer, DailySummaryView
from ..models import Config, ContentItem
from ..processing import ProfileRegistry
from ..storage.manager import StorageManager
from .email import EmailManager
from .pages import save_pages_post, style_metadata_line
from .webhook import WebhookNotifier
from .wechat import WeChatNotifier


@dataclass(frozen=True)
class DeliveryCount:
    """Count recipients, webhook messages or complete WeChat digests, not chunks."""

    sent: int
    expected: int


@dataclass
class PublishedDigest:
    """A saved local digest and the outcomes of its optional destinations."""

    language: str
    pages_saved: bool | None  # None when Pages was intentionally skipped.
    # None means delivery raised before reporting counts, not that it was skipped.
    deliveries: dict[str, DeliveryCount | None] = field(default_factory=dict)


def localized_items(items: list[ContentItem], language: str) -> list[ContentItem]:
    """A story can succeed in one profile or language and fail in another."""
    return [item for item in items if item.processing and language in item.processing.artifacts]


class DigestPublisher:
    def __init__(
        self,
        config: Config,
        storage: StorageManager,
        profiles: ProfileRegistry,
        console: Console,
        icons: dict[str, str],
        *,
        local_profile: str | None = None,
    ):
        self.storage = storage
        self.console = console
        self.icons = icons
        self.languages = config.ai.languages
        self.local_profile = local_profile
        if local_profile:
            # Never initialize remote destinations, even for failures or IMAP checks.
            config = config.model_copy(update={"email": None, "webhook": None, "wechat": None})
        self.summarizer = DailySummarizer(
            profile_names=profiles.names, profile_order=profiles.digest_order(config.digest)
        )
        self.email = (
            EmailManager(config.email, console=console)
            if config.email and config.email.enabled else None
        )
        self.webhook = (
            WebhookNotifier(config.webhook, console=console, icons=icons)
            if config.webhook and config.webhook.enabled else None
        )
        self.wechat = (
            WeChatNotifier(config.wechat, storage, console=console, icons=icons)
            if config.wechat and config.wechat.enabled else None
        )

    def _warn(self, action: str, exc: Exception) -> None:
        self.console.print(f"{self.icons['warning']} {action} failed: {exc}", style="yellow", markup=False)

    def check_subscriptions(self) -> None:
        if self.email and self.email.config.imap_enabled:
            self.console.print(f"{self.icons['email']} Checking for new email subscriptions...")
            try:
                self.email.check_subscriptions(self.storage)
            except Exception as exc:
                self._warn("Email subscription check", exc)

    @contextmanager
    def _delivery(self, digest: PublishedDigest, channel: str):
        """Isolate optional deliveries without hiding a local archive failure."""
        try:
            yield
        except Exception as exc:
            digest.deliveries[channel] = None
            self._warn(f"{channel} delivery ({digest.language.upper()})", exc)

    async def publish(
        self, items: list[ContentItem], *, total_fetched: int, date: str, generation_info: str = "",
    ) -> list[PublishedDigest]:
        published = []
        for lang in self.languages:
            localized = localized_items(items, lang)
            if items and not localized:
                # Failed translations must not overwrite a previous digest with "no news".
                self.console.print(f"Skipping {lang.upper()}: no usable translations.", style="yellow", markup=False)
                continue
            view = self.summarizer.build_view(localized, lang, generation_info=generation_info)
            summary = self.summarizer.render_view(view, date, total_fetched)
            path = self.storage.save_daily_summary(date, summary, language=lang, profile=self.local_profile)
            self.console.print(f"{self.icons['save']} Saved {lang.upper()} summary to: {path}\n", markup=False)
            if self.local_profile:
                published.append(PublishedDigest(lang, pages_saved=None))
                continue
            digest = PublishedDigest(lang, pages_saved=self._publish_pages(view, date, total_fetched))
            published.append(digest)

            if self.email:
                self.console.print(f"{self.icons['email']} Sending {lang.upper()} email summary...", markup=False)
                subject = f"Horizon Summary ({lang.upper()}) - {date}"
                with self._delivery(digest, "Email"):
                    subscribers = self.storage.load_subscribers()
                    sent = self.email.send_daily_summary(summary, subject, subscribers, language=lang)
                    digest.deliveries["Email"] = DeliveryCount(sent, len(subscribers))
            if self.webhook:
                with self._delivery(digest, "Webhook"):
                    messages = await self.webhook.send_daily_summary(
                        summary=summary,
                        important_items=view,
                        all_items_count=total_fetched,
                        date=date,
                        lang=lang,
                        summarizer=self.summarizer,
                    )
                    digest.deliveries["Webhook"] = DeliveryCount(sum(m.sent for m in messages), len(messages))
            if self.wechat:
                with self._delivery(digest, "WeChat"):
                    result = await self.wechat.send_daily_summary(summary, lang)
                    digest.deliveries["WeChat"] = DeliveryCount(int(result.sent), 0 if result.language_filtered else 1)
        return published

    def _publish_pages(self, view: DailySummaryView, date: str, total_fetched: int) -> bool:
        # The local archive is required, but a failed Pages copy must not block delivery.
        lang = view.language
        try:
            summary = self.summarizer.render_view(view, date, total_fetched, style_line=style_metadata_line)
            path = save_pages_post(summary, date, lang)
        except (OSError, ValueError) as exc:
            self.console.print(
                f"{self.icons['warning']} Failed to copy {lang.upper()} summary to docs/: {exc}\n",
                style="yellow", markup=False,
            )
            return False
        self.console.print(f"{self.icons['document']} Copied {lang.upper()} summary to GitHub Pages: {path}\n", markup=False)
        return True

    async def notify_failure(self, error: Exception) -> None:
        date = datetime.now(timezone.utc).date().isoformat()
        for channel, notifier in (("Webhook", self.webhook), ("WeChat", self.wechat)):
            if notifier:
                try:
                    await notifier.send_failure(date=date, error_message=str(error))
                except Exception as exc:
                    self._warn(f"{channel} failure notification", exc)
