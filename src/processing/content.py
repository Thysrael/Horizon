"""Select bounded source content and render community comments for prompts."""

from typing import Iterable, Literal

from ..models import Comment, ContentItem, SourceType


def github_stargazers(*items: ContentItem) -> list[str]:
    """GitHub logins are case-insensitive. Preserve the first spelling and order."""
    names: dict[str, str] = {}
    for item in items:
        users = item.metadata.get("github_starred_by")
        if isinstance(users, list):
            for user in users:
                if isinstance(user, str) and (name := user.strip()):
                    names.setdefault(name.casefold(), name)
    return list(names.values())


def comment_identity(
    comment: Comment,
) -> tuple[SourceType | None, str | None, str]:
    """Return the stable first-version identity used when merging comments."""
    return (comment.source_type, comment.author, comment.text)


def _format_comment(comment: Comment) -> str:
    """Render one comment in the style its source used in prompts."""
    if comment.source_type == SourceType.REDDIT:
        score = comment.score if comment.score is not None else 0
        return f"[{comment.author or 'anon'} ({score} pts)]: {comment.text}"
    if comment.source_type == SourceType.TWITTER:
        handle = (comment.author or "unknown").lstrip("@") or "unknown"
        likes = comment.score if comment.score is not None else 0
        replies = comment.replies if comment.replies is not None else 0
        return f"[@{handle} | ❤️ {likes} | 💬 {replies}] {comment.text}"
    return f"[{comment.author or 'anon'}]: {comment.text}"


def render_comments(
    comments: Iterable[Comment],
    primary_source_type: SourceType | None = None,
) -> str:
    """Render typed comments as the prompt text that used to be stored inline.

    Consecutive comments from the same source keep that source's original line
    style. A source header is inserted when the source changes, including when
    the first comments came from a duplicate with a different source type.
    """
    items = list(comments)
    if not items:
        return ""

    groups: list[tuple[SourceType | None, list[Comment]]] = []
    for comment in items:
        if groups and groups[-1][0] == comment.source_type:
            groups[-1][1].append(comment)
        else:
            groups.append((comment.source_type, [comment]))

    sections: list[str] = []
    active_source = primary_source_type
    for source, group in groups:
        separator = "\n" if source == SourceType.TWITTER else "\n\n"
        section = separator.join(_format_comment(comment) for comment in group)
        if source is not None:
            if active_source is None:
                active_source = source
            elif source != active_source:
                section = f"--- From {source.value} ---\n{section}"
                active_source = source
        sections.append(section)
    return "\n\n".join(sections)


def render_visible_content(
    content: str | None,
    comments: Iterable[Comment],
    primary_source_type: SourceType | None = None,
) -> str:
    """Render body text and comments as canonical visible text.

    Comments are introduced by the visible ``--- Top Comments ---`` heading
    with one blank line on either side. This is for callers that intentionally
    show both, such as profile classification; it is not a storage format or
    a parsing protocol.
    """
    body = (content or "").strip()
    rendered_comments = render_comments(comments, primary_source_type)
    if not rendered_comments:
        return body
    parts = [body] if body else []
    parts.extend(["--- Top Comments ---", rendered_comments])
    return "\n\n".join(parts)


def select_content(
    content: str,
    max_chars: int,
    sampling: Literal["prefix", "head-middle-tail"],
) -> str:
    """Return a bounded excerpt while preserving a long article's conclusion."""
    text = content.strip()
    if len(text) <= max_chars:
        return text
    if sampling == "prefix":
        return text[:max_chars].rstrip()

    markers = (
        "[Opening excerpt]\n",
        "\n\n[Middle excerpt]\n",
        "\n\n[Closing excerpt]\n",
    )
    available = max_chars - sum(len(marker) for marker in markers)
    opening_size = int(available * 0.4)
    middle_size = int(available * 0.3)
    closing_size = available - opening_size - middle_size
    midpoint = len(text) // 2
    middle_start = min(
        max(opening_size, midpoint - middle_size // 2),
        len(text) - closing_size - middle_size,
    )

    opening = text[:opening_size].rstrip()
    middle = text[middle_start : middle_start + middle_size].strip()
    closing = text[-closing_size:].lstrip()
    return (
        markers[0]
        + opening
        + markers[1]
        + middle
        + markers[2]
        + closing
    )
