"""Deterministic normalization for localized AI output."""

import json
import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from string import Formatter

from opencc import OpenCC

from ..models import locale_key


_TRADITIONAL_TO_SIMPLIFIED = OpenCC("t2s")

# Unicode isolates (left-to-right, first-strong, pop). Unlike HTML or CSS they survive
# Markdown conversion, so feeds, emails and chat messages all get them.
_LTR_ISOLATE, _AUTO_ISOLATE, _END_ISOLATE = "\u2066", "\u2068", "\u2069"
# Isolation marks already in untrusted text would close or unbalance ours.
_ISOLATE_MARKS = dict.fromkeys(range(0x2066, 0x206A))
# Unicode bidi paragraphs end at a single separator, even without a blank line.
_PARAGRAPH_BREAK = re.compile(r"([\r\n\x1c-\x1e\x85\u2029]+)")


def _placeholders(template: str, label: str) -> set[str]:
    if not isinstance(template, str) or not template.strip():
        raise ValueError(f"{label}: expected a non-empty string")
    try:
        # {dt.day} and {dt:%d} both need the same datetime argument.
        return {name.partition(".")[0] for _, name, _, _ in Formatter().parse(template) if name is not None}
    except ValueError as exc:
        raise ValueError(f"{label}: invalid format string: {exc}") from exc


def _load_locales(directory: Path) -> dict[str, dict]:
    locales = {}
    for path in sorted(directory.glob("*.json")):
        tag = locale_key(path.stem)
        if tag in locales:
            raise ValueError(f"{path.name}: duplicate locale {tag}")
        locale = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(locale, dict) or locale.get("direction") not in ("ltr", "rtl"):
            raise ValueError(f"{path.name}: direction must be ltr or rtl")
        if not isinstance(locale.get("labels"), dict):
            raise ValueError(f"{path.name}: expected a labels object")
        if not isinstance(locale.get("inherit_regions", False), bool):
            raise ValueError(f"{path.name}: inherit_regions must be a boolean")
        locales[tag] = locale
    if "en" not in locales:
        raise ValueError("Missing English fallback locale en.json")
    english = locales["en"]["labels"]
    expected = {key: _placeholders(text, f"en.{key}") for key, text in english.items()}
    for tag, locale in locales.items():
        if tag == "en":
            continue
        labels = locale["labels"]
        if mismatch := labels.keys() ^ english.keys():
            raise ValueError(f"{tag}: label keys differ from English: {sorted(mismatch)}")
        for key, text in labels.items():
            if _placeholders(text, f"{tag}.{key}") != expected[key]:
                raise ValueError(f"{tag}.{key}: placeholders differ from English")
    return locales


_LOCALES = _load_locales(Path(__file__).parent / "locales")
LABELS = {tag: locale["labels"] for tag, locale in _LOCALES.items()}


def locale_keys(language: str) -> Iterator[str]:
    """Try the exact locale first, then a base locale that opts into regional inheritance."""
    tag = locale_key(language)
    yield tag
    base, _, region = tag.partition("-")
    if re.fullmatch(r"[a-z]{2}|[0-9]{3}", region) and _LOCALES.get(base, {}).get("inherit_regions", False):
        yield base


def get_labels(language: str) -> dict[str, str]:
    """Prefer exact locales, then supported regional fallbacks, then English."""
    return next((LABELS[key] for key in locale_keys(language) if key in LABELS), LABELS["en"])


def is_rtl(language: str) -> bool:
    """Prefer the locale's direction, then an explicit script, then the base language."""
    tag = locale_key(language)
    if tag in _LOCALES:
        return _LOCALES[tag]["direction"] == "rtl"
    base, _, suffix = tag.partition("-")
    script = suffix.partition("-")[0]
    if script in {"arab", "hebr"}:
        return True
    if script == "latn":
        return False
    if base in _LOCALES:
        return _LOCALES[base]["direction"] == "rtl"
    return base in {"ar", "fa", "he", "ur"}


def isolate(text: str, language: str) -> str:
    """Give a tag its own direction inside a right-to-left digest, so its "#" stays in front."""
    if not is_rtl(language):
        return text
    return f"{_AUTO_ISOLATE}{text.translate(_ISOLATE_MARKS)}{_END_ISOLATE}"


def isolate_ltr(text: str, language: str) -> str:
    """Keep left-to-right text, such as an English source title, readable in a right-to-left digest."""
    if not is_rtl(language):
        return text
    # An isolate ends with its paragraph, so each paragraph gets its own.
    return "".join(
        f"{_LTR_ISOLATE}{part.translate(_ISOLATE_MARKS)}{_END_ISOLATE}" if _is_left_to_right(part) else part
        for part in _PARAGRAPH_BREAK.split(text)
    )


def _is_left_to_right(text: str) -> bool:
    return bool(text.strip()) and not any(unicodedata.bidirectional(char) in ("R", "AL") for char in text)


def normalize_language(text: str, language: str) -> str:
    """Normalize generated text to the script implied by its language tag."""
    if language.lower() == "zh":
        return _TRADITIONAL_TO_SIMPLIFIED.convert(text)
    return text


def block_lead(title: str, language: str) -> str:
    """The bold lead-in of a content block; a title ending in punctuation takes no colon."""
    template = get_labels(language)["block_title"]
    if template.endswith(":**"):
        title = title.strip()  # a space before the closing ** would also break the bold
        if title.endswith(("؟", "?", "!", ".", ":", "؛", "…")):
            template = template.removesuffix(":**") + "**"
    return template.format(title=isolate_ltr(title, language))
