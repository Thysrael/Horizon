"""Daily summary generation — pure programmatic rendering."""

import html
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional

from .localization import (  # noqa: F401  (LABELS re-exported)
    LABELS, block_lead, get_labels, isolate, isolate_ltr, normalize_language,
)
from .markdown_utils import MARKDOWN_BACKSLASH_RE
from ..common.links import encode_digest_url, http_link
from ..models import ContentItem, locale_key
from ..processing.content import github_stargazers


_CJK = r"[\u4e00-\u9fff\u3400-\u4dbf]"
_ASCII = r"[A-Za-z0-9]"
_XML_INVALID = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()<>#!|])")
_MARKDOWN_BLOCK_START = re.compile(r"(?m)^( {0,3})(>|[-+] )")
# A backslash before a digit is not an escape, so escape the dot instead.
_MARKDOWN_ORDERED_START = re.compile(r"(?m)^( {0,3}\d+)(\. )")
# What could end a code span or read as a link or HTML, and controls (other than whitespace)
# or invisible marks that would reorder, spoof or blank a tag. The joiners U+200C/U+200D stay:
# Persian words and emoji need them.
_INVISIBLE_MARKS = (
    "\u00ad\u061c\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2066\u2067\u2068\u2069\ufeff"
)
_CODE_SPAN_UNSAFE = str.maketrans({
    "`": None, "[": None, "]": None, "<": "‹", ">": "›",
    **dict.fromkeys(_INVISIBLE_MARKS),
    **dict.fromkeys(c for c in map(chr, range(0xA0)) if unicodedata.category(c) == "Cc" and not c.isspace()),
})


def _xml_text(value: object) -> str:
    return _XML_INVALID.sub(lambda match: " " if match[0].isspace() else "", str(value))


def _escape_markdown(value: object) -> str:
    """Render untrusted text literally while retaining its readable content."""
    # Leave quotes alone: this text never goes into an HTML attribute, and
    # escaping "#" below would turn "&#x27;" into a visible "&\#x27;".
    escaped = html.escape(_xml_text(value), quote=False)
    escaped = _MARKDOWN_SPECIAL.sub(r"\\\1", escaped)
    escaped = _MARKDOWN_BLOCK_START.sub(r"\1\\\2", escaped)
    return _MARKDOWN_ORDERED_START.sub(r"\1\\\2", escaped)


def _single_line_title(value: str) -> str:
    """Keep display titles on a single Markdown heading or list line."""
    return " ".join(line.strip() for line in value.splitlines() if line.strip())


def _markdown_text(value: object, language: str) -> str:
    """Escape literal text before isolating its direction in an RTL digest."""
    return isolate_ltr(_escape_markdown(value), language)


def _code_span(value: object) -> str:
    """Text for a Markdown code span, where backslashes and entities would show literally.

    Decode the ones a model wrote, and drop what could end the span or read as a link or
    HTML, until nothing changes: the email renderer decodes code spans again, and a stable
    tag reads the same there as on GitHub Pages.
    """
    text = _xml_text(value)
    while True:
        cleaned = html.unescape(MARKDOWN_BACKSLASH_RE.sub(r"\1", text)).translate(_CODE_SPAN_UNSAFE)
        if cleaned == text:
            return " ".join(text.split())
        text = cleaned


def _safe_url(value: object) -> Optional[str]:
    """Return an HTML/Markdown-safe HTTP(S) URL, or None for unsafe URLs."""
    raw = http_link(value)
    return html.escape(encode_digest_url(raw), quote=True) if raw else None


def _pangu(text: str) -> str:
    """Insert a space between CJK and ASCII letters/digits (Pangu spacing)."""
    text = re.sub(rf"({_CJK})({_ASCII})", r"\1 \2", text)
    text = re.sub(rf"({_ASCII})({_CJK})", r"\1 \2", text)
    return text


@dataclass(frozen=True)
class SummaryItemView:
    item: ContentItem
    index: int
    global_index: int
    group_count: int
    title: str
    score: float | str
    anchor_id: str


@dataclass(frozen=True)
class SummaryGroupView:
    profile_id: str
    name: str
    items: List[SummaryItemView]


@dataclass(frozen=True)
class DailySummaryView:
    groups: List[SummaryGroupView]
    item_count: int


class DailySummarizer:
    """Generates daily Markdown summaries from pre-analyzed content items."""

    def __init__(
        self,
        profile_names: Optional[Dict[str, Dict[str, str]]] = None,
        profile_order: Optional[List[str]] = None,
    ):
        self.profile_names = {
            profile: {locale_key(tag): name for tag, name in names.items()}
            for profile, names in (profile_names or {}).items()
        }
        self.profile_order = profile_order or []

    @staticmethod
    def _profile_id(item: ContentItem) -> str:
        if item.processing:
            return item.processing.classification.profile
        return item.profile if isinstance(item.profile, str) else "unclassified"

    def profile_name(self, profile_id: str, language: str) -> str:
        names = self.profile_names.get(profile_id, {})
        return names.get(
            locale_key(language),
            names.get(
                "default",
                profile_id.replace("-", " ").replace("_", " ").title(),
            ),
        )

    def build_view(
        self,
        items: List[ContentItem],
        language: str,
    ) -> DailySummaryView:
        grouped_items: Dict[str, List[ContentItem]] = {}
        for item in items:
            grouped_items.setdefault(self._profile_id(item), []).append(item)

        ordered_groups = list(grouped_items.items())
        if self.profile_order:
            order = {
                profile_id: index
                for index, profile_id in enumerate(self.profile_order)
            }
            ordered_groups = sorted(
                ordered_groups,
                key=lambda group: order.get(group[0], len(order)),
            )

        groups = []
        global_index = 1
        for profile_id, profile_items in ordered_groups:
            view_items = []
            for index, item in enumerate(profile_items, start=1):
                artifact = (
                    item.processing.artifacts.get(language)
                    if item.processing
                    else None
                )
                analysis = item.processing.analysis if item.processing else None
                view_items.append(
                    SummaryItemView(
                        item=item,
                        index=index,
                        global_index=global_index,
                        group_count=len(profile_items),
                        title=normalize_language(
                            _single_line_title(artifact.title if artifact else item.title), language
                        ),
                        score=(
                            analysis.score
                            if analysis and analysis.score is not None
                            else "?"
                        ),
                        anchor_id=self._item_anchor(profile_id, index),
                    )
                )
                global_index += 1
            groups.append(
                SummaryGroupView(
                    profile_id=profile_id,
                    name=normalize_language(
                        self.profile_name(profile_id, language), language
                    ),
                    items=view_items,
                )
            )
        return DailySummaryView(groups=groups, item_count=len(items))

    @staticmethod
    def _item_anchor(profile_id: str, index: int) -> str:
        safe_profile_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", profile_id).strip("-")
        return f"item-{safe_profile_id or 'unclassified'}-{index}"

    async def generate_summary(
        self,
        items: List[ContentItem],
        date: str,
        total_fetched: int,
        language: str = "en",
    ) -> str:
        """Generate daily summary in Markdown format.

        Items are rendered in score-descending order (already sorted by orchestrator).

        Args:
            items: High-scoring content items (already enriched)
            date: Date string (YYYY-MM-DD)
            total_fetched: Total number of items fetched before filtering
            language: Language tag for the localized output

        Returns:
            str: Markdown formatted summary
        """
        labels = get_labels(language)

        if not items:
            return self._generate_empty_summary(date, total_fetched, labels)

        header = (
            f"# {labels['header']} - {date}\n\n"
            f"> {labels['selected_items'].format(total=total_fetched, selected=len(items))}\n\n"
            "---\n\n"
        )

        toc_sections = []
        body_sections = []
        view = self.build_view(items, language)
        for group in view.groups:
            profile_name = _markdown_text(group.name, language)
            if language == "zh":
                profile_name = _pangu(profile_name)
            toc_entries = [f"**{profile_name}**"]
            for view_item in group.items:
                title = _markdown_text(view_item.title, language)
                if language == "zh":
                    title = _pangu(title)
                toc_entries.append(
                    f"{view_item.index}. [{title}](#{view_item.anchor_id}) "
                    f"\u2b50\ufe0f {view_item.score}/10"
                )
            toc_sections.append("\n".join(toc_entries))
            body_sections.append(f"## {profile_name}\n\n")
            body_sections.extend(
                self._format_item(
                    view_item.item,
                    labels,
                    language,
                    view_item.index,
                    heading_level=3,
                    anchor_id=view_item.anchor_id,
                    title_override=view_item.title,
                    score_override=view_item.score,
                )
                for view_item in group.items
            )

        toc = "\n\n".join(toc_sections) + "\n\n---\n\n"
        return normalize_language(header + toc + "".join(body_sections), language)

    def generate_webhook_overview(
        self,
        items: List[ContentItem],
        date: str,
        total_fetched: int,
        language: str = "en",
    ) -> str:
        """Generate a compact overview for multi-message webhook delivery."""
        labels = get_labels(language)
        if not items:
            return self._generate_empty_summary(date, total_fetched, labels)

        header = (
            f"# {labels['header']} - {date}\n\n"
            f"> {labels['overview_selected'].format(selected=len(items), total=total_fetched)}\n\n"
            f"{labels['overview_details']}\n\n"
        )

        sections = []
        view = self.build_view(items, language)
        for group in view.groups:
            profile_name = _markdown_text(group.name, language)
            if language == "zh":
                profile_name = _pangu(profile_name)
            entries = [f"**{profile_name}**"]
            for view_item in group.items:
                title = _markdown_text(view_item.title, language)
                if language == "zh":
                    title = _pangu(title)
                url = _safe_url(view_item.item.url)
                title_link = f"[{title}]({url})" if url else title
                entries.append(
                    f"{view_item.index}. {title_link} "
                    f"\u2b50\ufe0f {view_item.score}/10"
                )
            sections.append("\n".join(entries))

        return normalize_language(header + "\n\n".join(sections), language)

    def generate_webhook_item(
        self,
        item: ContentItem,
        language: str,
        index: int,
        total: int,
        *,
        title: Optional[str] = None,
        score: float | str | None = None,
    ) -> str:
        """Generate one item message for multi-message webhook delivery."""
        labels = get_labels(language)
        prefix = labels["item_position"].format(index=index, total=total)
        return normalize_language(
            prefix
            + "\n\n"
            + self._format_item(
                item,
                labels,
                language,
                index,
                title_override=title,
                score_override=score,
            ).rstrip("-\n "),
            language,
        )

    def _format_item(
        self,
        item: ContentItem,
        labels: dict,
        language: str,
        index: int,
        *,
        heading_level: int = 2,
        anchor_id: Optional[str] = None,
        title_override: Optional[str] = None,
        score_override: float | str | None = None,
    ) -> str:
        """Format a single ContentItem into Markdown."""
        artifact = item.processing.artifacts.get(language) if item.processing else None
        analysis = item.processing.analysis if item.processing else None
        title = _markdown_text(
            _single_line_title(title_override or (artifact.title if artifact else item.title)),
            language,
        )
        raw_url = str(item.url)
        url = _safe_url(raw_url)
        score = (
            score_override
            if score_override is not None
            else analysis.score
            if analysis and analysis.score is not None
            else "?"
        )
        meta = item.metadata

        summary = _markdown_text(analysis.summary, language) if not artifact and analysis else ""
        primary_block = (
            next((block for block in artifact.blocks if block.primary), None)
            if artifact
            else None
        )
        primary_content = _markdown_text(primary_block.content, language) if primary_block else ""

        if language == "zh":
            title = _pangu(title)
            summary = _pangu(summary)
            primary_content = _pangu(primary_content)

        # Source line with parts joined by " · ", link appended at end
        source_type = item.source_type.value
        source_parts = [_escape_markdown(source_type)]
        if meta.get("subreddit"):
            source_parts.append(_markdown_text(f"r/{meta['subreddit']}", language))
        # Names are isolated one by one: horizon.js finds the source line by its first word.
        name = meta.get("feed_name") or item.author or "unknown"
        names = github_stargazers(item)
        if len(names) <= 1 or meta.get("event_type") != "WatchEvent" or name not in names:
            source_parts.append(_markdown_text(name, language))
        if len(names) > 1:
            source_parts.append(_markdown_text("⭐ " + ", ".join(names), language))
        if item.published_at:
            source_parts.append(labels["published_at"].format(dt=item.published_at))
        source_line = " \u00b7 ".join(source_parts)  # ·

        discussion_url = meta.get("discussion_url")
        if discussion_url:
            safe_discussion_url = _safe_url(discussion_url)
            if safe_discussion_url and str(discussion_url) != raw_url:
                source_line += f' · [{labels["discussion"]}]({safe_discussion_url})'

        title_link = f"[{title}]({url})" if url else title

        lines = [
            f'<a id="{anchor_id or f"item-{index}"}"></a>',
            f"{'#' * heading_level} {title_link} \u2b50\ufe0f {score}/10",  # ⭐️
        ]
        if summary.strip():
            lines.extend(["", summary])
        if primary_content.strip():
            lines.extend(["", primary_content])
        lines.extend(["", source_line])

        if artifact:
            for block in artifact.blocks:
                if block.primary:
                    continue
                block_title = _escape_markdown(block.title)
                block_content = _markdown_text(block.content, language)
                if language == "zh":
                    block_title = _pangu(block_title)
                    block_content = _pangu(block_content)
                lines.extend(["", f"{block_lead(block_title, language)} {block_content}"])

        sources = artifact.sources if artifact else []
        if sources:
            reference_items = []
            listed_urls = set()  # separate searches for two blocks can return the same page
            for source in sources:
                reference_title = isolate_ltr(html.escape(_xml_text(source.title), quote=True), language)
                reference_url = _safe_url(source.url)
                if reference_url in listed_urls:
                    continue
                if reference_url:
                    listed_urls.add(reference_url)
                    reference_items.append(f'<li><a href="{reference_url}">{reference_title}</a></li>\n')
                else:
                    reference_items.append(f"<li>{reference_title}</li>\n")
            items_html = "".join(reference_items)
            lines += [
                "",
                f'<details><summary>{labels["references"]}</summary>\n<ul>\n{items_html}\n</ul>\n</details>',
            ]

        tags = [tag for tag in map(_code_span, analysis.tags) if tag] if analysis else []
        if tags:
            tags_str = labels["tag_separator"].join([isolate(f"`#{tag}`", language) for tag in tags])
            lines.append("")
            lines.append(f"**{labels['tags']}**: {tags_str}")

        lines.append("")
        lines.append("---")

        return "\n".join(lines) + "\n\n"

    def _generate_empty_summary(self, date: str, total_fetched: int, labels: dict) -> str:
        """Generate summary when no high-scoring items were found."""
        return (
            f"# {labels['header']} - {date}\n\n"
            f"> {labels['empty_analyzed'].format(total=total_fetched)}\n\n"
            + labels["empty_body"]
        )
