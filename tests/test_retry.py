from datetime import UTC, datetime

import pytest

from src.common.retry import retry_after_seconds


@pytest.mark.parametrize("header, expected", [
    ("7", 7), ("0.5", 0.5), ("-1", 0), (None, 5), ("invalid", 5),
    ("Mon, 05 Jan 2026 00:00:01 GMT", 1),
    ("Sun, 04 Jan 2026 23:59:59 GMT", 0),
])
def test_retry_after_seconds(header, expected):
    now = datetime(2026, 1, 5, microsecond=500_000, tzinfo=UTC)
    assert retry_after_seconds(header, now=now) == expected
