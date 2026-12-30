"""Deterministic normalization for localized AI output."""

import json
import re
import unicodedata
from pathlib import Path

from opencc import OpenCC


_TRADITIONAL_TO_SIMPLIFIED = OpenCC("t2s")

# Unicode isolates (left-to-right, first-strong, pop). Unlike HTML or CSS they survive
# Markdown conversion, so feeds, emails and chat messages all get them.
_LTR_ISOLATE, _AUTO_ISOLATE, _END_ISOLATE = "\u2066", "\u2068", "\u2069"
# Isolation marks already in untrusted text would close or unbalance ours.
_ISOLATE_MARKS = dict.fromkeys(range(0x2066, 0x206A))
_PARAGRAPH_BREAK = re.compile(r"(\n\s*\n)")


def is_rtl(language: str) -> bool:
    """Whether a language tag such as ``ar`` or ``ar-SA`` is written right to left."""
    tag = language.replace("_", "-").lower()
    if tag in _LOCALES:
        return _LOCALES[tag]["direction"] == "rtl"
    return tag.split("-")[0] in _RTL_LANGUAGES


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


_LOCALES_DIR = Path(__file__).parent / "locales"
_LOCALES = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in sorted(_LOCALES_DIR.glob("*.json"))
}
# Fixed UI strings per language tag. Unknown tags fall back to English;
# only AI-generated content follows arbitrary language tags.
LABELS = {tag: locale["labels"] for tag, locale in _LOCALES.items()}
# Languages written right to left: their pages and emails need ``dir="rtl"``.
# fa and he have no labels yet, so they stay in the fixed set.
_RTL_LANGUAGES = frozenset({"ar", "fa", "he", "ur"}) | {
    tag for tag, locale in _LOCALES.items() if locale["direction"] == "rtl"
}


def get_labels(language: str) -> dict[str, str]:
    """Return UI labels for a language tag, falling back to English."""
    return LABELS.get(language.lower(), LABELS["en"])


def block_lead(title: str, language: str) -> str:
    """The bold lead-in of a content block; a title ending in punctuation takes no colon."""
    template = get_labels(language)["block_title"]
    if template.endswith(":**"):
        title = title.strip()  # a space before the closing ** would also break the bold
        if title.endswith(("؟", "?", "!", ".", ":", "؛", "…")):
            template = template.removesuffix(":**") + "**"
    return template.format(title=isolate_ltr(title, language))
