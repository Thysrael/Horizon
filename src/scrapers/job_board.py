"""Small shared parsing helpers for public job boards."""

from pydantic import HttpUrl, ValidationError


def text_field(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def public_url(value: object) -> HttpUrl | None:
    try:
        url = HttpUrl(text_field(value))
    except ValidationError:
        return None
    return url if url.scheme == "https" and not url.username and not url.password else None


def matches_keywords(text: str, keywords: list[str]) -> bool:
    """Optional case-insensitive substring filter; not an eligibility check."""
    return not keywords or any(keyword.casefold() in text.casefold() for keyword in keywords)
