"""Parse HTTP Retry-After headers; callers decide how long they can wait."""

import math
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime


def retry_after_seconds(value: str | None, *, default: float = 5, now: datetime | None = None) -> float:
    if not value:
        return default
    try:
        delay = float(value)
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=UTC)
            delay = math.ceil((retry_at - (now or datetime.now(UTC))).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return default
    return max(0, delay) if math.isfinite(delay) else default
