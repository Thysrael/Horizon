"""Deterministic normalization for localized AI output."""

from opencc import OpenCC


_TRADITIONAL_TO_SIMPLIFIED = OpenCC("t2s")


def normalize_language(text: str, language: str) -> str:
    """Normalize generated text to the script implied by its language tag."""
    if language.lower() == "zh":
        return _TRADITIONAL_TO_SIMPLIFIED.convert(text)
    return text


# Fixed UI strings per language tag. Unknown tags fall back to English;
# only AI-generated content follows arbitrary language tags.
LABELS = {
    "en": {
        "header": "Horizon Daily",
        "source": "Source",
        "background": "Background",
        "discussion": "Discussion",
        "references": "References",
        "tags": "Tags",
        "selected_items": "From {total} items, {selected} important content pieces were selected",
        "overview_selected": "Selected {selected} important items from {total} fetched items.",
        "overview_details": "Details will be sent item by item so you can read only the topics you care about.",
        "item_position": "Item {index}/{total}",
        "published_at": "{dt:%b} {dt.day}, {dt:%H:%M}",
        "collapsible_empty": "Analyzed {total} items, but none met the importance threshold.",
        "collapsible_details": "Expand the panels below to read the full briefing inside Feishu/Lark.",
        "title_daily": "Horizon {date} Daily",
        "title_overview": "Horizon {date} Overview",
        "title_collapsible": "Horizon {date} Collapsible Daily",
        "wechat_budget_footer": "Reply to the bot to renew the WeChat reply budget.",
        "wechat_test_message": "# Horizon WeChat test\n\nThis is a test message.",
        "empty_analyzed": "Analyzed {total} items, but none met the importance threshold.",
        "empty_body": (
            "No significant developments today. This might indicate:\n"
            "- A quiet day in your tracked sources\n"
            "- The AI score threshold is too high\n"
            "- Your information sources need expansion\n\n"
            "Consider:\n"
            "1. Lowering the configured profile threshold\n"
            "2. Adding more diverse information sources\n"
            "3. Checking if the AI model is working correctly\n"
        ),
    },
    "zh": {
        "header": "Horizon 每日速递",
        "source": "来源",
        "background": "背景",
        "discussion": "社区讨论",
        "references": "参考链接",
        "tags": "标签",
        "selected_items": "从 {total} 条内容中筛选出 {selected} 条重要资讯。",
        "overview_selected": "从 {total} 条内容中筛选出 {selected} 条重要资讯。",
        "overview_details": "下面会按内容逐条发送详情，你可以只看感兴趣的标题。",
        "item_position": "第 {index}/{total} 条",
        "published_at": "{dt.month}月{dt.day}日 {dt:%H:%M}",
        "collapsible_empty": "已分析 {total} 条内容，暂无达到重要性阈值的资讯。",
        "collapsible_details": "点击下方新闻面板即可在飞书内展开阅读全文。",
        "title_daily": "Horizon {date} 日报",
        "title_overview": "Horizon {date} 总览",
        "title_collapsible": "Horizon {date} 折叠日报",
        "wechat_budget_footer": "回复任意消息，以补充微信推送额度。",
        "wechat_test_message": "# Horizon 微信推送测试\n\n这是一条测试消息。",
        "empty_analyzed": "已分析 {total} 条内容，但没有达到重要性阈值的条目。",
        "empty_body": (
            "今日暂无重要动态，可能原因：\n"
            "- 今天关注的信息源较平静\n"
            "- AI 评分阈值设置过高\n"
            "- 信息源种类有待扩充\n\n"
            "建议：\n"
            "1. 降低当前 Profile 的过滤阈值\n"
            "2. 添加更多多样化的信息源\n"
            "3. 检查 AI 模型是否正常工作\n"
        ),
    },
    "ru": {
        "header": "Ежедневный дайджест Horizon",
        "source": "Источник",
        "background": "Контекст",
        "discussion": "Обсуждение",
        "references": "Ссылки",
        "tags": "Теги",
        "selected_items": "Отобрано {selected} из {total} материалов.",
        "overview_selected": "Отобрано {selected} из {total} материалов.",
        "overview_details": "Подробности будут отправлены отдельными сообщениями.",
        "item_position": "Материал {index}/{total}",
        "published_at": "{dt:%d.%m.%Y %H:%M}",
        "collapsible_empty": "Среди проанализированных материалов ({total}) ни один не достиг порога значимости.",
        "collapsible_details": "Разверните панели ниже, чтобы прочитать полный обзор в Feishu/Lark.",
        "title_daily": "Horizon {date}: ежедневный дайджест",
        "title_overview": "Horizon {date}: обзор",
        "title_collapsible": "Horizon {date}: дайджест с панелями",
        "wechat_budget_footer": "Ответьте боту любым сообщением, чтобы продлить лимит ответов WeChat.",
        "wechat_test_message": "# Тест WeChat Horizon\n\nЭто тестовое сообщение.",
        "empty_analyzed": "Среди проанализированных материалов ({total}) ни один не достиг порога значимости.",
        "empty_body": (
            "Сегодня нет важных новостей. Возможно, в источниках мало новых материалов "
            "или задан слишком высокий порог значимости.\n\n"
            "1. Снизьте порог значимости в настройках профиля.\n"
            "2. Добавьте другие источники.\n"
            "3. Проверьте, работает ли модель.\n"
        ),
    },
}


def get_labels(language: str) -> dict[str, str]:
    """Return UI labels for a language tag, falling back to English."""
    return LABELS.get(language.lower(), LABELS["en"])
