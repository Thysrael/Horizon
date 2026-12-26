"""Convert feedparser HTML fields to text without decoding plain text twice."""

import re

from bs4 import BeautifulSoup


def feed_text(value: object, media_type: object) -> str:
    if not isinstance(value, str):
        return ""
    media_type = str(media_type).partition(";")[0].strip().lower()
    if media_type not in {"text/html", "html", "xhtml", "application/xhtml+xml"}:
        return value
    if "<" not in value and "&" not in value:
        return value

    # html.parser drops the ampersand when a value ends with one like "R&D".
    value = re.sub(r"&(?=[A-Za-z]+\Z)", "&amp;", value)
    soup = BeautifulSoup(value, "html.parser")
    # Keep inline formatting adjacent, but separate paragraphs and list items.
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for cell in soup.find_all(["td", "th"]):
        cell.append(" ")
    blocks = ["p", "div", "li", "pre", "blockquote", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]
    for block in soup.find_all(blocks):
        block.insert(0, "\n")
        block.append("\n")
    return soup.get_text().replace("\xa0", " ").strip("\r\n")


def feed_field(entry: dict, field: str) -> str:
    detail = entry.get(f"{field}_detail")
    media_type = detail.get("type") if isinstance(detail, dict) else None
    return feed_text(entry.get(field), media_type)
