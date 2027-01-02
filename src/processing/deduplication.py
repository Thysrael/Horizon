"""Cross-source URL matching and merging of AI-identified topic groups."""

from collections import defaultdict
from collections.abc import Callable
from copy import deepcopy
import re
from urllib.parse import unquote_plus, urlsplit

from rich.markup import escape

from ..common.links import query_without_tracking
from ..models import ContentItem, profile_route_key
from ..scrapers.base import URL_IS_FALLBACK_KEY
from .content import comment_identity, github_stargazers
from .filtering import score_of


# arXiv uses YYMM.number for modern papers and archive/YYMMNNN for older ones.
_ARXIV_ID = r"(?:[0-9]{4}\.[0-9]{4,5}|[a-z][a-z-]*/[0-9]{7})(?:v[1-9][0-9]*)?"
_ARXIV_PDF = re.compile(rf"/pdf/({_ARXIV_ID})(?:\.pdf)?")
_ARXIV_HTML = re.compile(rf"/html/({_ARXIV_ID})")
_TWITTER_HOSTS = {
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
    "x.com",
    "www.x.com",
    "mobile.x.com",
}
_TWITTER_STATUS = re.compile(r"/[A-Za-z0-9_]{1,15}/status/[0-9]+")
_TWITTER_STATUS_TRACKING = {"s", "t"}
_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
_YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def _twitter_status_query(query: str) -> str:
    """Drop X/Twitter share tracking parameters on status links, keeping others in order."""
    if not query:
        return ""
    return "&".join(
        part
        for part in query.split("&")
        if unquote_plus(part.partition("=")[0]).lower() not in _TWITTER_STATUS_TRACKING
    )


def _youtube_watch_query(host: str, path: str, query: str) -> str | None:
    """The query of the watch page for a link to one YouTube video, or None for other links."""
    parts = query.split("&")
    ids = [part[2:] for part in parts if part.startswith("v=")]
    if host == "youtu.be":
        ids.append(path[1:])
    elif host in _YOUTUBE_HOSTS and path.startswith(("/shorts/", "/live/")):
        # Not /embed/: "videoseries" and "live_stream" there look like IDs.
        ids.append(path.split("/", 2)[2])
    elif host not in _YOUTUBE_HOSTS or path != "/watch":
        return None
    if len(ids) != 1 or not _YOUTUBE_ID.fullmatch(ids[0]):
        return None
    # A start time is ignored like a fragment. A playlist is kept, since the link can be about all of it.
    return "&".join([f"v={ids[0]}", *(part for part in parts if part and not part.startswith(("v=", "t=")))])


def deduplication_url_key(url: str) -> tuple[str, str, str, str, int | None, str, str]:
    """Ignore fragments and tracking, preserving other query parts in order."""
    parsed = urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if (scheme, port) in {("http", 80), ("https", 443)}:
        port = None

    path = parsed.path.rstrip("/") or "/"
    query = query_without_tracking(parsed)
    # The Apify and Playwright scrapers, mobile shares, and feeds can link the same post differently.
    if host in _TWITTER_HOSTS and port is None and _TWITTER_STATUS.fullmatch(path):
        host = "x.com"
        path = path.lower()
        query = _twitter_status_query(query)
    elif host == "arxiv.org" and port is None:
        paper = _ARXIV_PDF.fullmatch(path) or _ARXIV_HTML.fullmatch(path)
        if paper:
            # Preserve explicit versions: an unversioned link follows the latest revision.
            path = f"/abs/{paper[1]}"
    elif port is None and (watch_query := _youtube_watch_query(host, path, query)):
        host, path, query = "youtube.com", "/watch", watch_query

    return (
        scheme,
        parsed.username or "",
        parsed.password or "",
        host,
        port,
        path,
        query,
    )


def merge_content(primary: ContentItem, dup: ContentItem) -> None:
    """Append distinct source text and typed comments to their respective fields."""
    main = (primary.content or "").strip()
    dup_main = (dup.content or "").strip()
    if dup_main and dup_main not in main:
        header = f"--- From {dup.source_type.value} ---"
        main = f"{main}\n\n{header}\n{dup_main}" if main else f"{header}\n{dup_main}"
    primary.content = main or None

    seen = {comment_identity(comment) for comment in primary.comments}
    for comment in dup.comments:
        identity = comment_identity(comment)
        if identity not in seen:
            seen.add(identity)
            primary.comments.append(comment.model_copy(deep=True))


def merge_cross_source_duplicates(items: list[ContentItem]) -> list[ContentItem]:
    """Group by URL and requested profile route, leaving the inputs untouched."""
    url_groups: dict[tuple[object, ...], list[ContentItem]] = defaultdict(list)
    for position, item in enumerate(items):
        if item.metadata.get(URL_IS_FALLBACK_KEY):
            # A stand-in URL (e.g. a feed URL) does not identify the entry.
            url_groups[("fallback-url", position)].append(item)
            continue
        url_groups[(deduplication_url_key(str(item.url)), profile_route_key(item.profile))].append(item)

    merged = []
    for group in url_groups.values():
        if len(group) == 1:
            merged.append(group[0].model_copy(deep=True))
            continue

        # Pick the winner before copying. Only retained metadata and comments
        # from other sources need to be isolated from the input objects.
        primary_idx = max(
            range(len(group)),
            key=lambda i: len(group[i].content or "")
            + sum(len(comment.text) for comment in group[i].comments),
        )
        primary = group[primary_idx].model_copy(deep=True)
        for idx, item in enumerate(group):
            if idx == primary_idx:
                continue
            for key, value in item.metadata.items():
                # A score on one platform says nothing about votes on another.
                if key == "score" and item.source_type != primary.source_type:
                    continue
                if primary.metadata.get(key) is None:
                    primary.metadata[key] = deepcopy(value)
            merge_content(primary, item)

        if names := github_stargazers(*group):
            primary.metadata["github_starred_by"] = names
        primary.metadata["merged_sources"] = list(
            dict.fromkeys(item.source_type.value for item in group)
        )
        merged.append(primary)

    return merged


def format_topic_items(items: list[ContentItem]) -> str:
    """Number prompt entries in the order used to interpret the AI response."""
    lines = []
    for i, item in enumerate(items):
        analysis = item.processing.analysis if item.processing else None
        tags = ", ".join(analysis.tags) if analysis and analysis.tags else "—"
        summary = analysis.summary if analysis else "—"
        lines.append(f"[{i}] {item.title}\n    Tags: {tags}\n    Summary: {summary}")
    return "\n\n".join(lines)


def _topic_clusters(groups: object, size: int) -> list[list[int]]:
    """Discard invalid indices and join overlapping groups transitively."""
    if not isinstance(groups, list):
        return []
    parent = list(range(size))

    def find(idx: int) -> int:
        while parent[idx] != idx:
            parent[idx] = parent[parent[idx]]
            idx = parent[idx]
        return idx

    grouped: set[int] = set()
    for group in groups:
        if not isinstance(group, list):
            continue
        members = sorted({
            idx
            for idx in group
            if isinstance(idx, int) and not isinstance(idx, bool) and 0 <= idx < size
        })
        if len(members) < 2:
            continue
        grouped.update(members)
        for idx in members[1:]:
            parent[find(idx)] = find(members[0])

    clusters: dict[int, list[int]] = defaultdict(list)
    for idx in sorted(grouped):
        clusters[find(idx)].append(idx)
    return list(clusters.values())


def merge_topic_groups(
    items: list[ContentItem],
    groups: object,
    *,
    log: Callable[[str], None] | None = None,
) -> list[ContentItem]:
    """Merge into the highest-scored item in place; ties keep the earlier item."""
    dropped: set[int] = set()
    for members in _topic_clusters(groups, len(items)):
        primary_idx = max(members, key=lambda idx: score_of(items[idx], float("-inf")))
        primary = items[primary_idx]
        for dup_idx in members:
            if dup_idx == primary_idx:
                continue
            dup = items[dup_idx]
            merge_content(primary, dup)
            if log is not None:
                log(
                    f"   [dim]dedup: keep [{primary_idx}] {escape(primary.title)}[/dim]\n"
                    f"   [dim]       drop [{dup_idx}] {escape(dup.title)}[/dim]"
                )
            dropped.add(dup_idx)

    return [item for i, item in enumerate(items) if i not in dropped]
