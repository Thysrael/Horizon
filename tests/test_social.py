from datetime import UTC, datetime, timedelta, timezone

import pytest

from src.common.datetime import parse_timestamp
from src.scrapers.social import post_title


@pytest.mark.parametrize("prefix, expected", [
    ("GPT-6.3 is out. ", "GPT-6.3 is out."),
    ("Ask @jay.bsky.social! ", "Ask @jay.bsky.social!"),
    ("It works!🔥 ", "It works!"),
    ("What?! Really ", "What?!"),
    ("模型发布了。", "模型发布了。"),
    ("", "x" * 80),
])
def test_long_post_title_ends_at_a_sentence(prefix, expected):
    assert post_title(prefix + "x" * 90 + ". End") == expected


def test_telegram_keeps_english_punctuation_until_a_cjk_sentence_end():
    assert post_title("One. Two。" + "x" * 90, cjk_only=True) == "One. Two。"


def test_long_post_title_keeps_a_non_ascii_domain_after_a_handle():
    line = "Following @alice.例え.jp " + "x" * 90 + ". End"
    assert post_title(line) == line[:80]
    assert post_title("Café au lait. Suite " + "x" * 90) == "Café au lait."
    assert post_title("It works!🔥 " + "x" * 90 + ". End") == "It works!"


def test_timestamps_normalize_to_utc():
    expected = datetime(2025, 1, 1, 4, tzinfo=UTC)
    assert parse_timestamp(datetime(2025, 1, 1, 4)) == expected
    assert parse_timestamp("2025-01-01T12:00:00+08:00") == expected
    for invalid in ("not-a-date", 42, None):
        assert parse_timestamp(invalid) is None


def test_timestamps_outside_the_utc_range_are_invalid():
    assert parse_timestamp("0001-01-01T00:00:00+00:00") == datetime(1, 1, 1, tzinfo=UTC)
    assert parse_timestamp("0001-01-01T00:00:00") == datetime(1, 1, 1, tzinfo=UTC)
    assert parse_timestamp("9999-12-31T23:00:00+00:00") == datetime(9999, 12, 31, 23, tzinfo=UTC)
    for overflow in (
        "0001-01-01T00:00:00+01:00",
        "9999-12-31T23:59:59-01:00",
        datetime(1, 1, 1, tzinfo=UTC).replace(tzinfo=timezone(timedelta(hours=1))),
    ):
        assert parse_timestamp(overflow) is None
