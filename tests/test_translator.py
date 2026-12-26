"""Unit tests for Horizon's Google Translate integration (src/services/translator.py).

Runnable with either:
    uv run pytest tests/test_translator.py
or:
    python3 -m unittest test_translator.py
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.services.translator import (
    GoogleTranslator,
    MarkdownProtector,
    TranslationConfig,
    TranslationError,
    _chunk_text,
    is_rtl,
    is_supported_language,
    normalize_language_tag,
    to_google_language_code,
)


class TestLanguageNormalization(unittest.TestCase):
    def test_strips_region_tags_for_supported_bare_codes(self) -> None:
        self.assertEqual(normalize_language_tag("ar-SA"), "ar")
        self.assertEqual(normalize_language_tag("bs_BA"), "bs")
        self.assertEqual(normalize_language_tag("pt-BR"), "pt")
        self.assertEqual(normalize_language_tag("en-US"), "en")

    def test_preserves_traditional_chinese_distinction(self) -> None:
        self.assertEqual(normalize_language_tag("zh-TW"), "zh-TW")
        self.assertEqual(normalize_language_tag("zh-HK"), "zh-TW")
        self.assertEqual(normalize_language_tag("zh-CN"), "zh")
        self.assertEqual(to_google_language_code("zh"), "zh-CN")
        self.assertEqual(to_google_language_code("zh-TW"), "zh-TW")

    def test_empty_tag_raises(self) -> None:
        with self.assertRaises(ValueError):
            normalize_language_tag("   ")

    def test_rtl_detection(self) -> None:
        for tag in ("ar", "ar-SA", "fa", "he", "ur"):
            self.assertTrue(is_rtl(tag), f"Expected RTL for {tag}")
        for tag in ("en", "zh", "bs", "de", "fr", "ru"):
            self.assertFalse(is_rtl(tag), f"Expected LTR for {tag}")

    def test_supports_beyond_english_and_chinese(self) -> None:
        for tag in ("bs", "hr", "sr", "de", "fr", "es", "ja", "ko", "ru", "ar", "tr"):
            self.assertTrue(is_supported_language(tag))


class TestMarkdownProtector(unittest.TestCase):
    def test_preserves_code_and_urls(self) -> None:
        source = (
            "# Daily Briefing\n\n"
            "Read [Horizon](https://github.com/Thysrael/Horizon) and run "
            "`uv run horizon`.\n\n"
            "```bash\n"
            "uv sync\n"
            "```\n\n"
            "More details at https://example.com/news\n"
        )
        protector = MarkdownProtector()
        protected = protector.protect(source)

        self.assertNotIn("https://github.com/Thysrael/Horizon", protected)
        self.assertNotIn("uv run horizon", protected)
        self.assertNotIn("uv sync", protected)
        self.assertNotIn("https://example.com/news", protected)

        fake_translated = protected.replace("Daily Briefing", "Dnevni brifing")
        restored = protector.restore(fake_translated)

        self.assertIn("# Dnevni brifing", restored)
        self.assertIn("[Horizon](https://github.com/Thysrael/Horizon)", restored)
        self.assertIn("`uv run horizon`", restored)
        self.assertIn("```bash\nuv sync\n```", restored)
        self.assertIn("https://example.com/news", restored)


class TestChunking(unittest.TestCase):
    def test_splits_large_text_without_losing_content(self) -> None:
        text = "\n\n".join(f"Paragraph {i} " + ("word " * 20) for i in range(6))
        chunks = _chunk_text(text, max_chars=220)
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join(chunks), text)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 220)


class TestGoogleTranslator(unittest.TestCase):
    def test_disabled_or_same_language_is_noop(self) -> None:
        cfg = TranslationConfig(enabled=False, provider="none")
        translator = GoogleTranslator(cfg)
        self.assertEqual(translator.translate_text("Hello world", "bs"), "Hello world")

        cfg_same = TranslationConfig(enabled=True, provider="google_web", source_language="en")
        translator_same = GoogleTranslator(cfg_same)
        self.assertEqual(translator_same.translate_text("Hello world", "en-US"), "Hello world")

    def test_google_cloud_translation_and_cache(self) -> None:
        calls: list[dict] = []

        def fake_post(url: str, payload: dict, timeout: float) -> dict:
            calls.append({"url": url, "payload": payload, "timeout": timeout})
            return {
                "data": {
                    "translations": [
                        {"translatedText": "Dnevni &quot;AI&quot; brifing"}
                    ]
                }
            }

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_file = Path(tmpdir) / "translation_cache.json"
            cfg = TranslationConfig(
                enabled=True,
                provider="google_cloud",
                api_key_env="TEST_GT_KEY",
                cache_path=str(cache_file),
            )
            with mock.patch.dict(os.environ, {"TEST_GT_KEY": "secret-key"}):
                translator = GoogleTranslator(cfg, http_post=fake_post)
                first = translator.translate_text('Daily "AI" briefing', "bs-BA")
                second = translator.translate_text('Daily "AI" briefing', "bs")
                translator.flush_cache()

            self.assertEqual(first, 'Dnevni "AI" brifing')
            self.assertEqual(second, 'Dnevni "AI" brifing')
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["payload"]["target"], "bs")
            self.assertIn("key=secret-key", calls[0]["url"])
            self.assertTrue(cache_file.exists())

            translator_reloaded = GoogleTranslator(cfg, http_post=fake_post)
            cached = translator_reloaded.translate_text('Daily "AI" briefing', "bs")
            self.assertEqual(cached, 'Dnevni "AI" brifing')
            self.assertEqual(len(calls), 1)

    def test_google_web_translation_parses_segments(self) -> None:
        def fake_get(url: str, timeout: float) -> list:
            self.assertIn("tl=de", url)
            return [[["Hallo ", "Hello "], ["Welt", "world"]]]

        cfg = TranslationConfig(enabled=True, provider="google_web", cache_path=None)
        translator = GoogleTranslator(cfg, http_get=fake_get)
        result = translator.translate_text("Hello world", "de")
        self.assertEqual(result, "Hallo Welt")

    def test_missing_api_key_fallback_and_strict_mode(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg_fallback = TranslationConfig(
                enabled=True,
                provider="google_cloud",
                api_key_env="MISSING_KEY",
                cache_path=None,
                fallback_to_source=True,
            )
            t_fallback = GoogleTranslator(cfg_fallback)
            self.assertEqual(t_fallback.translate_text("Hello", "fr"), "Hello")

            cfg_strict = TranslationConfig(
                enabled=True,
                provider="google_cloud",
                api_key_env="MISSING_KEY",
                cache_path=None,
                fallback_to_source=False,
            )
            t_strict = GoogleTranslator(cfg_strict)
            with self.assertRaises(TranslationError):
                t_strict.translate_text("Hello", "fr")

    def test_translate_labels(self) -> None:
        def fake_get(url: str, timeout: float) -> list:
            if "Overview" in url:
                return [[["Resumen", "Overview"]]]
            return [[["Fuentes", "Sources"]]]

        cfg = TranslationConfig(enabled=True, provider="google_web", cache_path=None)
        translator = GoogleTranslator(cfg, http_get=fake_get)
        labels = translator.translate_labels(
            {"overview": "Overview", "sources": "Sources"},
            target_lang="es",
        )
        self.assertEqual(labels, {"overview": "Resumen", "sources": "Fuentes"})


if __name__ == "__main__":
    unittest.main()
