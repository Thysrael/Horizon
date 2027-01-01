"""Right-to-left layout of published digests."""
import asyncio
import json
from collections import defaultdict
from pathlib import Path

import pytest
from rich.console import Console

from src.ai import localization
from src.ai.localization import get_labels, isolate, isolate_ltr, is_rtl
from src.models import Config
from src.processing import ProfileRegistry
from src.services.pages import save_pages_post
from src.services.publisher import DigestPublisher
from src.storage.manager import StorageManager

PROFILES = Path(__file__).resolve().parents[1] / "profiles"


@pytest.mark.parametrize("language,expected", [
    ("ar", True), ("ar-SA", True), ("ar_EG", True), ("fa", True), ("he", True), ("ur", True),
    ("ur-Latn", False), ("UR_latn_PK", False), ("ur-PK", True),
    ("PA_arab_PK", True), ("yi-Hebr", True), ("pa-Guru", False),
    ("en", False), ("zh", False), ("ru", False), ("fr", False), ("si", False), ("arc", False),
])
def test_is_rtl(language, expected) -> None:
    assert is_rtl(language) is expected


@pytest.mark.parametrize("tag,expected", [
    ("ar-SA", "ar"), ("AR_EG", "ar"), ("fr-CA", "fr"), ("ru-RU", "ru"),
    ("zh-TW", "en"), ("zh-Hant", "en"), ("ar-Latn", "en"),
    ("ar-Latn-SA", "en"), ("xx-YY", "en"),
])
def test_regional_labels(tag, expected):
    assert get_labels(tag) is localization.LABELS[expected]


def test_exact_labels_ignore_case():
    for tag, labels in localization.LABELS.items():
        assert get_labels(tag.upper()) is labels


def test_locale_lookup_prefers_exact_tags_and_requires_opt_in(tmp_path, monkeypatch):
    for tag in ("en", "ur-Latn", "es", "es-MX", "de", "it"):
        locale = {"direction": "ltr", "labels": {"header": tag}}
        if tag in ("es", "de"):
            locale["inherit_regions"] = tag == "es"
        (tmp_path / f"{tag}.json").write_text(json.dumps(locale), encoding="utf-8")
    locales = localization._load_locales(tmp_path)
    monkeypatch.setattr(localization, "_LOCALES", locales)
    monkeypatch.setattr(localization, "LABELS", {tag: loc["labels"] for tag, loc in locales.items()})
    assert get_labels("UR_latn")["header"] == "ur-Latn"
    assert get_labels("ES_mx")["header"] == "es-MX"
    assert get_labels("es-AR")["header"] == "es"
    assert get_labels("es-419")["header"] == "es"
    assert get_labels("es-Latn")["header"] == "en"
    assert get_labels("de-AT")["header"] == "en"
    assert get_labels("it-CH")["header"] == "en"


@pytest.mark.parametrize("change,error", [
    ({"inherit_regions": "false"}, "inherit_regions"),
    ({"direction": "auto"}, "direction"),
    ({"labels": {}}, "count"),
    ({"labels": {"count": "{wrong}"}}, "placeholders"),
])
def test_invalid_locale(tmp_path, change, error):
    base = {"direction": "ltr", "labels": {"count": "{total}"}}
    for tag, locale in [("en", base), ("fr", base | change)]:
        (tmp_path / f"{tag}.json").write_text(json.dumps(locale), encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        localization._load_locales(tmp_path)


def _post_body(tmp_path, monkeypatch, language: str) -> str:
    monkeypatch.chdir(tmp_path)  # posts are written under docs/_posts
    post = save_pages_post("# Title\n\n## عنوان\n\n- بند", "2026-12-24", language)
    return post.read_text(encoding="utf-8").partition("\n---\n\n")[2]


@pytest.mark.parametrize("language", ["ar", "pa-Arab"])
def test_pages_post_is_wrapped_in_a_right_to_left_markdown_block(tmp_path, monkeypatch, language) -> None:
    body = _post_body(tmp_path, monkeypatch, language)

    assert body.startswith(f'<div dir="rtl" lang="{language}" markdown="1">\n\n{{% raw %}}\n## عنوان')
    assert body.endswith("{% endraw %}\n\n</div>\n")


def test_pages_post_quotes_the_language_for_yaml(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    post = save_pages_post("# Nyheter\n\nTekst", "2026-12-24", "no")

    assert 'lang: "no"\n' in post.read_text(encoding="utf-8")


@pytest.mark.parametrize("language", ["en", "zh", "ru", "fr", "si"])
def test_left_to_right_pages_post_is_unchanged(tmp_path, monkeypatch, language) -> None:
    assert _post_body(tmp_path, monkeypatch, language) == "{% raw %}\n## عنوان\n\n- بند\n{% endraw %}\n"


def test_publisher_tells_email_the_digest_language(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    sent = []

    class Email:
        def send_daily_summary(self, summary, subject, subscribers, language="en"):
            sent.append(language)

    config = Config.model_validate({
        "ai": {"provider": "openai", "model": "m", "api_key_env": "UNUSED", "languages": ["ar", "en"]},
        "sources": {},
    })
    publisher = DigestPublisher(config, StorageManager(str(tmp_path / "data")),
                                ProfileRegistry.load(PROFILES, "tech-news"), Console(), defaultdict(str))
    publisher.email = Email()

    asyncio.run(publisher.publish([], total_fetched=0, date="2026-12-24"))

    assert sent == ["ar", "en"]


def test_each_left_to_right_paragraph_is_isolated_on_its_own() -> None:
    text = "One.\n\nمرحبا\n\nTwo?"

    assert isolate_ltr(text, "ar") == "\u2066One.\u2069\n\nمرحبا\n\n\u2066Two?\u2069"
    assert isolate_ltr(text, "en") == text
    assert isolate_ltr("", "ar") == ""


def test_single_paragraph_breaks_restart_direction_isolation() -> None:
    for separator in ("\n", "\r\n", "\r", "\u2029"):
        text = separator.join(("One.", "Two?", "مرحبا", "Three!"))
        expected = separator.join(("\u2066One.\u2069", "\u2066Two?\u2069", "مرحبا", "\u2066Three!\u2069"))
        assert isolate_ltr(text, "ar") == expected
        assert isolate_ltr(text, "en") == text


def test_a_tag_takes_its_direction_from_its_first_letter() -> None:
    assert isolate("`#وسم`", "ar") == "\u2068`#وسم`\u2069"
    assert isolate("`#AI`", "en") == "`#AI`"


def test_isolation_survives_loose_blank_lines_and_stray_marks() -> None:
    assert isolate_ltr("One.\n \n\nTwo?", "ar") == "\u2066One.\u2069\n \n\n\u2066Two?\u2069"
    assert isolate_ltr("a\u2069b", "ar") == "\u2066ab\u2069"
    assert isolate("`#\u2069x`", "ar") == "\u2068`#x`\u2069"
