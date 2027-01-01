"""Small, read-only BM25 search over Horizon's Markdown digests."""

import asyncio
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import html
import logging
import math
from pathlib import Path
import re
from typing import Any
import unicodedata
from urllib.parse import urldefrag

from ..ai.localization import LABELS
from ..common.links import encode_digest_url
from .deduplication import deduplication_url_key

logger = logging.getLogger(__name__)

_FILENAME = re.compile(r"^horizon-(\d{4}-\d{2}-\d{2})(?:-.*)?\.md$")
# Older digests use H2 for news; Profile-grouped digests use H3.
_ITEM = re.compile(
    r"^#{2,3} \[((?:\\.|[^\\\]])+)\]\((https?://\S+)\)[^\n]*\n",
    re.MULTILINE,
)
_TAG_LABELS = "|".join(re.escape(labels["tags"]) for labels in LABELS.values())
_TAGS = re.compile(rf"^\*\*(?:{_TAG_LABELS})\*\*[:：]\s*(.*)$", re.MULTILINE)
# A source name can include a Markdown-escaped underscore, e.g. google\_news.
_SOURCE_LINE = re.compile(r"^(?:[a-z]|\\?_)+ · ")

# Search-only normalization. NFKC would also conflate technical terms like X² and X2.
_FULLWIDTH_ASCII = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
_ARABIC_VOWEL_SIGNS = re.compile("[\u064b-\u065f\u0670]")
_HEBREW_POINTS = re.compile("[\u05b0-\u05bd\u05bf\u05c1\u05c2\u05c7]")
_STOP_WORDS = set("a an and are as at be by for from in is it of on or the to was with".split())

# A word ends where the script changes: Arabic writes "and" or "to" together with the next
# word, also with a Latin name, and Japanese writes kana right behind kanji.
# Group 1 is indexed in pairs of characters: Chinese and Japanese have no spaces, and
# Korean words carry endings.
_LATIN = "0-9a-z\u00e0-\u00f6\u00f8-\u02af\u1e00-\u1eff"
_HAN = "\u3005-\u3007\u3400-\u9fff"
_KANA = "\u3041-\u30fa\u30fc-\u30ff"  # without the middle dot
_HANGUL = "\uac00-\ud7a3"
# In Devanagari and Bengali, vowel signs and viramas are part of the word.
# Python's \w excludes them. Keep punctuation such as the danda as a separator.
_INDIC_MARKS = "".join(
    chr(code) for code in range(0x0900, 0x0A00) if unicodedata.category(chr(code)).startswith("M")
)
_OTHER_WORD_CHAR = rf"[^\W_{_LATIN}{_HAN}{_KANA}{_HANGUL}]"
_WORDS = re.compile(
    rf"([{_HAN}]+|[{_KANA}]+|[{_HANGUL}]+)"
    rf"|[{_LATIN}]+(?:\.[{_LATIN}]+)*[+#]*"
    rf"|{_OTHER_WORD_CHAR}(?:{_OTHER_WORD_CHAR}|[{_INDIC_MARKS}])*"
)


def _plain_text(text: str) -> str:
    text = re.sub(r"\\([\\`*_{}\[\]<>()#+!|.-])", r"\1", text)
    return html.unescape(text).replace("`", "").strip()


def _tokenize(text: str) -> list[str]:
    """Use whole words and overlapping CJK bigrams, without a segmenter."""
    # Strip optional marks before splitting words. Fold width last: it preserves
    # character offsets, so we can still distinguish fullwidth ＩＴ from English it.
    text = unicodedata.normalize("NFC", text).casefold()
    # İ casefolds to i plus a combining dot, which would split İstanbul into i and stanbul.
    text = text.replace("i\u0307", "i")
    text = _ARABIC_VOWEL_SIGNS.sub("", text)
    text = _HEBREW_POINTS.sub("", text)
    normalized = text if text.isascii() else text.translate(_FULLWIDTH_ASCII)

    terms = []
    for match in _WORDS.finditer(normalized):
        word = match[0]
        if match[1] and len(word) > 1:
            terms.extend(word[index:index + 2] for index in range(len(word) - 1))
        elif text[match.start():match.end()] not in _STOP_WORDS:
            terms.append(word)
    return terms


def _url_key(url: str) -> object:
    # Digest links are percent-encoded by the renderer; item URLs may not be.
    encoded = encode_digest_url(url)
    try:
        return deduplication_url_key(encoded)
    except ValueError:  # An archived link can be malformed.
        return urldefrag(encoded)[0].rstrip("/")


@dataclass(frozen=True)
class HistoryEntry:
    title: str
    url: str
    summary: str
    digest_date: date
    filename: str
    terms: Counter[str]


def _read_entries(directory: Path) -> list[HistoryEntry]:
    entries = []
    for path in sorted(directory.glob("horizon-*.md")):
        filename = _FILENAME.fullmatch(path.name)
        if not filename:
            continue
        try:
            digest_date = date.fromisoformat(filename[1])
        except ValueError:
            continue
        try:
            markdown = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            logger.warning("Could not read history file %s: %s", path.name, exc)
            continue

        headings = list(_ITEM.finditer(markdown))
        for index, heading in enumerate(headings):
            end = headings[index + 1].start() if index + 1 < len(headings) else len(markdown)
            body = markdown[heading.end():end].split("\n---", 1)[0].strip()
            summary = re.split(r"\n\s*\n", body, maxsplit=1)[0]
            # Only the leading main summary is evidence. Exclude background,
            # previous history callbacks, comments, and reference lists.
            if summary.startswith(("#", "<", "*")) or _SOURCE_LINE.match(summary):
                summary = ""
            title, url = _plain_text(heading[1]), html.unescape(heading[2])
            summary = _plain_text(summary)
            tags = " ".join(_TAGS.findall(body))
            terms = Counter(_tokenize(f"{title} {title} {summary} {tags}"))
            entries.append(HistoryEntry(title, url, summary, digest_date, path.name, terms))
    return entries


def _rank(entries: list[HistoryEntry], query: str) -> list[HistoryEntry]:
    """BM25 with k1=1.5, b=0.75; dates break equal-score ties."""
    terms = set(_tokenize(query))
    if not entries or not terms:
        return []
    lengths = [sum(entry.terms.values()) for entry in entries]
    average_length = sum(lengths) / len(entries) or 1
    scores = [0.0] * len(entries)
    for term in terms:
        # Reuse the matches counted for IDF. Entries without this term add zero.
        matches = [
            (index, count)
            for index, entry in enumerate(entries)
            if (count := entry.terms.get(term))
        ]
        if not matches:
            continue
        frequency = len(matches)
        idf = math.log(1 + (len(entries) - frequency + 0.5) / (frequency + 0.5))
        for index, count in matches:
            normalization = 1.5 * (0.25 + 0.75 * lengths[index] / average_length)
            scores[index] += idf * count * 2.5 / (count + normalization)

    scored = [(score, entry) for score, entry in zip(scores, entries) if score > 0]
    scored.sort(key=lambda pair: (pair[0], pair[1].digest_date), reverse=True)
    return [entry for _, entry in scored]


class HistorySearchTool:
    name = "history_search"

    def __init__(self, summaries_dir: Path | None = None):
        self.summaries_dir = summaries_dir
        self._entries: list[HistoryEntry] | None = None
        self._load_lock = asyncio.Lock()

    @staticmethod
    def validate_arguments(arguments: dict[str, Any]) -> None:
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("history_search requires a non-empty query")
        days = arguments.get("days", 90)
        if type(days) is not int or not 1 <= days <= 365:
            raise ValueError("history_search days must be an integer from 1 to 365")

    async def execute(
        self,
        arguments: dict[str, Any],
        *,
        before: date | None = None,
        exclude_url: str = "",
    ) -> list[dict[str, str]]:
        self.validate_arguments(arguments)
        query = arguments["query"]
        days = arguments.get("days", 90)
        if self.summaries_dir is None:
            return []

        async with self._load_lock:
            if self._entries is None:
                self._entries = await asyncio.to_thread(_read_entries, self.summaries_dir)

        today = datetime.now(timezone.utc).date()
        before = min(before, today) if before else today
        since = before - timedelta(days=days)
        entries = [entry for entry in self._entries if since <= entry.digest_date < before]
        ranked = await asyncio.to_thread(_rank, entries, query)

        results = []
        seen = {_url_key(exclude_url)}
        for entry in ranked:
            key = _url_key(entry.url)
            if key in seen:
                continue
            seen.add(key)
            results.append({
                "title": f"{entry.digest_date.isoformat()} — {entry.title}",
                "url": entry.url,
                "text": (
                    f"Horizon archive: {entry.filename}. "
                    "Date is the digest date, not a verified event date.\n"
                    f"Archived summary: {entry.summary[:500] or entry.title}"
                ),
            })
            if len(results) == 3:
                break
        return results
