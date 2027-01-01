"""Email service for handling subscriptions and sending summaries."""

import email
import html
import imaplib
import logging
import re
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.policy import default
from email.utils import formataddr, parseaddr
from typing import List

try:
    import markdown
except ImportError:
    markdown = None

from rich.console import Console

from ..common.environment import getenv
from ..ai.localization import is_rtl
from ..ai.markdown_utils import MARKDOWN_BACKSLASH_RE, clean_app_summary_markdown
from ..models import EmailConfig

logger = logging.getLogger(__name__)

# smtplib and imaplib wait forever by default. Applies to connecting and to each reply.
MAIL_TIMEOUT_SEC = 60.0

_LIST_ITEM = r"[ \t]*(?:\d+[.)]|[-*+])[ \t]"
_LIST_AFTER_TEXT_RE = re.compile(rf"(?m)^((?!{_LIST_ITEM}).*\S.*)\n(?={_LIST_ITEM})")

_LINK_URL_RE = re.compile(r"(?<=\]\()https?://[^\s)]+")


def _escape_email_text(value: str) -> str:
    """Block raw HTML without escaping the summarizer's entities a second time.

    Escaping < is enough to stop raw HTML. Existing entities such as &lt;
    are left for Markdown to pass through, and bare & is escaped by Markdown.
    > is left alone so the app's own blockquotes still work; untrusted text
    reaches here as &gt;, so it can't start one. Python-Markdown doesn't treat
    \\| as an escape, so it is unescaped to avoid a stray backslash.
    """
    return value.replace("<", "&lt;").replace("\\|", "|")


def _prepare_email_markdown(value: str) -> str:
    """Make summary Markdown render cleanly, and safely, as email HTML.

    Summary text is already HTML-escaped by the summarizer, so escaping it
    again here would show entities such as &lt; and &amp; in the email.
    """
    # Python-Markdown needs a blank line before a list that follows text.
    return _LIST_AFTER_TEXT_RE.sub(r"\1\n\n", _escape_email_text(value))


if markdown is not None:
    class _EmailCodeInlineProcessor(markdown.inlinepatterns.BacktickInlineProcessor):
        """Decode summary text only after Markdown identifies a real code span."""

        def handleMatch(self, match, data):
            element, start, end = super().handleMatch(match, data)
            # Read the code text from the element, not match.group(3):
            # Python-Markdown 3.11 changed BACKTICK_RE and dropped that group.
            if getattr(element, "tag", None) == "code" and element.text:
                raw = (
                    element.text.replace("&lt;", "<")
                    .replace("&gt;", ">")
                    .replace("&amp;", "&")
                )
                code = html.unescape(MARKDOWN_BACKSLASH_RE.sub(r"\1", raw))
                element.text = markdown.util.AtomicString(markdown.util.code_escape(code))
            return element, start, end


def _find_subscriber(subscribers: List[str], address: str) -> str | None:
    """Return the stored subscriber matching address, ignoring letter case.

    Mail clients differ in how they case the From address, so "Reader@Example.com"
    and "reader@example.com" must be treated as the same subscriber.
    """
    wanted = address.casefold()
    return next((s for s in subscribers if s.casefold() == wanted), None)


def _search_unseen_subject(mail: imaplib.IMAP4, keyword: str):
    """Search unread messages by subject, sending non-ASCII keywords as UTF-8."""
    if keyword.isascii():
        return mail.search(None, f'(UNSEEN SUBJECT "{keyword}")')
    # imaplib encodes arguments as ASCII; other text has to go as a literal.
    mail.literal = keyword.encode("utf-8")
    return mail.search("UTF-8", "UNSEEN", "SUBJECT")


def _fetch_messages(mail: imaplib.IMAP4, message_ids: set[bytes]):
    """Yield one decoded message per IMAP sequence number, oldest first."""
    for message_id in sorted(message_ids, key=int):
        # Leave the request unread until its subscriber change is durable.
        _, data = mail.fetch(message_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
        for part in data:
            if isinstance(part, tuple):
                yield message_id, email.message_from_bytes(part[1], policy=default)
                break


def _render_email_markdown(value: str) -> str:
    parser = markdown.Markdown()
    parser.inlinePatterns.register(
        _EmailCodeInlineProcessor(markdown.inlinepatterns.BACKTICK_RE), "backtick", 190
    )
    return parser.convert(value)


class EmailManager:
    """Manages email subscriptions and sending summaries."""

    def __init__(self, config: EmailConfig, console=None):
        self.config = config
        self.pwd = getenv(self.config.password_env)
        self.console = console if console is not None else Console(stderr=True)

        if not self.pwd and self.config.enabled:
            logger.warning(
                f"Environment variable {self.config.password_env} not set. Email features may fail."
            )
            self.console.print(
                f"Warning: Environment variable {self.config.password_env} not set. Email features may fail.",
                style="yellow", markup=False,
            )

    def check_subscriptions(self, storage_manager):
        """Checks inbox for subscription requests and updates subscriber list."""
        if not self.config.enabled or not self.config.imap_enabled:
            return

        mail = None
        try:
            mail = imaplib.IMAP4_SSL(
                self.config.imap_server, self.config.imap_port, timeout=MAIL_TIMEOUT_SEC
            )
            mail.login(self.config.email_address, self.pwd)
            mail.select("INBOX")

            # SUBJECT matches substrings, so deduplicate before applying requests in order.
            message_ids: set[bytes] = set()
            for keyword in (self.config.subscribe_keyword, self.config.unsubscribe_keyword):
                status, messages = _search_unseen_subject(mail, keyword)
                if status == "OK" and messages and messages[0]:
                    message_ids.update(messages[0].split())
            if not message_ids:
                return

            subscribe = self.config.subscribe_keyword.upper()
            unsubscribe = self.config.unsubscribe_keyword.upper()
            subscribers = storage_manager.load_subscribers()
            for message_id, msg in _fetch_messages(mail, message_ids):
                subject = str(msg.get("Subject") or "").strip().upper()
                if subject not in (subscribe, unsubscribe):
                    continue

                _, email_addr = parseaddr(msg.get("From") or "")
                address = email_addr.lower()
                if "@" not in address or "noreply" in address or "no-reply" in address:
                    continue

                stored_addr = _find_subscriber(subscribers, email_addr)
                if subject == subscribe and stored_addr is None:
                    storage_manager.add_subscriber(email_addr)
                    subscribers = storage_manager.load_subscribers()
                    self._send_reply(
                        email_addr,
                        "Subscribed to Horizon",
                        "You have been successfully subscribed to Horizon daily summaries.",
                    )
                    logger.info(f"Added subscriber: {email_addr}")
                elif subject == unsubscribe and stored_addr is not None:
                    storage_manager.remove_subscriber(stored_addr)
                    subscribers = storage_manager.load_subscribers()
                    self._send_reply(
                        email_addr,
                        "Unsubscribed from Horizon",
                        "You have been successfully unsubscribed from Horizon daily summaries.",
                    )
                    logger.info(f"Removed subscriber: {email_addr}")

                # Already in the requested state is also a successful retry.
                status, _ = mail.store(message_id, "+FLAGS.SILENT", r"(\Seen)")
                if status != "OK":
                    # Don't apply newer requests while an older one could replay.
                    raise imaplib.IMAP4.error("Could not mark subscription request as seen")

        except Exception as e:
            logger.error(f"Error checking subscriptions: {e}")
        finally:
            if mail is not None:
                # Log out directly. IMAP CLOSE expunges mail marked \Deleted by other clients.
                try:
                    mail.logout()
                except Exception as e:
                    logger.debug(
                        "Could not log out of IMAP connection (%s)", type(e).__name__
                    )

    def _open_smtp(self) -> smtplib.SMTP:
        """Open an implicit TLS or STARTTLS SMTP connection."""
        context = ssl.create_default_context()
        if self.config.smtp_port == 465:
            return smtplib.SMTP_SSL(
                self.config.smtp_server, self.config.smtp_port, context=context, timeout=MAIL_TIMEOUT_SEC
            )

        server = smtplib.SMTP(self.config.smtp_server, self.config.smtp_port, timeout=MAIL_TIMEOUT_SEC)
        try:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
        except Exception:
            server.close()
            raise
        return server

    def send_daily_summary(
        self, summary_md: str, subject: str, subscribers: List[str], language: str = "en"
    ) -> int:
        """Return the number of recipients whose messages SMTP accepted."""
        if not self.config.enabled or not subscribers:
            return 0

        # The digest writes & in links as &amp;, which plain text would show as is.
        plain_summary = clean_app_summary_markdown(
            _LINK_URL_RE.sub(lambda match: html.unescape(match[0]), summary_md)
        )
        safe_summary = _prepare_email_markdown(
            clean_app_summary_markdown(summary_md, html_entities=True)
        )
        html_content = (
            _render_email_markdown(safe_summary)
            if markdown
            else f"<pre>{safe_summary}</pre>"
        )
        # The footer below is English, so only the summary is laid out right to left.
        if is_rtl(language):
            html_content = (
                f'<div class="rtl" dir="rtl" lang="{html.escape(language)}">{html_content}</div>'
            )

        # Horizon matches the whole subject and skips "Re:", so a reply would not work.
        unsubscribe = (
            f'<p>To unsubscribe, send a new email to {self.config.email_address} '
            f'with the subject "{self.config.unsubscribe_keyword}"</p>'
            if self.config.imap_enabled
            else ""
        )
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ font-family: sans-serif; line-height: 1.6; color: #333; max-width: 800px; margin: 0 auto; padding: 20px; }}
                h1, h2, h3 {{ color: #2c3e50; }}
                code {{ background-color: #f4f4f4; padding: 2px 5px; border-radius: 3px; font-family: monospace; }}
                pre {{ background-color: #f4f4f4; padding: 15px; border-radius: 5px; overflow-x: auto; }}
                blockquote {{ border-left: 4px solid #ddd; padding-left: 15px; color: #777; }}
                .rtl blockquote {{ border-left: 0; border-right: 4px solid #ddd; padding-left: 0; padding-right: 15px; }}
                .footer {{ margin-top: 40px; font-size: 12px; color: #888; text-align: center; border-top: 1px solid #eee; padding-top: 20px; }}
            </style>
        </head>
        <body>
            {html_content}
            <div class="footer">
                <p>Sent by {self.config.sender_name}</p>
                {unsubscribe}
            </div>
        </body>
        </html>
        """

        sent = 0
        try:
            with self._open_smtp() as server:
                server.login(
                    self.config.smtp_username or self.config.email_address, self.pwd
                )

                for subscriber in subscribers:
                    msg = MIMEMultipart("alternative")
                    msg["Subject"] = subject
                    msg["From"] = formataddr(
                        (self.config.sender_name, self.config.email_address)
                    )
                    msg["To"] = subscriber

                    text_part = MIMEText(plain_summary, "plain")
                    html_part = MIMEText(html_body, "html")

                    msg.attach(text_part)
                    msg.attach(html_part)

                    try:
                        server.send_message(msg)
                        sent += 1
                        logger.info(f"Sent summary to {subscriber}")
                    except Exception as e:
                        logger.error(f"Failed to send to {subscriber}: {e}")

        except Exception as e:
            logger.error(f"SMTP Error: {e}")
        return sent

    def _send_reply(self, to_email: str, subject: str, body: str):
        """Helper to send a simple reply."""
        try:
            with self._open_smtp() as server:
                server.login(
                    self.config.smtp_username or self.config.email_address, self.pwd
                )

                msg = MIMEText(body)
                msg["Subject"] = subject
                msg["From"] = formataddr(
                    (self.config.sender_name, self.config.email_address)
                )
                msg["To"] = to_email

                server.send_message(msg)
        except Exception as e:
            logger.error(f"Failed to send reply to {to_email}: {e}")
