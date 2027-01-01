import base64
import imaplib
import smtplib
import socket
from email import message_from_bytes
from email.mime.multipart import MIMEMultipart
from email.policy import default
from functools import partial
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


def test_send_only_email_does_not_require_imap():
    config = EmailConfig(
        enabled=True,
        imap_enabled=False,
        smtp_server="smtp.example.com",
        email_address="noreply@example.com",
    )
    assert config.imap_server == ""
    with pytest.raises(ValidationError, match="smtp_server, email_address"):
        EmailConfig(enabled=True, imap_enabled=False)


@pytest.mark.parametrize("field", ["imap_server", "smtp_server", "email_address"])
def test_email_config_rejects_blank_enabled_settings(field):
    with pytest.raises(ValidationError, match=field):
        _email_config(**{field: "  "})


@pytest.fixture
def smtp_servers(monkeypatch):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(FakeSMTP, "instances", [])
    return FakeSMTP.instances


@pytest.fixture
def render_email(smtp_servers):
    """Capture both MIME parts after real summary formatting and delivery to fake SMTP."""
    def render(summary, *, language="en", **settings):
        manager = EmailManager(_email_config(**settings))
        assert manager.send_daily_summary(summary, "Daily", ["user@example.com"], language=language) == 1
        message, = smtp_servers[-1].messages
        plain, html = message.get_payload()
        return plain.get_payload(decode=True).decode(), html.get_payload(decode=True).decode()

    return render


@pytest.mark.parametrize("username, expected", [("resend", "resend"), (None, "noreply@example.com")])
def test_daily_summary_smtp_login(smtp_servers, username, expected):
    manager = EmailManager(_email_config(smtp_username=username))
    assert manager.send_daily_summary("# Hello", "Daily", ["user@example.com"]) == 1
    smtp, = smtp_servers
    assert smtp.login_calls == [(expected, "secret")]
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


@pytest.fixture
def silent_mail_port(monkeypatch):
    """A server that accepts connections but never answers, like a stalled mail server."""
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    monkeypatch.setattr("src.services.email.MAIL_TIMEOUT_SEC", 0.2)
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield server.getsockname()[1]


@pytest.mark.parametrize("implicit_tls", [True, False])
def test_daily_summary_gives_up_on_a_silent_smtp_server(monkeypatch, caplog, silent_mail_port, implicit_tls):
    if implicit_tls:
        # Port 465 selects SMTP_SSL; send that connection to the local server.
        connect = partial(smtplib.SMTP_SSL, "127.0.0.1", silent_mail_port)
        monkeypatch.setattr("src.services.email.smtplib.SMTP_SSL", lambda server, port, **kwargs: connect(**kwargs))
    manager = EmailManager(
        _email_config(smtp_server="127.0.0.1", smtp_port=465 if implicit_tls else silent_mail_port)
    )

    assert manager.send_daily_summary("# Hello", "Daily", ["user@example.com"]) == 0
    assert "timed out" in caplog.text


def test_check_subscriptions_gives_up_on_a_silent_imap_server(caplog, silent_mail_port):
    manager = EmailManager(_email_config(imap_server="127.0.0.1", imap_port=silent_mail_port))

    manager.check_subscriptions(storage_manager=object())

    assert "timed out" in caplog.text


@pytest.mark.parametrize("language,rtl", [
    ("pa-Arab", True), ("pa-Guru", False),
    ("ar", True), ("ar-SA", True), ("fa", True), ("he", True), ("ur", True), ("en", False), ("zh", False),
])
def test_send_daily_summary_lays_out_right_to_left_languages(render_email, language, rtl):
    _, html = render_email("# عنوان\n\nنص", language=language)
    soup = BeautifulSoup(html, "html.parser")
    wrapper = soup.select_one('div[dir="rtl"]')
    assert (wrapper is not None) is rtl
    if rtl:
        assert wrapper["class"] == ["rtl"] and wrapper["lang"] == language
        assert wrapper.h1.get_text() == "عنوان"
        assert wrapper.select_one(".footer") is None
    assert soup.select_one(".footer") is not None


@pytest.mark.parametrize("imap_enabled", [True, False])
def test_footer_explains_unsubscribing_only_when_horizon_reads_mail(render_email, imap_enabled):
    _, body = render_email("# Daily", imap_enabled=imap_enabled, unsubscribe_keyword="LEAVE")
    # A reply has the subject "Re: ...", which Horizon does not treat as a request.
    instruction = 'send a new email to noreply@example.com with the subject "LEAVE"'
    assert (instruction in body) is imap_enabled
    assert ("unsubscribe" in body) is imap_enabled


def test_send_daily_summary_escapes_raw_html(render_email):
    _, html_body = render_email("# Hello\n\n<img src=x onerror=alert(1)>")
    assert "<h1>Hello</h1>" in html_body
    assert "<img src=x" not in html_body
    assert "&lt;img src=x" in html_body


@pytest.mark.parametrize("payload", [
    "Literal `x <img src=x onerror=alert(1)>` text",
    "Literal ``x <script>alert(1)</script>`` text",
    "`unmatched <img src=x onerror=alert(1)>",
])
@pytest.mark.parametrize("as_code", [False, True])
def test_send_daily_summary_keeps_backticks_and_html_literal(render_email, payload, as_code):
    from src.ai.summarizer import _escape_markdown

    summary = _escape_markdown(payload)
    if as_code:
        summary = f"``` {summary} ```"

    _, html_body = render_email(summary)
    soup = BeautifulSoup(html_body, "html.parser")
    assert soup.find(["img", "script"]) is None
    assert payload in soup.get_text()
    if as_code:
        assert soup.code.get_text() == payload
    else:
        assert soup.code is None


def test_send_daily_summary_does_not_double_escape_summary_text(render_email):
    from src.ai.summarizer import _escape_markdown

    title = _escape_markdown("Anthropic's \"memory\" post: R&D <script>x</script>")
    tag = _escape_markdown("AI R&D")
    summary = (
        f"> From 9 items\n\n**AI News**\n1. [{title}](#item-1)\n\n"
        f"{_escape_markdown('> not a quote')}\n\n**Tags**: `#{tag}`"
    )

    text_body, html_body = render_email(summary)
    assert "Anthropic's \"memory\" post: R&amp;D" in text_body
    assert "&amp;#x27;" not in html_body
    assert "&amp;quot;" not in html_body
    assert "&amp;amp;" not in html_body
    assert "Anthropic's \"memory\" post: R&amp;D" in html_body
    assert "<script>" not in html_body
    assert "<blockquote>\n<p>From 9 items</p>\n</blockquote>" in html_body
    assert "&gt; not a quote" in html_body
    assert "<ol>" in html_body
    assert "<code>#AI R&amp;D</code>" in html_body


def test_send_daily_summary_keeps_link_parameters_in_plain_text(render_email):
    from src.ai.summarizer import _safe_url

    # &copy must not turn into a copyright sign either.
    url = "https://en.wikipedia.org/w/index.php?title=Horizon&diff=2&oldid=1&copy=3"
    text_body, html_body = render_email(
        f"## [Changes]({_safe_url(url)})\n\nUse &amp;amp; here.\n\n"
        f'<details><summary>References</summary><ul><li><a href="{_safe_url(url)}">Diff</a></li></ul></details>'
    )

    assert f"## [Changes]({url})" in text_body
    assert f"- [Diff]({url})" in text_body
    assert "Use &amp;amp; here." in text_body
    assert [link["href"] for link in BeautifulSoup(html_body, "html.parser").find_all("a")] == [url, url]


def test_send_daily_summary_cleans_app_generated_markdown_html(render_email):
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

    text_body, html_body = render_email(summary)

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


def test_send_daily_summary_does_not_link_unsafe_details_href(render_email):
    summary = """# Daily

<details><summary>References</summary>
<ul>
<li><a href="javascript:alert(1)">click [me](https://evil.example)</a></li>
</ul>
</details>
"""

    text_body, html_body = render_email(summary)

    assert 'href="javascript:alert(1)"' not in html_body
    assert "[click](javascript:alert(1))" not in text_body
    assert "- click \\[me\\]\\(https://evil.example\\)" in text_body
    assert "click [me](https://evil.example)" in html_body


def test_send_daily_summary_shows_angle_brackets_in_reference_titles(render_email):
    summary = """# Daily

<details><summary>References</summary>
<ul>
<li><a href="https://example.com/a">Using Vec&lt;T&gt; and &lt;script&gt;</a></li>
<li>Path C:\\&lt;dir&gt; &amp; the &amp;lt; entity</li>
</ul>
</details>

`a\\<b`
"""

    plain, html_body = render_email(summary)
    assert "&amp;" not in plain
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

    def store(message_id, command, flags):
        seen.add(message_id)
        return "OK", [None]

    mail.store.side_effect = store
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
@pytest.mark.parametrize("retry_store", [False, True])
def test_check_subscriptions_applies_requests_in_numeric_order(
    monkeypatch, tmp_path, first, second, expected_replies, retry_store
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
    mail.store.return_value = ("OK", [None])
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))
    manager = EmailManager(_email_config())
    reply = Mock()
    monkeypatch.setattr(manager, "_send_reply", reply)

    if retry_store:
        mail.store.return_value = ("NO", [b"temporary failure"])
        manager.check_subscriptions(storage)
        assert mail.fetch.call_count == 1
        mail.search.side_effect = [("OK", [b"10 9"]), ("OK", [b""])]
        mail.store.return_value = ("OK", [None])

    manager.check_subscriptions(storage)

    assert storage.load_subscribers() == ([address] if second == "SUBSCRIBE" else [])
    assert [c.args[1] for c in reply.call_args_list] == expected_replies
    mail.assert_has_calls([
        call.search(None, '(UNSEEN SUBJECT "SUBSCRIBE")'),
        call.search(None, '(UNSEEN SUBJECT "UNSUBSCRIBE")'),
        call.fetch(b"9", "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])"),
        call.store(b"9", "+FLAGS.SILENT", r"(\Seen)"),
        call.fetch(b"10", "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])"),
        call.store(b"10", "+FLAGS.SILENT", r"(\Seen)"),
    ])


def test_unsubscribe_retries_after_subscriber_write_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    storage = StorageManager(str(tmp_path))
    storage.add_subscriber("reader@example.com")
    manager = EmailManager(_email_config())
    reply = Mock()
    monkeypatch.setattr(manager, "_send_reply", reply)
    mail = Mock(spec=imaplib.IMAP4_SSL)
    monkeypatch.setattr("src.services.email.imaplib.IMAP4_SSL", Mock(return_value=mail))
    seen = set()

    def fetch(number, query):
        if "PEEK" not in query:
            seen.add(number)
        return "OK", [(number, b"From: reader@example.com\r\nSubject: UNSUBSCRIBE\r\n\r\n")]

    def store(number, command, flags):
        seen.add(number)
        return "OK", [None]

    mail.search.side_effect = lambda *_: ("OK", [b"" if seen else b"1"])
    mail.fetch.side_effect = fetch
    mail.store.side_effect = store
    with monkeypatch.context() as patch:
        patch.setattr(storage, "_save_subscribers", Mock(side_effect=OSError("disk full")))
        manager.check_subscriptions(storage)
    assert storage.load_subscribers() == ["reader@example.com"]
    reply.assert_not_called()

    manager.check_subscriptions(storage)
    assert storage.load_subscribers() == []
    assert seen == {b"1"}
    reply.assert_called_once()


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
    mail.store.return_value = ("OK", [None])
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
        mail.store.assert_not_called()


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
def test_from_header_keeps_sender_name_and_address_apart(smtp_servers, sender_name):
    manager = EmailManager(_email_config(sender_name=sender_name))

    manager.send_daily_summary("# Hello", "Daily", ["user@example.com"])
    manager._send_reply("user@example.com", "Subscribed", "Done")

    messages = [message for smtp in smtp_servers for message in smtp.messages]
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
    mail.store.return_value = ("OK", [None])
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
