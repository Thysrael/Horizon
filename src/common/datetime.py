"""Normalize timestamps supplied by external sources."""

from datetime import UTC, datetime


def ensure_utc(moment: datetime) -> datetime:
    """Treat timestamps without an explicit timezone as UTC."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def parse_timestamp(value: object) -> datetime | None:
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        return ensure_utc(value) if isinstance(value, datetime) else None
    except (ValueError, OverflowError):
        return None
