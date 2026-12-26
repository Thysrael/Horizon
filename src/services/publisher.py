"""Publish localized digests and notify subscribers about failed runs."""

from dataclasses import dataclass, field
from datetime import datetime, timezone

from rich.console import Console

from ..ai.summarizer import DailySummarizer
from ..models import Config, ContentItem
from ..processing import ProfileRegistry
from ..storage.manager import ConfigError, StorageManager
from .email import EmailManager
from .pages import save_pages_post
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
    pages_saved: bool
    deliveries: dict[str, DeliveryCount] = field(default_factory=dict)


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
    ):
        self.storage = storage
        self.console = console
        self.icons = icons
        self.languages = config.ai.languages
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

    def check_subscriptions(self) -> None:
        if self.email and self.email.config.imap_enabled:
            self.console.print(f"{self.icons['email']} Checking for new email subscriptions...")
            self.email.check_subscriptions(self.storage)

    async def publish(self, items: list[ContentItem], *, total_fetched: int, date: str) -> list[PublishedDigest]:
        published = []
        for lang in self.languages:
            localized = localized_items(items, lang)
            summary = await self.summarizer.generate_summary(localized, date, total_fetched, language=lang)
            path = self.storage.save_daily_summary(date, summary, language=lang)
            self.console.print(f"{self.icons['save']} Saved {lang.upper()} summary to: {path}\n", markup=False)
            digest = PublishedDigest(lang, pages_saved=self._publish_pages(summary, date, lang))
            published.append(digest)

            if self.email:
                self.console.print(f"{self.icons['email']} Sending {lang.upper()} email summary...", markup=False)
                subject = f"Horizon Summary ({lang.upper()}) - {date}"
                try:
                    subscribers = self.storage.load_subscribers()
                except (ConfigError, OSError) as exc:
                    self.console.print(
                        f"{self.icons['warning']} Failed to load email subscribers: {exc}\n",
                        style="yellow", markup=False,
                    )
                    digest.deliveries["Email"] = DeliveryCount(0, 1)
                else:
                    sent = self.email.send_daily_summary(summary, subject, subscribers, language=lang)
                    digest.deliveries["Email"] = DeliveryCount(sent, len(subscribers))
            if self.webhook:
                messages = await self.webhook.send_daily_summary(
                    summary=summary,
                    important_items=localized,
                    all_items_count=total_fetched,
                    date=date,
                    lang=lang,
                    summarizer=self.summarizer,
                )
                digest.deliveries["Webhook"] = DeliveryCount(sum(m.sent for m in messages), len(messages))
            if self.wechat:
                result = await self.wechat.send_daily_summary(summary, lang)
                digest.deliveries["WeChat"] = DeliveryCount(int(result.sent), 0 if result.language_filtered else 1)
        return published

    def _publish_pages(self, summary: str, date: str, lang: str) -> bool:
        # The local archive is required, but a failed Pages copy must not block delivery.
        try:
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
        for notifier in (self.webhook, self.wechat):
            if notifier:
                await notifier.send_failure(date=date, error_message=str(error))
