"""Extract readable text from HTML fragments without decoding plain text."""

from bs4 import BeautifulSoup, NavigableString

_BLOCKS = ("p", "div", "li", "pre", "blockquote", "tr", "h1", "h2", "h3", "h4", "h5", "h6")


def html_to_text(
    value: str, *, expand_shortened_links: bool = False, separate_feed_details: bool = False
) -> str:
    """Preserve inline text, paragraph boundaries and indentation in code blocks."""
    if "<" not in value and "&" not in value:
        return value

    soup = BeautifulSoup(value, "lxml")
    for tag in soup.find_all(("script", "style")):
        tag.decompose()
    if expand_shortened_links and "..." in value:
        for link in soup.find_all("a", href=True):
            label = link.get_text()
            if (
                label.startswith(("https://", "http://"))
                and label.endswith("...")
                and link["href"].startswith(label[:-3])
            ):
                link.string = link["href"]
    if separate_feed_details:
        # Atom summaries can put several consecutive values under one term.
        # Only separate touching elements, preserving existing whitespace.
        for detail in soup.find_all(("dt", "dd")):
            if getattr(detail.previous_sibling, "name", None) in ("dt", "dd"):
                detail.insert_before("\n")
    for block in soup.find_all(_BLOCKS):
        previous = block.previous_sibling
        # Ignore formatting whitespace between blocks, never inside preformatted text.
        if (
            isinstance(previous, NavigableString)
            and previous.isspace()
            and getattr(previous.previous_sibling, "name", None) in _BLOCKS
            and block.find_parent("pre") is None
        ):
            previous.extract()
        elif previous is not None and previous.name not in _BLOCKS:
            # Hacker News often starts with bare text followed by a <p>.
            block.insert_before("\n\n")
        block.append("\n\n")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for cell in soup.find_all(["td", "th"]):
        cell.append(" ")
    return soup.get_text().replace("\xa0", " ").strip("\r\n")


def feed_text(value: object, media_type: object) -> str:
    if not isinstance(value, str):
        return ""
    media_type = str(media_type).partition(";")[0].strip().lower()
    if media_type in {"text/html", "html", "xhtml", "application/xhtml+xml"}:
        return html_to_text(value, separate_feed_details=True)
    return value


def feed_field(entry: dict, field: str) -> str:
    detail = entry.get(f"{field}_detail")
    if detail is None:
        # feedparser copies content into a missing summary without its type.
        value, content = entry.get(field), entry.get("content")
        parts = content if isinstance(content, (list, tuple)) else []
        detail = next((part for part in parts if isinstance(part, dict) and part.get("value") == value), None)
    media_type = detail.get("type") if isinstance(detail, dict) else None
    return feed_text(entry.get(field), media_type)
