from datetime import UTC, datetime

import pytest

from src.common.datetime import parse_timestamp
from src.scrapers.social import post_title


@pytest.mark.parametrize("prefix, expected", [
    ("GPT-6.3 is out. ", "GPT-6.3 is out."),
    ("Ask @jay.bsky.social! ", "Ask @jay.bsky.social!"),
    ("Following @alice.例え.jp ", "Following @alice.例え.jp ".ljust(80, "x")),
    ("Café au lait. Suite ", "Café au lait."),
    ("It works!🔥 ", "It works!"),
    ("What?! Really ", "What?!"),
    ("... and more. Then ", "... and more."),
    ("Prof. Lee is back. New ", "Prof. Lee is back."),
    ("This is plan B. Next ", "This is plan B."),
    ("The U.S. Senate votes. It ", "The U.S. Senate votes."),
    ("模型发布了。", "模型发布了。"),
    ("", "x" * 80),
])
def test_long_post_title_ends_at_a_sentence(prefix, expected):
    assert post_title(prefix + "x" * 90 + ". End") == expected


def test_fallback_title_uses_the_same_first_line_limit():
    assert post_title("  ", fallback="x" * 90) == "x" * 80


def test_telegram_keeps_english_punctuation_until_a_cjk_sentence_end():
    assert post_title("One. Two。" + "x" * 90, cjk_only=True) == "One. Two。"


def test_timestamps_normalize_to_utc():
    expected = datetime(2025, 1, 1, 4, tzinfo=UTC)
    assert parse_timestamp(datetime(2025, 1, 1, 4)) == expected
    assert parse_timestamp("2025-01-01T12:00:00+08:00") == expected
    for invalid in ("not-a-date", 42, None, "0001-01-01T00:00:00+01:00"):
        assert parse_timestamp(invalid) is None
