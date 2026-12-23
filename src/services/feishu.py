"""Feishu/Lark collapsible daily summary cards."""

from typing import Any

from ..ai.localization import get_labels
from ..ai.markdown_utils import clean_app_summary_markdown
from ..ai.summarizer import DailySummarizer
from ..models import ContentItem


def _text(value: str) -> dict[str, str]:
    return {"tag": "plain_text", "content": value}


def _markdown(content: str) -> dict[str, str]:
    return {"tag": "markdown", "content": content}


def _collapsible_panel(title: str, content: str) -> dict[str, Any]:
    return {
        "tag": "collapsible_panel",
        "expanded": False,
        "header": {
            "title": _text(title),
            "icon": {
                "tag": "standard_icon",
                "token": "down-small-ccm_outlined",
                "size": "16px 16px",
            },
            "icon_position": "right",
            "icon_expanded_angle": -180,
        },
        "border": {"color": "grey", "corner_radius": "5px"},
        "elements": [_markdown(clean_app_summary_markdown(content))],
    }


# Card for messages that are not a daily summary; placeholders are filled by
# the webhook renderer.
TEXT_CARD_TEMPLATE: dict[str, Any] = {
    "msg_type": "interactive",
    "card": {
        "schema": "2.0",
        "config": {"wide_screen_mode": True},
        "header": {"title": _text("#{message_title}"), "template": "blue"},
        "body": {"elements": [_markdown("#{summary}")]},
    },
}


def _overview(
    labels: dict[str, str], date: str, item_count: int, all_items_count: int
) -> str:
    """Summarize the selection without repeating the items listed in panels."""
    header = f"# {labels['header']} - {date}\n\n"
    if item_count == 0:
        return header + f"> {labels['collapsible_empty'].format(total=all_items_count)}"
    selected = labels["overview_selected"].format(
        selected=item_count, total=all_items_count
    )
    return header + f"> {selected}\n\n{labels['collapsible_details']}"


def build_collapsible_message(
    important_items: list[ContentItem],
    all_items_count: int,
    date: str,
    lang: str,
    summarizer: DailySummarizer,
) -> dict[str, Any]:
    """Render the webhook variables and Card JSON 2.0 body for one daily summary."""
    labels = get_labels(lang)
    title = labels["title_collapsible"].format(date=date)
    overview = _overview(labels, date, len(important_items), all_items_count)
    elements: list[dict[str, Any]] = [_markdown(overview)]

    view = summarizer.build_view(important_items, lang)
    for group in view.groups:
        elements.append(_markdown(f"## {group.name}"))
        for view_item in group.items:
            panel_title = f"{view_item.index}. {view_item.title}"
            if view_item.score != "?":
                panel_title += f" ⭐️ {view_item.score}/10"
            content = summarizer.generate_webhook_item(
                view_item.item,
                language=lang,
                index=view_item.index,
                total=view_item.group_count,
                title=view_item.title,
                score=view_item.score,
            )
            elements.append(_collapsible_panel(panel_title, content))

    card = {
        "schema": "2.0",
        "config": {"wide_screen_mode": True, "update_multi": True},
        "header": {"title": _text(title), "template": "blue"},
        "body": {"elements": elements},
    }
    return {
        "message_title": title,
        "message_kind": "collapsible",
        "summary": overview,
        "_request_body_override": {"msg_type": "interactive", "card": card},
    }
