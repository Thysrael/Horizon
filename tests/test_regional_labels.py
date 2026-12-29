import unittest

from src.ai.localization import LABELS, get_labels


class RegionalLabelsTest(unittest.TestCase):
    def test_region_uses_available_language_labels(self):
        for tag, base in (("ar-SA", "ar"), ("AR_EG", "ar"), ("fr-CA", "fr"), ("ru-RU", "ru")):
            with self.subTest(tag=tag):
                self.assertEqual(get_labels(tag)["header"], LABELS[base]["header"])

    def test_unknown_language_still_uses_english(self):
        self.assertIs(get_labels("xx-YY"), LABELS["en"])

    def test_exact_labels_take_priority(self):
        for tag, labels in LABELS.items():
            with self.subTest(tag=tag):
                self.assertIs(get_labels(tag.upper()), labels)

    def test_script_variants_keep_their_existing_fallback(self):
        for tag in ("zh-TW", "zh-Hant", "ar-Latn"):
            with self.subTest(tag=tag):
                self.assertIs(get_labels(tag), LABELS["en"])
