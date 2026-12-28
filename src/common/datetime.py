"""Normalize timestamps supplied by external sources."""

from datetime import UTC, datetime


def ensure_utc(moment: datetime) -> datetime:
    """Treat timestamps without an explicit timezone as UTC."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def parse_timestamp(value: object) -> datetime | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    try:
        return ensure_utc(value)
    except OverflowError:
        return None
