"""Deterministic normalization for localized AI output."""

import re
import unicodedata

from opencc import OpenCC


_TRADITIONAL_TO_SIMPLIFIED = OpenCC("t2s")

# Languages written right to left: their pages and emails need ``dir="rtl"``.
_RTL_LANGUAGES = frozenset({"ar", "fa", "he", "ur"})
# Unicode isolates (left-to-right, first-strong, pop). Unlike HTML or CSS they survive
# Markdown conversion, so feeds, emails and chat messages all get them.
_LTR_ISOLATE, _AUTO_ISOLATE, _END_ISOLATE = "\u2066", "\u2068", "\u2069"
# Isolation marks already in untrusted text would close or unbalance ours.
_ISOLATE_MARKS = dict.fromkeys(range(0x2066, 0x206A))
_PARAGRAPH_BREAK = re.compile(r"(\n\s*\n)")


def is_rtl(language: str) -> bool:
    """Whether a language tag such as ``ar`` or ``ar-SA`` is written right to left."""
    return language.replace("_", "-").split("-")[0].lower() in _RTL_LANGUAGES


def isolate(text: str, language: str) -> str:
    """Give a tag its own direction inside a right-to-left digest, so its "#" stays in front."""
    if not is_rtl(language):
        return text
    return f"{_AUTO_ISOLATE}{text.translate(_ISOLATE_MARKS)}{_END_ISOLATE}"


def isolate_ltr(text: str, language: str) -> str:
    """Keep left-to-right text, such as an English source title, readable in a right-to-left digest."""
    if not is_rtl(language):
        return text
    # An isolate ends with its paragraph, so each paragraph gets its own.
    return "".join(
        f"{_LTR_ISOLATE}{part.translate(_ISOLATE_MARKS)}{_END_ISOLATE}" if _is_left_to_right(part) else part
        for part in _PARAGRAPH_BREAK.split(text)
    )


def _is_left_to_right(text: str) -> bool:
    return bool(text.strip()) and not any(unicodedata.bidirectional(char) in ("R", "AL") for char in text)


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
        "tag_separator": ", ",
        "block_title": "**「{title}」**",
        "selected_items": "From {total} items, {selected} important content pieces were selected",
        "overview_selected": "Selected {selected} important items from {total} fetched items.",
        "overview_details": "Details will be sent item by item so you can read only the topics you care about.",
        "card_digest_label": "Digest",
        "card_read_text": "Read full digest",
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
        "tag_separator": ", ",
        "block_title": "**「{title}」**",
        "selected_items": "从 {total} 条内容中筛选出 {selected} 条重要资讯。",
        "overview_selected": "从 {total} 条内容中筛选出 {selected} 条重要资讯。",
        "overview_details": "下面会按内容逐条发送详情，你可以只看感兴趣的标题。",
        "card_digest_label": "完整日报",
        "card_read_text": "阅读全文",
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
        "tag_separator": ", ",
        "block_title": "**「{title}」**",
        "selected_items": "Отобрано {selected} из {total} материалов.",
        "overview_selected": "Отобрано {selected} из {total} материалов.",
        "overview_details": "Подробности будут отправлены отдельными сообщениями.",
        "card_digest_label": "Дайджест",
        "card_read_text": "Читать полностью",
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
    "ar": {
        "header": "نشرة Horizon اليومية",
        "source": "المصدر",
        "background": "الخلفية",
        "discussion": "النقاش",
        "references": "المراجع",
        "tags": "الوسوم",
        "tag_separator": "، ",
        "block_title": "**{title}:**",
        "selected_items": "المواد المهمة المختارة: {selected} من أصل {total}.",
        "overview_selected": "المواد المهمة المختارة: {selected} من أصل {total}.",
        "overview_details": "تصلك التفاصيل مادةً مادةً، لتقرأ ما يهمك فقط.",
        "card_digest_label": "النشرة",
        "card_read_text": "اقرأ النشرة كاملة",
        "item_position": "المادة {index} من {total}",
        "published_at": "{dt:%d/%m/%Y %H:%M}",
        "collapsible_empty": "عدد المواد المحلَّلة: {total}، ولم تبلغ أيٌّ منها حدّ الأهمية.",
        "collapsible_details": "افتح اللوحات أدناه لقراءة النشرة كاملة داخل Feishu/Lark.",
        "title_daily": "نشرة Horizon اليومية {date}",
        "title_overview": "ملخص Horizon {date}",
        "title_collapsible": "نشرة Horizon القابلة للطي {date}",
        "wechat_budget_footer": "أرسل ردًّا إلى الروبوت لتجديد حصة الردود في WeChat.",
        "wechat_test_message": "# اختبار Horizon عبر WeChat\n\nهذه رسالة اختبار.",
        "empty_analyzed": "عدد المواد المحلَّلة: {total}، ولم تبلغ أيٌّ منها حدّ الأهمية.",
        "empty_body": (
            "لا توجد تطورات مهمة اليوم. قد يدل ذلك على:\n\n"
            "- يوم هادئ في المصادر التي تتابعها\n"
            "- حدّ تقييم أعلى من اللازم\n"
            "- حاجة مصادرك إلى التوسيع\n\n"
            "يمكنك:\n\n"
            "1. خفض حدّ الأهمية المضبوط في ملف المعالجة (profile)\n"
            "2. إضافة مصادر أكثر تنوعًا\n"
            "3. التحقق من أن نموذج الذكاء الاصطناعي يعمل كما ينبغي\n"
        ),
        },
    "fr": {
        "header": "Briefing quotidien Horizon",
        "source": "Source",
        "background": "Contexte",
        "discussion": "Discussion",
        "references": "Références",
        "tags": "Étiquettes",
        "tag_separator": ", ",
        "block_title": "**「{title}」**",
        "selected_items": "Contenus importants sélectionnés : {selected} sur {total} éléments.",
        "overview_selected": "Éléments importants sélectionnés : {selected} sur {total} éléments récupérés.",
        "overview_details": "Les détails vous seront envoyés élément par élément, afin que vous puissiez ne lire que les sujets qui vous intéressent.",
        "card_digest_label": "Briefing",
        "card_read_text": "Lire le briefing complet",
        "item_position": "Élément {index}/{total}",
        "published_at": "{dt:%d/%m/%Y %H:%M}",
        "collapsible_empty": "{total} éléments analysés, mais aucun n'a atteint le seuil d'importance.",
        "collapsible_details": "Dépliez les panneaux ci-dessous pour lire le briefing complet dans Feishu/Lark.",
        "title_daily": "Briefing quotidien Horizon {date}",
        "title_overview": "Horizon {date} : aperçu",
        "title_collapsible": "Briefing Horizon {date} à panneaux dépliables",
        "wechat_budget_footer": "Répondez au robot pour renouveler le quota de réponses WeChat.",
        "wechat_test_message": "# Test WeChat Horizon\n\nCeci est un message de test.",
        "empty_analyzed": "{total} éléments analysés, mais aucun n'a atteint le seuil d'importance.",
        "empty_body": (
            "Aucune évolution importante aujourd'hui. Cela peut indiquer :\n"
            "- Une journée calme dans les sources que vous suivez\n"
            "- Le seuil de score de l'IA est trop élevé\n"
            "- Vos sources d'information ont besoin d'être élargies\n\n"
            "Envisagez de :\n"
            "1. Abaisser le seuil configuré pour le profil\n"
            "2. Ajouter des sources d'information plus variées\n"
            "3. Vérifier que le modèle d'IA fonctionne correctement\n"
        ),
    },
    "de": {
        "header": "Horizon Tagesbriefing",
        "source": "Quelle",
        "background": "Hintergrund",
        "discussion": "Diskussion",
        "references": "Verweise",
        "tags": "Schlagwörter",
        "tag_separator": ", ",
        "block_title": "**「{title}」**",
        "selected_items": "Von {total} Beiträgen wurden {selected} wichtige Inhalte ausgewählt.",
        "overview_selected": "Aus {total} abgerufenen Beiträgen wurden {selected} wichtige ausgewählt.",
        "overview_details": "Die Details werden Beitrag für Beitrag gesendet, damit Sie nur die Themen lesen, die Sie interessieren.",
        "card_digest_label": "Zusammenfassung",
        "card_read_text": "Vollständige Zusammenfassung lesen",
        "item_position": "Beitrag {index}/{total}",
        "published_at": "{dt:%d.%m.%Y %H:%M}",
        "collapsible_empty": "{total} Beiträge analysiert, aber keiner erreichte den Schwellenwert für Wichtigkeit.",
        "collapsible_details": "Klappen Sie die Bereiche unten auf, um das vollständige Briefing in Feishu/Lark zu lesen.",
        "title_daily": "Horizon {date} Tagesbriefing",
        "title_overview": "Horizon {date} Übersicht",
        "title_collapsible": "Horizon {date} aufklappbares Tagesbriefing",
        "wechat_budget_footer": "Antworten Sie dem Bot, um das WeChat-Antwortkontingent aufzufüllen.",
        "wechat_test_message": "# Horizon WeChat-Test\n\nDies ist eine Testnachricht.",
        "empty_analyzed": "{total} Beiträge analysiert, aber keiner erreichte den Schwellenwert für Wichtigkeit.",
        "empty_body": (
            "Heute keine wichtigen Entwicklungen. Mögliche Ursachen:\n"
            "- Ein ruhiger Tag in Ihren verfolgten Quellen\n"
            "- Der Schwellenwert für die KI-Bewertung ist zu hoch\n"
            "- Ihre Informationsquellen müssen erweitert werden\n\n"
            "Vorschläge:\n"
            "1. Senken Sie den konfigurierten Schwellenwert des Profils\n"
            "2. Fügen Sie vielfältigere Informationsquellen hinzu\n"
            "3. Prüfen Sie, ob das KI-Modell korrekt funktioniert\n"
        ),
    },
}


def get_labels(language: str) -> dict[str, str]:
    """Return UI labels for a language tag, falling back to English."""
    return LABELS.get(language.lower(), LABELS["en"])


def block_lead(title: str, language: str) -> str:
    """The bold lead-in of a content block; a title ending in punctuation takes no colon."""
    template = get_labels(language)["block_title"]
    if template.endswith(":**"):
        title = title.strip()  # a space before the closing ** would also break the bold
        if title.endswith(("؟", "?", "!", ".", ":", "؛", "…")):
            template = template.removesuffix(":**") + "**"
    return template.format(title=isolate_ltr(title, language))
