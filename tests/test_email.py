import base64
import imaplib
from email import message_from_bytes
from email.mime.multipart import MIMEMultipart
from email.policy import default
from unittest.mock import Mock, call

import pytest
from bs4 import BeautifulSoup
from pydantic import ValidationError

from src.models import EmailConfig
from src.services.email import EmailManager
from src.storage.manager import StorageManager


class FakeSMTP:
    instances = []

    def __init__(self, server, port, **kwargs):
        self.server = server
        self.port = port
        self.kwargs = kwargs
        self.login_calls = []
        self.messages = []
        self.ehlo_calls = 0
        self.starttls_calls = []
        self.closed = False
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def login(self, username, password):
        self.login_calls.append((username, password))

    def send_message(self, message):
        self.messages.append(message)

    def ehlo(self):
        self.ehlo_calls += 1

    def starttls(self, **kwargs):
        self.starttls_calls.append(kwargs)

    def close(self):
        self.closed = True


class FakeIMAP:
    instances = []

    def __init__(self, server, port):
        FakeIMAP.instances.append((server, port))


def _email_config(**overrides):
    data = {
        "enabled": True,
        "smtp_server": "smtp.example.com",
        "smtp_port": 465,
        "imap_server": "imap.example.com",
        "imap_port": 993,
        "email_address": "noreply@example.com",
        "password_env": "EMAIL_PASSWORD",
    }
    data.update(overrides)
    return EmailConfig(**data)


def test_email_config_allows_disabled_email_without_server_settings():
    assert EmailConfig(enabled=False).enabled is False
    assert EmailConfig().enabled is False


def test_email_config_requires_server_settings_when_enabled():
    with pytest.raises(ValidationError, match="imap_server, smtp_server, email_address"):
        EmailConfig(enabled=True)


def test_email_config_accepts_complete_enabled_settings():
    config = EmailConfig(
        enabled=True,
        imap_server="imap.example.com",
        smtp_server="smtp.example.com",
        email_address="noreply@example.com",
    )

    assert config.enabled is True


@pytest.mark.parametrize("field", ["imap_server", "smtp_server", "email_address"])
def test_email_config_rejects_blank_enabled_settings(field):
    values = {
        "imap_server": "imap.example.com",
        "smtp_server": "smtp.example.com",
        "email_address": "noreply@example.com",
        "enabled": True,
    }
    values[field] = "  "

    with pytest.raises(ValidationError, match=field):
        EmailConfig(**values)


def test_send_daily_summary_uses_smtp_username_when_configured(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    config = _email_config(smtp_username="resend")
    manager = EmailManager(config)

    sent = manager.send_daily_summary("# Hello", "Daily", ["user@example.com"])

    smtp = FakeSMTP.instances[0]
    assert sent == 1
    assert smtp.login_calls == [("resend", "secret")]
    assert len(smtp.messages) == 1
    assert isinstance(smtp.messages[0], MIMEMultipart)
    assert smtp.messages[0]["From"] == "Horizon Daily <noreply@example.com>"
    assert smtp.messages[0]["To"] == "user@example.com"


def test_daily_summary_counts_only_accepted_recipients(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    manager = EmailManager(_email_config())
    smtp = FakeSMTP("smtp.example.com", 465)
    smtp.send_message = Mock(side_effect=[None, OSError("rejected"), None])
    monkeypatch.setattr(manager, "_open_smtp", lambda: smtp)

    recipients = ["a@example.com", "b@example.com", "c@example.com"]
    assert manager.send_daily_summary("# Hello", "Daily", recipients) == 2
    assert smtp.send_message.call_count == 3


def test_daily_summary_reports_zero_on_connection_failure_or_no_subscribers(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    manager = EmailManager(_email_config())
    connect = Mock(side_effect=OSError("offline"))
    monkeypatch.setattr(manager, "_open_smtp", connect)

    assert manager.send_daily_summary("# Hello", "Daily", []) == 0
    connect.assert_not_called()
    assert manager.send_daily_summary("# Hello", "Daily", ["user@example.com"]) == 0
    connect.assert_called_once()


def test_send_daily_summary_falls_back_to_email_address_for_smtp_login(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    config = _email_config()
    manager = EmailManager(config)

    manager.send_daily_summary("# Hello", "Daily", ["user@example.com"])

    assert FakeSMTP.instances[0].login_calls == [("noreply@example.com", "secret")]


def test_open_smtp_uses_starttls_outside_implicit_tls_port(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP", FakeSMTP)
    FakeSMTP.instances = []

    server = EmailManager(_email_config(smtp_port=587))._open_smtp()

    assert server is FakeSMTP.instances[0]
    assert server.ehlo_calls == 2
    assert len(server.starttls_calls) == 1
    assert "context" in server.starttls_calls[0]


def test_open_smtp_closes_connection_when_starttls_fails(monkeypatch):
    class FailingStartTLS(FakeSMTP):
        def starttls(self, **kwargs):
            raise RuntimeError("TLS unavailable")

    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP", FailingStartTLS)
    FakeSMTP.instances = []

    with pytest.raises(RuntimeError, match="TLS unavailable"):
        EmailManager(_email_config(smtp_port=587))._open_smtp()

    assert FakeSMTP.instances[0].closed is True


@pytest.mark.parametrize("language,rtl", [
    ("ar", True), ("ar-SA", True), ("fa", True), ("he", True), ("ur", True), ("en", False), ("zh", False),
])
def test_send_daily_summary_lays_out_right_to_left_languages(monkeypatch, language, rtl):
    from bs4 import BeautifulSoup

    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    EmailManager(_email_config()).send_daily_summary(
        "# عنوان\n\nنص", "Daily", ["user@example.com"], language=language
    )

    part = FakeSMTP.instances[0].messages[0].get_payload()[1]
    soup = BeautifulSoup(part.get_payload(decode=True).decode(), "html.parser")
    wrapper = soup.select_one('div[dir="rtl"]')
    assert (wrapper is not None) is rtl
    if rtl:
        assert wrapper["class"] == ["rtl"] and wrapper["lang"] == language
        assert wrapper.h1.get_text() == "عنوان"
        assert wrapper.select_one(".footer") is None
    assert soup.select_one(".footer") is not None


@pytest.mark.parametrize("imap_enabled", [True, False])
def test_footer_explains_unsubscribing_only_when_horizon_reads_mail(monkeypatch, imap_enabled):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    config = _email_config(imap_enabled=imap_enabled, unsubscribe_keyword="LEAVE")
    EmailManager(config).send_daily_summary("# Daily", "Digest", ["reader@example.com"])

    body = FakeSMTP.instances[0].messages[0].get_payload()[1].get_payload(decode=True).decode()
    # A reply has the subject "Re: ...", which Horizon does not treat as a request.
    instruction = 'send a new email to noreply@example.com with the subject "LEAVE"'
    assert (instruction in body) is imap_enabled
    assert ("unsubscribe" in body) is imap_enabled


def test_send_daily_summary_escapes_raw_html(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    manager = EmailManager(_email_config())

    manager.send_daily_summary(
        "# Hello\n\n<img src=x onerror=alert(1)>", "Daily", ["user@example.com"]
    )

    html_part = FakeSMTP.instances[0].messages[0].get_payload()[1]
    html_body = html_part.get_payload(decode=True).decode()
    assert "<h1>Hello</h1>" in html_body
    assert "<img src=x" not in html_body
    assert "&lt;img src=x" in html_body


@pytest.mark.parametrize("payload", [
    "Literal `x <img src=x onerror=alert(1)>` text",
    "Literal ``x <script>alert(1)</script>`` text",
    "`unmatched <img src=x onerror=alert(1)>",
])
@pytest.mark.parametrize("as_code", [False, True])
def test_send_daily_summary_keeps_backticks_and_html_literal(monkeypatch, payload, as_code):
    from bs4 import BeautifulSoup
    from src.ai.summarizer import _escape_markdown

    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []
    summary = _escape_markdown(payload)
    if as_code:
        summary = f"``` {summary} ```"

    EmailManager(_email_config()).send_daily_summary(summary, "Daily", ["user@example.com"])

    message = FakeSMTP.instances[0].messages[0]
    html_body = message.get_payload()[1].get_payload(decode=True).decode()
    soup = BeautifulSoup(html_body, "html.parser")
    assert soup.find(["img", "script"]) is None
    assert payload in soup.get_text()
    if as_code:
        assert soup.code.get_text() == payload
    else:
        assert soup.code is None


def test_send_daily_summary_does_not_double_escape_summary_text(monkeypatch):
    from src.ai.summarizer import _escape_markdown

    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    title = _escape_markdown("Anthropic's \"memory\" post: R&D <script>x</script>")
    tag = _escape_markdown("AI R&D")
    summary = (
        f"> From 9 items\n\n**AI News**\n1. [{title}](#item-1)\n\n"
        f"{_escape_markdown('> not a quote')}\n\n**Tags**: `#{tag}`"
    )

    manager = EmailManager(_email_config())
    manager.send_daily_summary(summary, "Daily", ["user@example.com"])

    text_part, html_part = FakeSMTP.instances[0].messages[0].get_payload()
    text_body = text_part.get_payload(decode=True).decode()
    assert "Anthropic's \"memory\" post: R&amp;D" in text_body
    html_body = html_part.get_payload(decode=True).decode()
    assert "&amp;#x27;" not in html_body
    assert "&amp;quot;" not in html_body
    assert "&amp;amp;" not in html_body
    assert "Anthropic's \"memory\" post: R&amp;D" in html_body
    assert "<script>" not in html_body
    assert "<blockquote>\n<p>From 9 items</p>\n</blockquote>" in html_body
    assert "&gt; not a quote" in html_body
    assert "<ol>" in html_body
    assert "<code>#AI R&amp;D</code>" in html_body


def test_send_daily_summary_cleans_app_generated_markdown_html(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    manager = EmailManager(_email_config())
    summary = """# Daily

<a id="item-1"></a>
## Item

<details><summary>参考链接</summary>
<ul>
<li><a href="https://example.com/a">Example A</a></li>
<li><a href="https://example.com/b">Example B</a></li>
</ul>
</details>
"""

    manager.send_daily_summary(summary, "Daily", ["user@example.com"])

    message = FakeSMTP.instances[0].messages[0]
    text_body = message.get_payload()[0].get_payload(decode=True).decode()
    html_body = message.get_payload()[1].get_payload(decode=True).decode()

    assert '<a id="item-1"></a>' not in text_body
    assert "<details>" not in text_body
    assert "<summary>" not in text_body
    assert "**参考链接**" in text_body
    assert "- [Example A](https://example.com/a)" in text_body

    assert '&lt;a id="item-1"&gt;&lt;/a&gt;' not in html_body
    assert "&lt;details&gt;" not in html_body
    assert "&lt;summary&gt;" not in html_body
    assert "<strong>参考链接</strong>" in html_body
    assert '<a href="https://example.com/a">Example A</a>' in html_body
    assert '<a href="https://example.com/b">Example B</a>' in html_body


def test_send_daily_summary_does_not_link_unsafe_details_href(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []

    manager = EmailManager(_email_config())
    summary = """# Daily

<details><summary>References</summary>
<ul>
<li><a href="javascript:alert(1)">click [me](https://evil.example)</a></li>
</ul>
</details>
"""

    manager.send_daily_summary(summary, "Daily", ["user@example.com"])

    message = FakeSMTP.instances[0].messages[0]
    text_body = message.get_payload()[0].get_payload(decode=True).decode()
    html_body = message.get_payload()[1].get_payload(decode=True).decode()

    assert 'href="javascript:alert(1)"' not in html_body
    assert "[click](javascript:alert(1))" not in text_body
    assert "- click \\[me\\]\\(https://evil.example\\)" in text_body
    assert "click [me](https://evil.example)" in html_body


def test_send_daily_summary_shows_angle_brackets_in_reference_titles(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []
    summary = """# Daily

<details><summary>References</summary>
<ul>
<li><a href="https://example.com/a">Using Vec&lt;T&gt; and &lt;script&gt;</a></li>
<li>Path C:\\&lt;dir&gt; &amp; the &amp;lt; entity</li>
</ul>
</details>

`a\\<b`
"""

    EmailManager(_email_config()).send_daily_summary(summary, "Daily", ["user@example.com"])

    plain, html_part = FakeSMTP.instances[0].messages[0].get_payload()
    assert "&amp;" not in plain.get_payload(decode=True).decode()
    html_body = html_part.get_payload(decode=True).decode()
    link = BeautifulSoup(html_body, "html.parser").find("a", href="https://example.com/a")
    assert link.get_text() == "Using Vec<T> and <script>"
    assert "Path C:\\<dir> & the &lt; entity" in BeautifulSoup(html_body, "html.parser").get_text()
    assert "<script" not in html_body
    assert r"<code>a\&lt;b</code>" in html_body


def test_check_subscriptions_skips_imap_when_disabled(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", FakeIMAP)
    FakeIMAP.instances = []

    config = _email_config(imap_enabled=False)
    manager = EmailManager(config)

    manager.check_subscriptions(storage_manager=object())

    assert FakeIMAP.instances == []


@pytest.mark.parametrize("include_subscription", [False, True])
def test_check_subscriptions_handles_unsubscribe_before_fetch_marks_seen(
    monkeypatch: pytest.MonkeyPatch, include_subscription: bool
) -> None:
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    subjects = {b"1": ("UNSUBSCRIBE", "leaving@example.com")}
    if include_subscription:
        subjects[b"2"] = ("SUBSCRIBE", "joining@example.com")
    seen: set[bytes] = set()

    def search(charset: None, criteria: str) -> tuple[str, list[bytes]]:
        keyword = criteria.split('"')[1]
        ids = [
            message_id
            for message_id, (subject, _) in subjects.items()
            if message_id not in seen and keyword in subject
        ]
        return "OK", [b" ".join(ids)]

    def fetch(message_id: bytes, query: str) -> tuple[str, list[tuple[bytes, bytes]]]:
        if query == "(RFC822)":
            seen.add(message_id)
        subject, sender = subjects[message_id]
        message = f"From: {sender}\r\nSubject: {subject}\r\n\r\n".encode()
        return "OK", [(message_id, message)]

    mail = Mock(spec=imaplib.IMAP4_SSL)
    mail.select.return_value = ("OK", [b"1"])
    mail.search.side_effect = search
    mail.fetch.side_effect = fetch
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))
    storage = Mock(spec=StorageManager)
    storage.load_subscribers.return_value = ["leaving@example.com"]
    manager = EmailManager(_email_config())
    reply = Mock()
    monkeypatch.setattr(manager, "_send_reply", reply)

    manager.check_subscriptions(storage)
    manager.check_subscriptions(storage)

    assert mail.fetch.call_count == len(subjects)
    mail.close.assert_not_called()
    storage.remove_subscriber.assert_called_once_with("leaving@example.com")
    if include_subscription:
        storage.add_subscriber.assert_called_once_with("joining@example.com")
    else:
        storage.add_subscriber.assert_not_called()
    assert reply.call_count == 1 + int(include_subscription)


@pytest.mark.parametrize(
    ("first", "second", "expected_replies"),
    [
        ("UNSUBSCRIBE", "SUBSCRIBE", ["Unsubscribed from Horizon", "Subscribed to Horizon"]),
        ("SUBSCRIBE", "UNSUBSCRIBE", ["Subscribed to Horizon", "Unsubscribed from Horizon"]),
    ],
)
def test_check_subscriptions_applies_requests_in_numeric_order(
    monkeypatch, tmp_path, first, second, expected_replies
):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    storage = StorageManager(str(tmp_path))
    address = "reader@example.com"
    if first == "UNSUBSCRIBE":
        storage.add_subscriber(address)

    subjects = {b"9": first, b"10": second}
    mail = Mock(spec=imaplib.IMAP4_SSL)
    mail.select.return_value = ("OK", [b"10"])
    # SUBSCRIBE is also a substring of UNSUBSCRIBE.
    mail.search.side_effect = [
        ("OK", [b"10 9"]),
        ("OK", [b"9" if first == "UNSUBSCRIBE" else b"10"]),
    ]

    def fetch(message_id, query):
        subject = subjects[message_id]
        message = f"From: {address}\r\nSubject: {subject}\r\n\r\n".encode()
        return "OK", [(message_id, message), b")"]

    mail.fetch.side_effect = fetch
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))
    manager = EmailManager(_email_config())
    reply = Mock()
    monkeypatch.setattr(manager, "_send_reply", reply)

    manager.check_subscriptions(storage)

    assert storage.load_subscribers() == ([address] if second == "SUBSCRIBE" else [])
    assert [c.args[1] for c in reply.call_args_list] == expected_replies
    mail.assert_has_calls([
        call.search(None, '(UNSEEN SUBJECT "SUBSCRIBE")'),
        call.search(None, '(UNSEEN SUBJECT "UNSUBSCRIBE")'),
        call.fetch(b"9", "(RFC822)"),
        call.fetch(b"10", "(RFC822)"),
    ])


@pytest.mark.parametrize("keyword", ["SUBSCRIBE", "UNSUBSCRIBE"])
@pytest.mark.parametrize(
    ("subject", "matches"),
    [
        ("{keyword}", True),
        ("=?utf-8?q?{keyword}?=", True),
        ("=?utf-8?b?{encoded_keyword}?=", True),
        ("=?utf-8?q?{first_half}?=\r\n =?utf-8?q?{second_half}?=", True),
        ("Re: {keyword}", False),
        ("=?utf-8?q?Re=3A_{keyword}?=", False),
    ],
)
def test_check_subscriptions_matches_decoded_subject(
    monkeypatch: pytest.MonkeyPatch, keyword: str, subject: str, matches: bool
) -> None:
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    encoded_keyword = base64.b64encode(keyword.encode()).decode()
    midpoint = len(keyword) // 2
    subject = subject.format(
        keyword=keyword,
        encoded_keyword=encoded_keyword,
        first_half=keyword[:midpoint],
        second_half=keyword[midpoint:],
    )
    raw_message = f"From: user@example.com\r\nSubject: {subject}\r\n\r\n".encode()
    mail = Mock(spec=imaplib.IMAP4_SSL)
    mail.select.return_value = ("OK", [b"1"])
    mail.search.side_effect = [
        ("OK", [b"1" if keyword == "SUBSCRIBE" else b""]),
        ("OK", [b"1" if keyword == "UNSUBSCRIBE" else b""]),
    ]
    mail.fetch.return_value = ("OK", [(b"1 (RFC822)", raw_message)])
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))
    storage = Mock(spec=StorageManager)
    storage.load_subscribers.return_value = (
        [] if keyword == "SUBSCRIBE" else ["user@example.com"]
    )
    manager = EmailManager(_email_config())
    monkeypatch.setattr(manager, "_send_reply", Mock())

    manager.check_subscriptions(storage)

    operation = (
        storage.add_subscriber if keyword == "SUBSCRIBE" else storage.remove_subscriber
    )
    if matches:
        operation.assert_called_once_with("user@example.com")
    else:
        operation.assert_not_called()


@pytest.mark.parametrize(
    ("subscribe_keyword", "unsubscribe_keyword"),
    [("订阅", "退订"), ("订阅", "UNSUBSCRIBE"), ("SUBSCRIBE", "ABBESTÄLLEN")],
)
def test_check_subscriptions_searches_non_ascii_keywords_as_utf8(
    monkeypatch: pytest.MonkeyPatch, subscribe_keyword: str, unsubscribe_keyword: str
) -> None:
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    mail = Mock(spec=imaplib.IMAP4_SSL)
    mail.literal = None
    searched: list[str] = []

    def search(charset: str | None, *criteria: str) -> tuple[str, list[bytes]]:
        # Like imaplib: arguments are ASCII-encoded, a pending literal is consumed.
        " ".join(criteria).encode("ascii")
        literal, mail.literal = mail.literal, None
        if literal is None:
            assert charset is None
            searched.append(criteria[0].split('"')[1])
        else:
            assert charset == "UTF-8"
            assert criteria == ("UNSEEN", "SUBJECT")
            searched.append(literal.decode("utf-8"))
        return "OK", [b""]

    mail.select.return_value = ("OK", [b"1"])
    mail.search.side_effect = search
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))
    config = _email_config()
    config.subscribe_keyword = subscribe_keyword
    config.unsubscribe_keyword = unsubscribe_keyword

    EmailManager(config).check_subscriptions(Mock(spec=StorageManager))

    assert searched == [subscribe_keyword, unsubscribe_keyword]


@pytest.mark.parametrize("search_fails", [False, True], ids=["no-matches", "search-error"])
def test_check_subscriptions_logs_out_without_expunging(
    monkeypatch: pytest.MonkeyPatch, search_fails: bool
) -> None:
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    mail = Mock(spec=imaplib.IMAP4_SSL)
    mail.select.return_value = ("OK", [b"1"])
    if search_fails:
        mail.search.side_effect = imaplib.IMAP4.error("search failed")
    else:
        mail.search.return_value = ("OK", [b""])
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))

    EmailManager(_email_config()).check_subscriptions(Mock(spec=StorageManager))

    mail.search.assert_called()
    mail.close.assert_not_called()
    mail.expunge.assert_not_called()
    mail.logout.assert_called_once_with()


@pytest.mark.parametrize("sender_name", ["Horizon Daily", "地平线日报", "Horizon, Inc."])
def test_from_header_keeps_sender_name_and_address_apart(monkeypatch, sender_name):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []
    manager = EmailManager(_email_config(sender_name=sender_name))

    manager.send_daily_summary("# Hello", "Daily", ["user@example.com"])
    manager._send_reply("user@example.com", "Subscribed", "Done")

    messages = [message for smtp in FakeSMTP.instances for message in smtp.messages]
    assert len(messages) == 2
    for message in messages:
        sent = message_from_bytes(message.as_bytes(), policy=default)
        assert [(a.display_name, a.addr_spec) for a in sent["From"].addresses] == [
            (sender_name, "noreply@example.com")
        ]


@pytest.mark.parametrize("keyword", ["SUBSCRIBE", "UNSUBSCRIBE"])
def test_check_subscriptions_ignores_sender_address_case(
    monkeypatch: pytest.MonkeyPatch, keyword: str
) -> None:
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    raw_message = f"From: Reader@Example.COM\r\nSubject: {keyword}\r\n\r\n".encode()
    mail = Mock(spec=imaplib.IMAP4_SSL)
    mail.select.return_value = ("OK", [b"1"])
    mail.search.side_effect = [
        ("OK", [b"1" if keyword == "SUBSCRIBE" else b""]),
        ("OK", [b"1" if keyword == "UNSUBSCRIBE" else b""]),
    ]
    mail.fetch.return_value = ("OK", [(b"1 (RFC822)", raw_message)])
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))
    storage = Mock(spec=StorageManager)
    storage.load_subscribers.return_value = ["reader@example.com"]
    manager = EmailManager(_email_config())
    reply = Mock()
    monkeypatch.setattr(manager, "_send_reply", reply)

    manager.check_subscriptions(storage)

    if keyword == "SUBSCRIBE":
        # Already subscribed under another casing: no duplicate entry.
        storage.add_subscriber.assert_not_called()
        reply.assert_not_called()
    else:
        # The stored entry is the one removed.
        storage.remove_subscriber.assert_called_once_with("reader@example.com")


@pytest.mark.parametrize("artifact_title", [None, "Localized release\n\tintroduces a new API"])
def test_multiline_rss_title_keeps_article_link_in_email(monkeypatch, artifact_title):
    import asyncio
    from datetime import datetime, timezone

    import httpx
    from bs4 import BeautifulSoup

    from src.ai.summarizer import DailySummarizer
    from src.models import (
        ClassificationResult, ContentAnalysis, ContentArtifact, ContentBlock,
        ProcessingResult, RSSSourceConfig,
    )
    from src.scrapers.rss import RSSScraper

    feed = """<rss version="2.0"><channel><title>Example updates</title>
      <item><guid isPermaLink="false">item-1</guid>
        <title>New framework\nintroduces a new API</title>
        <link>https://example.com/item</link>
        <pubDate>Fri, 24 Apr 2026 12:00:00 GMT</pubDate>
        <description>Release notes</description>
      </item></channel></rss>"""
    since = datetime(2026, 4, 24, tzinfo=timezone.utc)

    async def fetch():
        transport = httpx.MockTransport(lambda _: httpx.Response(200, content=feed))
        async with httpx.AsyncClient(transport=transport) as client:
            return await RSSScraper(
                [RSSSourceConfig(name="Test", url="https://example.com/feed")], client
            ).fetch(since)

    item = asyncio.run(fetch()).items[0]
    assert item.title == "New framework\nintroduces a new API"
    body = "Release notes.\n\nSecond paragraph."
    item.processing = ProcessingResult(
        classification=ClassificationResult(profile="tech-news", method="source_override"),
        analysis=ContentAnalysis(score=9, reason="Release", summary=body),
    )
    if artifact_title is not None:
        item.processing.artifacts["en"] = ContentArtifact(
            language="en", title=artifact_title,
            blocks=[ContentBlock(id="summary", title="Summary", content=body, primary=True)],
        )
    expected_title = " ".join((artifact_title or item.title).split())
    summarizer = DailySummarizer()
    digest = asyncio.run(summarizer.generate_summary([item], "2026-04-24", 1, language="en"))
    monkeypatch.setenv("EMAIL_PASSWORD", "fake")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    FakeSMTP.instances = []
    assert EmailManager(_email_config()).send_daily_summary(
        digest, "Daily", ["user@example.com"], language="en"
    ) == 1
    message = FakeSMTP.instances[0].messages[0]
    html_body = message.get_payload()[1].get_payload(decode=True).decode("utf-8")
    html = BeautifulSoup(html_body, "html.parser")
    link = html.select_one("h3 a")
    assert link is not None
    assert link.get_text() == expected_title
    assert link["href"] == "https://example.com/item"
    assert f"[{expected_title}](#item-tech-news-1)" in digest
    assert body in digest
    overview = summarizer.generate_webhook_overview([item], "2026-04-24", 1, language="en")
    detail = summarizer.generate_webhook_item(item, language="en", index=1, total=1)
    assert f"[{expected_title}](https://example.com/item)" in overview
    assert f"## [{expected_title}](https://example.com/item)" in detail
    assert item.title == "New framework\nintroduces a new API"
    if artifact_title is not None:
        assert item.processing.artifacts["en"].title == artifact_title
