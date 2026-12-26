"""Google Translate integration for Horizon multilingual digests.

Translates generated digest Markdown and UI/profile labels into any supported
language without adding or altering region-based news sources.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Literal

logger = logging.getLogger(__name__)

TranslationProvider = Literal["none", "google_cloud", "google_web"]

GOOGLE_CLOUD_TRANSLATE_URL = (
    "https://translation.googleapis.com/language/translate/v2"
)
GOOGLE_WEB_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"

# Matches Horizon's documented RTL tags (see docs/configuration.md).
RTL_LANGUAGES: frozenset[str] = frozenset({"ar", "fa", "he", "ur"})

# Bare ISO 639-1 / BCP-47 tags mapped to human-readable English names.
SUPPORTED_LANGUAGES: dict[str, str] = {
    "ar": "Arabic",
    "bg": "Bulgarian",
    "bn": "Bengali",
    "bs": "Bosnian",
    "cs": "Czech",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spanish",
    "fa": "Persian",
    "fi": "Finnish",
    "fr": "French",
    "he": "Hebrew",
    "hi": "Hindi",
    "hr": "Croatian",
    "hu": "Hungarian",
    "id": "Indonesian",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "ms": "Malay",
    "nl": "Dutch",
    "no": "Norwegian",
    "pl": "Polish",
    "pt": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "sk": "Slovak",
    "sl": "Slovenian",
    "sr": "Serbian",
    "sv": "Swedish",
    "th": "Thai",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "ur": "Urdu",
    "vi": "Vietnamese",
    "zh": "Chinese (Simplified)",
    "zh-TW": "Chinese (Traditional)",
}

# Mapping from Horizon language tags to Google Translate API codes.
_GOOGLE_CODE_OVERRIDES: dict[str, str] = {
    "zh": "zh-CN",
    "zh-CN": "zh-CN",
    "zh-HK": "zh-TW",
    "zh-TW": "zh-TW",
}


class TranslationError(RuntimeError):
    """Raised when translation cannot be completed and fallback is disabled."""


@dataclass
class TranslationConfig:
    """Runtime configuration for the optional `translation` section of config.json.

    Example:
        {
          "translation": {
            "enabled": true,
            "provider": "google_cloud",
            "api_key_env": "GOOGLE_TRANSLATE_API_KEY",
            "source_language": "en",
            "cache_path": "data/translation_cache.json",
            "max_chunk_chars": 4500,
            "timeout_sec": 15,
            "fallback_to_source": true
          }
        }
    """

    enabled: bool = False
    provider: TranslationProvider = "none"
    api_key_env: str = "GOOGLE_TRANSLATE_API_KEY"
    source_language: str = "en"
    cache_path: str | None = "data/translation_cache.json"
    max_chunk_chars: int = 4500
    timeout_sec: float = 15.0
    fallback_to_source: bool = True

    def resolve_api_key(self) -> str | None:
        """Read the API key from the configured environment variable."""
        if not self.api_key_env:
            return None
        value = os.environ.get(self.api_key_env, "").strip()
        return value or None

    @classmethod
    def from_dict(cls, data: dict | None) -> "TranslationConfig":
        """Build a TranslationConfig from a JSON config dictionary."""
        if not data:
            return cls()
        provider = data.get("provider", "none")
        if provider not in ("none", "google_cloud", "google_web"):
            raise ValueError(
                f"Unsupported translation provider '{provider}'. "
                "Expected 'none', 'google_cloud', or 'google_web'."
            )
        return cls(
            enabled=bool(data.get("enabled", provider != "none")),
            provider=provider,
            api_key_env=str(data.get("api_key_env", "GOOGLE_TRANSLATE_API_KEY")),
            source_language=normalize_language_tag(
                str(data.get("source_language", "en"))
            ),
            cache_path=data.get("cache_path", "data/translation_cache.json"),
            max_chunk_chars=max(200, int(data.get("max_chunk_chars", 4500))),
            timeout_sec=max(1.0, float(data.get("timeout_sec", 15.0))),
            fallback_to_source=bool(data.get("fallback_to_source", True)),
        )


def normalize_language_tag(tag: str) -> str:
    """Normalize a BCP-47 language tag to Horizon's bare-tag convention.

    Region suffixes are stripped when the base tag is supported (for example,
    ``ar-SA`` -> ``ar`` and ``bs-BA`` -> ``bs``), except for Traditional
    Chinese tags (``zh-TW``, ``zh-HK``) which map to ``zh-TW``.
    """
    cleaned = tag.strip().replace("_", "-")
    if not cleaned:
        raise ValueError("Language tag cannot be empty.")

    parts = [p for p in cleaned.split("-") if p]
    base = parts[0].lower()

    if base == "zh" and len(parts) > 1:
        region = parts[1].upper()
        if region in ("TW", "HK", "HANT"):
            return "zh-TW"
        return "zh"

    if base in SUPPORTED_LANGUAGES:
        return base

    return base if len(parts) == 1 else f"{base}-{parts[1].upper()}"


def to_google_language_code(tag: str) -> str:
    """Convert a Horizon language tag to a Google Translate language code."""
    normalized = normalize_language_tag(tag)
    return _GOOGLE_CODE_OVERRIDES.get(normalized, normalized)


def is_rtl(tag: str) -> bool:
    """Return True if the given language tag uses right-to-left layout."""
    return normalize_language_tag(tag) in RTL_LANGUAGES


def is_supported_language(tag: str) -> bool:
    """Return True if the normalized tag is in SUPPORTED_LANGUAGES."""
    try:
        return normalize_language_tag(tag) in SUPPORTED_LANGUAGES
    except ValueError:
        return False


def list_supported_languages() -> dict[str, str]:
    """Return a copy of the supported language code -> name mapping."""
    return dict(SUPPORTED_LANGUAGES)


def _chunk_text(text: str, max_chars: int) -> list[str]:
    """Split text into chunks up to max_chars without breaking paragraphs if possible."""
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    current = ""
    paragraphs = re.split(r"(\n\s*\n)", text)

    for part in paragraphs:
        if len(current) + len(part) <= max_chars:
            current += part
            continue

        if current:
            chunks.append(current)
            current = ""

        if len(part) <= max_chars:
            current = part
            continue

        for line in part.splitlines(keepends=True):
            if len(current) + len(line) <= max_chars:
                current += line
                continue
            if current:
                chunks.append(current)
                current = ""
            if len(line) <= max_chars:
                current = line
            else:
                start = 0
                while start < len(line):
                    end = min(start + max_chars, len(line))
                    if end < len(line):
                        space = line.rfind(" ", start, end)
                        if space > start:
                            end = space + 1
                    chunks.append(line[start:end])
                    start = end

    if current:
        chunks.append(current)

    return chunks


class MarkdownProtector:
    """Replace code blocks, inline code, and URLs with placeholders during translation."""

    _FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
    _INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
    _LINK_URL_RE = re.compile(r"(\]\()([^)\s]+)(\))")
    _BARE_URL_RE = re.compile(r"https?://[^\s<>)\]]+")

    def __init__(self) -> None:
        self._tokens: list[tuple[str, str]] = []

    def _stash(self, value: str) -> str:
        idx = len(self._tokens)
        placeholder = f"HZPROT{idx}END"
        self._tokens.append((placeholder, value))
        return placeholder

    def protect(self, markdown: str) -> str:
        """Mask non-translatable Markdown spans and return protected text."""
        self._tokens = []
        text = self._FENCED_CODE_RE.sub(lambda m: self._stash(m.group(0)), markdown)
        text = self._INLINE_CODE_RE.sub(lambda m: self._stash(m.group(0)), text)
        text = self._LINK_URL_RE.sub(
            lambda m: f"{m.group(1)}{self._stash(m.group(2))}{m.group(3)}",
            text,
        )
        text = self._BARE_URL_RE.sub(lambda m: self._stash(m.group(0)), text)
        return text

    def restore(self, translated: str) -> str:
        """Restore masked Markdown spans in reverse order."""
        text = translated
        for placeholder, original in reversed(self._tokens):
            text = text.replace(placeholder, original)
        return text


@dataclass
class TranslationCache:
    """Lightweight JSON-backed cache keyed by (source, target, sha256(text))."""

    path: Path | None = None
    _entries: dict[str, str] = field(default_factory=dict, repr=False)
    _dirty: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        if self.path and self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._entries = {
                        str(k): str(v) for k, v in loaded.items()
                    }
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning(
                    "Could not load translation cache from %s: %s",
                    self.path,
                    exc,
                )

    @staticmethod
    def make_key(source_lang: str, target_lang: str, text: str) -> str:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return f"{source_lang}:{target_lang}:{digest}"

    def get(self, source_lang: str, target_lang: str, text: str) -> str | None:
        return self._entries.get(self.make_key(source_lang, target_lang, text))

    def set(
        self,
        source_lang: str,
        target_lang: str,
        text: str,
        translated: str,
    ) -> None:
        self._entries[self.make_key(source_lang, target_lang, text)] = translated
        self._dirty = True

    def save(self) -> None:
        if not self.path or not self._dirty:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self._entries, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self._dirty = False
        except OSError as exc:
            logger.warning(
                "Could not persist translation cache to %s: %s",
                self.path,
                exc,
            )


HttpPostFn = Callable[[str, dict, float], dict]
HttpGetFn = Callable[[str, float], list]


def _default_http_post(url: str, payload: dict, timeout_sec: float) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _default_http_get(url: str, timeout_sec: float) -> list:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Horizon-Translator/1.0"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        return json.loads(resp.read().decode("utf-8"))


class GoogleTranslator:
    """Translate Horizon digest content and labels via Google Translate.

    This module intentionally only translates output text and labels; it never
    modifies configured news sources or introduces region-specific news feeds.
    """

    def __init__(
        self,
        config: TranslationConfig,
        *,
        http_post: HttpPostFn | None = None,
        http_get: HttpGetFn | None = None,
    ) -> None:
        self.config = config
        self._http_post = http_post or _default_http_post
        self._http_get = http_get or _default_http_get
        cache_path = Path(config.cache_path) if config.cache_path else None
        self.cache = TranslationCache(path=cache_path)

    def translate_text(
        self,
        text: str,
        target_lang: str,
        *,
        source_lang: str | None = None,
    ) -> str:
        """Translate plain text from source_lang to target_lang."""
        if not text or not text.strip():
            return text

        src = normalize_language_tag(source_lang or self.config.source_language)
        tgt = normalize_language_tag(target_lang)
