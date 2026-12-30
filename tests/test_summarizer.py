"""Unit tests for daily summary rendering."""

import asyncio
import html
import re
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree

import markdown
import pytest
from bs4 import BeautifulSoup

from src.ai.markdown_utils import clean_app_summary_markdown
from src.ai.summarizer import LABELS, DailySummarizer, _escape_markdown
from src.models import (
    ArtifactSource,
    ClassificationResult,
    ContentAnalysis,
    ContentArtifact,
    ContentBlock,
    ContentItem,
    ProcessingResult,
    SourceType,
)
from src.processing import ProfileRegistry


def _run_async(coro):
    return asyncio.run(coro)


def _make_item(idx: int) -> ContentItem:
    item = ContentItem(
        id=f"rss:item-{idx}",
        source_type=SourceType.RSS,
        title=f"Important Item {idx}",
        url=f"https://example.com/items/{idx}",
        content="content",
        author="tester",
        published_at=datetime(2026, 4, 25, 8, 0, tzinfo=timezone.utc),
        profile="tech-news",
        processing=ProcessingResult(
            classification=ClassificationResult(
                profile="tech-news", method="source_override"
            ),
            analysis=ContentAnalysis(
                score=8.0,
                reason="test",
                summary=f"Summary for item {idx}.",
                tags=["AI", "News"],
            ),
            artifacts={
                language: ContentArtifact(
                    language=language,
                    title=f"Important Item {idx}",
                    blocks=[
                        ContentBlock(
                            id="summary",
                            title="Summary",
                            content=f"Summary for item {idx}.",
                            primary=True,
                        )
                    ],
                )
                for language in ("en", "zh")
            },
        ),
    )
    return item


@pytest.mark.parametrize("event,author,names,expected", [
    ("WatchEvent", "Alice", ["Alice"], "Alice"),
    ("WatchEvent", "Alice", ["Alice", "alice", "bob"], "⭐ Alice, bob"),
    ("PushEvent", "carol", ["Alice", "bob"], "carol · ⭐ Alice, bob"),
])
def test_github_star_source_line(event, author, names, expected):
    item = _make_item(1)
    item.source_type = SourceType.GITHUB
    item.author = author
    item.metadata = {"event_type": event, "github_starred_by": names}
    digest = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 1, "en"))
    assert f"github · {expected} · Apr 25" in digest


def test_generate_webhook_overview_lists_items_without_full_details():
    summarizer = DailySummarizer()
    items = [_make_item(1), _make_item(2)]

    result = summarizer.generate_webhook_overview(
        items,
        date="2026-04-25",
        total_fetched=10,
        language="en",
    )

    assert "Selected 2 important items from 10 fetched items" in result
    assert "1. [Important Item 1](https://example.com/items/1)" in result
    assert "2. [Important Item 2](https://example.com/items/2)" in result
    assert "Summary for item 1." not in result


def test_generate_webhook_item_renders_single_item_detail():
    summarizer = DailySummarizer()

    result = summarizer.generate_webhook_item(
        _make_item(1),
        language="en",
        index=1,
        total=2,
    )

    assert result.startswith("Item 1/2")
    assert "## [Important Item 1](https://example.com/items/1)" in result
    assert "Summary for item 1." in result
    assert "**Tags**: `#AI`, `#News`" in result


@pytest.mark.parametrize(
    "language, url, label",
    [
        ("en", "https://news.ycombinator.com/item?id=1", "tester · Apr 25, 08:00 · [Discussion]"),
        ("zh", "https://www.reddit.com/r/python/comments/abc123/test/", "[社区讨论]"),
    ],
)
def test_generate_webhook_item_localizes_discussion_link(language, url, label):
    item = _make_item(1)
    item.metadata["discussion_url"] = url
    result = DailySummarizer().generate_webhook_item(item, language=language, index=1, total=1)
    assert f"{label}({url})" in result


def test_generate_webhook_item_omits_discussion_link_when_same_as_item_url():
    summarizer = DailySummarizer()
    item = _make_item(1)
    item.metadata["discussion_url"] = item.url

    result = summarizer.generate_webhook_item(
        item,
        language="en",
        index=1,
        total=1,
    )

    assert "[Discussion](https://example.com/items/1)" not in result


def test_generate_summary_zh_uses_localized_selection_header_and_numeric_date():
    summarizer = DailySummarizer()
    item = _make_item(1)

    result = _run_async(
        summarizer.generate_summary(
            [item],
            date="2026-04-25",
            total_fetched=10,
            language="zh",
        )
    )

    assert "> 从 10 条内容中筛选出 1 条重要资讯。" in result
    assert "rss · tester · 4月25日 08:00" in result
    assert "From 10 items" not in result
    assert "Apr 25, 08:00" not in result


def test_russian_summary_uses_localized_labels_and_artifact():
    profiles = ProfileRegistry.load(Path(__file__).resolve().parents[1] / "profiles", "tech-news")
    summarizer = DailySummarizer(profile_names=profiles.names)
    item = _make_item(1)
    item.processing.artifacts["ru"] = ContentArtifact(
        language="ru",
        title="Новости технологий",
        blocks=[
            ContentBlock(
                id="summary", title="Кратко", content="Описание новости.", primary=True
            )
        ],
        sources=[
            ArtifactSource(id="source-1", title="Первоисточник", url="https://example.com/source")
        ],
    )
    item.metadata["discussion_url"] = "https://example.com/discussion"

    result = _run_async(summarizer.generate_summary([item], "2026-04-25", 10, language="ru"))

    assert result.startswith("# Ежедневный дайджест Horizon - 2026-04-25")
    assert "> Отобрано 1 из 10 материалов." in result
    assert "## Новости технологий\n" in result
    assert "[Новости технологий](https://example.com/items/1)" in result
    assert "Описание новости." in result
    assert "25.04.2026 08:00 · [Обсуждение](https://example.com/discussion)" in result
    assert "<summary>Ссылки</summary>" in result
    assert "**Теги**: `#AI`, `#News`" in result


def test_french_summary_uses_localized_labels_and_artifact():
    profiles = ProfileRegistry.load(Path(__file__).resolve().parents[1] / "profiles", "tech-news")
    summarizer = DailySummarizer(profile_names=profiles.names)
    item = _make_item(1)
    item.processing.artifacts["fr"] = ContentArtifact(
        language="fr",
        title="Actualités technologiques",
        blocks=[
            ContentBlock(
                id="summary", title="Résumé", content="Description de la nouvelle.", primary=True
            )
        ],
        sources=[
            ArtifactSource(id="source-1", title="Source originale", url="https://example.com/source")
        ],
    )
    item.metadata["discussion_url"] = "https://example.com/discussion"

    result = _run_async(summarizer.generate_summary([item], "2026-04-25", 10, language="fr"))

    assert result.startswith("# Briefing quotidien Horizon - 2026-04-25")
    assert "> Contenus importants sélectionnés : 1 sur 10 éléments." in result
    assert "## Actualités technologiques\n" in result
    assert "[Actualités technologiques](https://example.com/items/1)" in result
    assert "Description de la nouvelle." in result
    assert "25/04/2026 08:00 · [Discussion](https://example.com/discussion)" in result
    assert "<summary>Références</summary>" in result
    assert "**Étiquettes**: `#AI`, `#News`" in result


def _with_background_block(item: ContentItem, language: str, title: str, content: str) -> None:
    item.processing.artifacts[language] = ContentArtifact(
        language=language,
        title=title,
        blocks=[
            ContentBlock(id="summary", title="Summary", content=content, primary=True),
            ContentBlock(id="background", title=title, content=content),
        ],
        sources=[
            ArtifactSource(id="source-1", title="Original source", url="https://example.com/source")
        ],
    )


def test_arabic_summary_uses_localized_labels_and_artifact():
    profiles = ProfileRegistry.load(Path(__file__).resolve().parents[1] / "profiles", "tech-news")
    summarizer = DailySummarizer(profile_names=profiles.names)
    item = _make_item(1)
    _with_background_block(item, "ar", "الخلفية", "وصف الخبر.")
    item.metadata["discussion_url"] = "https://example.com/discussion"

    result = _run_async(summarizer.generate_summary([item], "2026-04-25", 10, language="ar"))

    assert result.startswith("# نشرة Horizon اليومية - 2026-04-25")
    assert "> المواد المهمة المختارة: 1 من أصل 10." in result
    assert "## أخبار التقنية\n" in result
    assert "**الخلفية:** وصف الخبر." in result
    assert "「" not in result
    # The line still starts with the source type, which horizon.js looks for.
    assert "\nrss · \u2066tester\u2069 · 25/04/2026 08:00 · [النقاش](https://example.com/discussion)" in result
    assert "<summary>المراجع</summary>" in result
    # Tags, source metadata and English source titles are isolated; Arabic text is left alone.
    assert "**الوسوم**: \u2068`#AI`\u2069، \u2068`#News`\u2069" in result
    assert ">\u2066Original source\u2069</a>" in result
    assert "\u2066الخلفية" not in result


@pytest.mark.parametrize("language,title,lead", [
    ("ar", "الخلفية", "**الخلفية:**"),
    ("ar", "لماذا يهم الآن؟", "**لماذا يهم الآن؟**"),
    ("ar", "انتبه!", "**انتبه\\!**"),
    ("ar", " لماذا يهم الآن؟ ", "**لماذا يهم الآن؟**"),
    ("ar", "الخلفية ", "**الخلفية:**"),
    ("ar", "Why now?", "**\u2066Why now?\u2069**"),
    ("en", "Why now?", "**「Why now?」**"),
])
def test_block_title_punctuation_is_not_doubled(language, title, lead):
    item = _make_item(1)
    _with_background_block(item, language, title, "النص.")

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 10, language=language))

    assert f"\n{lead} النص." in result


def test_arabic_summary_isolates_text_that_was_not_translated():
    item = _make_item(1)
    item.processing.artifacts.clear()
    item.title = "What's new?"

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 10, language="ar"))

    assert "[\u2066What's new?\u2069](#item-" in result
    assert "### [\u2066What's new?\u2069](https://example.com/items/1)" in result
    assert "\n\u2066Summary for item 1.\u2069\n" in result


def test_arabic_summary_isolates_an_english_block():
    item = _make_item(1)
    _with_background_block(item, "ar", "Context", "Not translated?")

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 10, language="ar"))

    assert "\n\u2066Not translated?\u2069\n" in result
    assert "**\u2066Context\u2069:** \u2066Not translated?\u2069" in result


@pytest.mark.parametrize("language", ["en", "zh", "ru", "fr", "si"])
def test_left_to_right_digests_get_no_isolation_marks(language):
    item = _make_item(1)
    _with_background_block(item, language, "Context", "Body.")

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 10, language=language))

    assert "\u2066" not in result and "\u2069" not in result


@pytest.mark.parametrize("language", ["en", "zh", "ru", "fr", "si"])
def test_block_titles_keep_corner_brackets_outside_arabic(language):
    item = _make_item(1)
    _with_background_block(item, language, "Context", "Body.")

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 10, language=language))

    assert "**「Context」** Body." in result


def test_arabic_empty_summary_is_localized():
    result = _run_async(DailySummarizer().generate_summary([], "2026-04-25", 10, language="ar"))

    assert result.startswith("# نشرة Horizon اليومية - 2026-04-25")
    assert "> عدد المواد المحلَّلة: 10، ولم تبلغ أيٌّ منها حدّ الأهمية." in result


def test_arabic_digest_falls_back_to_the_default_profile_name():
    summarizer = DailySummarizer(profile_names={"tech-news": {"default": "Tech [Daily]"}})
    items = [_make_item(1)]

    digest = _run_async(summarizer.generate_summary(items, "2026-04-25", 1, language="ar"))
    overview = summarizer.generate_webhook_overview(items, "2026-04-25", 1, language="ar")

    name = "\u2066Tech \\[Daily\\]\u2069"
    assert f"**{name}**" in digest
    assert f"## {name}\n" in digest
    assert f"**{name}**" in overview


def test_profile_name_matches_equivalent_language_tags():
    summarizer = DailySummarizer(profile_names={"news": {"ur-Latn": "Khabrein"}})
    assert summarizer.profile_name("news", "UR_latn") == "Khabrein"


@pytest.mark.parametrize("language", LABELS)
def test_digest_labels_render(language):
    for template in LABELS[language].values():
        assert template.format(
            dt=datetime(2026, 1, 2, 12, 30), date="2026-01-02",
            title="News", total=10, selected=3, index=1,
        )


def test_russian_empty_summary_is_localized():
    summarizer = DailySummarizer()

    result = _run_async(summarizer.generate_summary([], "2026-04-25", 10, language="ru"))

    assert "Среди проанализированных материалов (10) ни один не достиг порога значимости." in result
    assert "Сегодня нет важных новостей." in result


def test_french_empty_summary_is_localized():
    summarizer = DailySummarizer()
    result = _run_async(summarizer.generate_summary([], "2026-04-25", 10, language="fr"))

    assert "10 éléments analysés, mais aucun n'a atteint le seuil d'importance." in result
    assert "Aucune évolution importante aujourd'hui." in result


def test_russian_webhook_overview_and_item_are_localized():
    summarizer = DailySummarizer()
    item = _make_item(1)

    overview = summarizer.generate_webhook_overview([item], "2026-04-25", 10, language="ru")
    detail = summarizer.generate_webhook_item(item, language="ru", index=1, total=1)

    assert "> Отобрано 1 из 10 материалов." in overview
    assert "Подробности будут отправлены отдельными сообщениями." in overview
    assert detail.startswith("Материал 1/1\n\n")


def test_french_webhook_overview_and_item_are_localized():
    summarizer = DailySummarizer()
    item = _make_item(1)

    overview = summarizer.generate_webhook_overview([item], "2026-04-25", 10, language="fr")
    detail = summarizer.generate_webhook_item(item, language="fr", index=1, total=1)

    assert "> Éléments importants sélectionnés : 1 sur 10 éléments récupérés." in overview
    assert "Les détails vous seront envoyés élément par élément" in overview
    assert detail.startswith("Élément 1/1\n\n")


def test_generate_summary_groups_items_by_profile_with_heading_hierarchy():
    news = _make_item(1)
    blog = _make_item(2)
    blog.profile = "tech-blog"
    blog.processing.classification.profile = "tech-blog"
    summarizer = DailySummarizer(
        profile_names={
            "tech-news": {"default": "Technology News", "zh": "科技新闻"},
            "tech-blog": {"default": "Technology Blog", "zh": "科技博客"},
        }
    )

    result = _run_async(
        summarizer.generate_summary(
            [news, blog],
            date="2026-04-25",
            total_fetched=2,
            language="en",
        )
    )

    assert result.count("# Horizon Daily") == 1
    assert "## Technology News" in result
    assert "## Technology Blog" in result
    assert "### [Important Item 1]" in result
    assert "### [Important Item 2]" in result


def test_generate_summary_uses_configured_profile_order():
    finance = _make_item(1)
    finance.profile = "finance-news"
    finance.processing.classification.profile = "finance-news"
    blog = _make_item(2)
    blog.profile = "tech-blog"
    blog.processing.classification.profile = "tech-blog"
    news = _make_item(3)
    summarizer = DailySummarizer(
        profile_names={
            "tech-news": {"default": "Technology News"},
            "tech-blog": {"default": "Technology Blog"},
            "finance-news": {"default": "Financial News"},
        },
        profile_order=["tech-news", "tech-blog", "finance-news"],
    )

    result = _run_async(
        summarizer.generate_summary(
            [finance, blog, news],
            date="2026-04-25",
            total_fetched=3,
            language="en",
        )
    )

    assert result.index("## Technology News") < result.index("## Technology Blog")
    assert result.index("## Technology Blog") < result.index("## Financial News")


def test_generate_summary_renders_primary_block_before_source_without_heading():
    item = _make_item(1)
    item.processing.artifacts["en"] = ContentArtifact(
        language="en",
        title="Important Item 1",
        blocks=[
            ContentBlock(
                id="summary",
                title="Summary",
                content="Primary explanation.",
                primary=True,
            ),
            ContentBlock(
                id="background",
                title="Background",
                content="Supporting context.",
            ),
        ],
    )

    result = _run_async(
        DailySummarizer().generate_summary(
            [item],
            date="2026-04-25",
            total_fetched=1,
            language="en",
        )
    )

    assert "#### Summary" not in result
    assert result.index("Primary explanation.") < result.index(
        "rss · tester · Apr 25, 08:00"
    )
    assert result.index("rss · tester · Apr 25, 08:00") < result.index(
        "**「Background」** Supporting context."
    )


def test_generate_summary_renders_non_primary_blog_sections_after_source():
    item = _make_item(1)
    item.profile = "tech-blog"
    item.processing.classification.profile = "tech-blog"
    item.processing.artifacts["en"] = ContentArtifact(
        language="en",
        title="A technical article",
        blocks=[
            ContentBlock(
                id="background",
                title="Background",
                content="The original constraints.",
            ),
            ContentBlock(
                id="solution",
                title="Solution",
                content="The implementation and evidence.",
            ),
            ContentBlock(
                id="takeaway",
                title="Takeaway",
                content="The durable lesson.",
            ),
        ],
    )

    result = _run_async(
        DailySummarizer().generate_summary(
            [item],
            date="2026-04-25",
            total_fetched=1,
            language="en",
        )
    )

    source_index = result.index("rss · tester · Apr 25, 08:00")
    context_index = result.index("**「Background」** The original constraints.")
    solution_index = result.index("**「Solution」** The implementation and evidence.")
    takeaway_index = result.index("**「Takeaway」** The durable lesson.")
    assert source_index < context_index < solution_index < takeaway_index
    assert "#### Background" not in result


def test_generate_webhook_item_normalizes_existing_zh_artifact_to_simplified():
    item = _make_item(1)
    item.processing.artifacts["zh"] = ContentArtifact(
        language="zh",
        title="代理工作流更新",
        blocks=[
            ContentBlock(
                id="background",
                title="背景",
                content="社群關注這項更新，並分享實際用量數據。",
            )
        ],
    )

    result = DailySummarizer().generate_webhook_item(
        item,
        language="zh",
        index=1,
        total=1,
    )

    assert "代理工作流更新" in result
    assert "**「背景」** 社群关注这项更新，并分享实际用量数据。" in result
    assert "關注" not in result


def test_generate_summary_renumbers_interleaved_profiles_and_localizes_headings():
    first_news = _make_item(1)
    blog = _make_item(2)
    second_news = _make_item(3)
    blog.profile = "tech-blog"
    blog.processing.classification.profile = "tech-blog"
    summarizer = DailySummarizer(
        profile_names={
            "tech-news": {"default": "Technology News", "zh": "科技新闻"},
            "tech-blog": {"default": "Technology Blog", "zh": "科技博客"},
        }
    )

    result = _run_async(
        summarizer.generate_summary(
            [first_news, blog, second_news],
            date="2026-04-25",
            total_fetched=3,
            language="zh",
        )
    )

    assert "## 科技新闻" in result
    assert "## 科技博客" in result
    assert "1. [Important Item 1](#item-tech-news-1)" in result
    assert "2. [Important Item 3](#item-tech-news-2)" in result
    assert "1. [Important Item 2](#item-tech-blog-1)" in result
    assert result.index("2. [Important Item 3]") < result.index("1. [Important Item 2]")
    assert '<a id="item-tech-news-1"></a>' in result
    assert '<a id="item-tech-blog-1"></a>' in result


def test_generate_empty_summary_zh_uses_localized_analyzed_line():
    summarizer = DailySummarizer()

    result = _run_async(
        summarizer.generate_summary(
            [],
            date="2026-04-25",
            total_fetched=10,
            language="zh",
        )
    )

    assert "> 已分析 10 条内容，但没有达到重要性阈值的条目。" in result
    assert "Analyzed 10 items" not in result


def test_generate_summary_keeps_only_characters_allowed_in_feeds():
    bad = "set \x08eta\x1b\ufffe\ud83d\x0c🦊 ok"
    item = _make_item(1)
    item.author = bad
    item.processing.analysis.tags = [bad]
    item.processing.artifacts["en"] = ContentArtifact(
        language="en",
        title=bad,
        blocks=[
            ContentBlock(id="summary", title="Summary", content=bad, primary=True),
            ContentBlock(id="background", title=bad, content=bad),
        ],
        sources=[ArtifactSource(id="ref-1", title=bad, url="https://example.com/ref")],
    )

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 1))

    assert result.count("set eta 🦊 ok") >= 6
    assert ElementTree.fromstring(f"<p>{html.escape(result)}</p>").text == result


def test_generate_summary_escapes_untrusted_text_in_all_output_contexts():
    summarizer = DailySummarizer()
    item = _make_item(1)
    item.title = '<script>alert("title")</script> [click](javascript:alert(1))'
    item.processing.analysis.summary = '<img src=x onerror="alert(1)"> **summary**'
    item.author = '<svg onload="alert(1)">'
    item.processing.analysis.tags = ['tag`](javascript:alert(1))']
    item.processing.artifacts["en"] = ContentArtifact(
        language="en",
        title=item.title,
        blocks=[
            ContentBlock(
                id="summary",
                title="Summary",
                content='<img src=x onerror="alert(1)"> **summary**',
                primary=True,
            ),
            ContentBlock(
                id="background",
                title="Background",
                content='<iframe src="data:text/html,bad"></iframe>',
            ),
            ContentBlock(
                id="community_discussion",
                title="Discussion",
                content="[bad](data:text/html,bad)",
            ),
        ],
        sources=[
            ArtifactSource(
                id="ref-1",
                title='<img src=x onerror="alert(1)">',
                url="https://example.com/ref",
            )
        ],
    )
    item.metadata.update(
        {
            "feed_name": '<b onclick="alert(1)">feed</b>',
        }
    )

    result = _run_async(summarizer.generate_summary([item], "2026-04-25", 1))

    assert "<script>" not in result
    assert "<img src=x" not in result
    assert "<iframe" not in result
    assert "<b onclick" not in result
    assert "](javascript:" not in result
    assert "](data:text/html" not in result
    assert "&lt;script&gt;" in result
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in result


def test_tags_show_literally_inside_their_code_spans():
    summarizer = DailySummarizer()
    item = _make_item(1)
    item.processing.analysis.tags = [
        "C#", "AI_agents", "[]", "[ ] `", "F#\n(beta)", "Vec<T>", "a`[x](https://evil.example)", "ends\\", "last",
        "R&amp;D", "AI\\_tools", "&lt;b&gt;", "&#96;x",
    ]

    result = _run_async(summarizer.generate_summary([item], "2026-04-25", 1))

    tags_line = next(line for line in result.splitlines() if "#AI" in line)
    assert tags_line.endswith(
        ": `#C#`, `#AI_agents`, `#F# (beta)`, `#Vec‹T›`, `#ax(https://evil.example)`, `#ends\\`, `#last`, "
        "`#R&D`, `#AI_tools`, `#‹b›`, `#x`"
    )


@pytest.mark.parametrize("localized", [False, True])
def test_multiline_titles_keep_links_across_outputs(localized):
    from src.services.email import _prepare_email_markdown, _render_email_markdown

    item = _make_item(1)
    if not localized:
        item.processing.artifacts.clear()
    source = item.processing.artifacts.get("en", item)
    source.title = "New framework\n\tintroduces an API"
    body = "Release notes.\n\nSecond paragraph."
    if localized:
        source.blocks[0].content = body
    else:
        item.processing.analysis.summary = body

    summarizer = DailySummarizer()
    digest = _run_async(summarizer.generate_summary([item], "2026-04-25", 1, language="en"))
    overview = summarizer.generate_webhook_overview([item], "2026-04-25", 1, language="en")
    detail = summarizer.generate_webhook_item(item, "en", 1, 1)
    html_body = _render_email_markdown(_prepare_email_markdown(clean_app_summary_markdown(digest)))
    link = BeautifulSoup(html_body, "html.parser").select_one("h3 a")

    title = "New framework introduces an API"
    assert link and (link.get_text(), link["href"]) == (title, str(item.url))
    assert f"[{title}](#item-tech-news-1)" in digest and body in digest
    assert f"[{title}]({item.url})" in overview
    assert f"## [{title}]({item.url})" in detail
    assert source.title == "New framework\n\tintroduces an API"


def test_email_shows_the_same_tags_as_the_markdown():
    from src.services.email import _prepare_email_markdown, _render_email_markdown

    item = _make_item(1)
    item.processing.analysis.tags = ["R&amp;D", "a\\*b", "C#", "ends\\", "AT&T"]
    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 1))
    tags_line = next(line for line in result.splitlines() if "#C#" in line)

    soup = BeautifulSoup(_render_email_markdown(_prepare_email_markdown(tags_line)), "html.parser")

    assert [code.get_text() for code in soup.find_all("code")] == ["#R&D", "#a*b", "#C#", "#ends\\", "#AT&T"]
    assert tags_line.endswith("`#R&D`, `#a*b`, `#C#`, `#ends\\`, `#AT&T`")


@pytest.mark.parametrize("tag", [
    "R&amp;amp;D", "a\\\\*b", "&#92;*", "a\\\\|b", "&amp;lt;b&amp;gt;", "&amp;#96;x", "&[amp;", "&amp", "x\\\\\\`y",
])
def test_email_reads_a_doubly_encoded_tag_like_the_markdown(tag):
    from src.services.email import _prepare_email_markdown, _render_email_markdown

    item = _make_item(1)
    item.processing.analysis.tags = [tag, "end"]
    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 1))
    tags_line = next(line for line in result.splitlines() if "#end" in line)

    soup = BeautifulSoup(_render_email_markdown(_prepare_email_markdown(tags_line)), "html.parser")

    assert [code.get_text() for code in soup.find_all("code")] == re.findall(r"`([^`]*)`", tags_line)


def test_arabic_tags_line_isolates_each_tag_after_its_code_span():
    """The tag sanitizer strips direction marks, so the isolate has to wrap the finished code span."""
    from src.services.email import _prepare_email_markdown, _render_email_markdown

    item = _make_item(1)
    _with_background_block(item, "ar", "الخلفية", "وصف الخبر.")
    item.processing.analysis.tags = ["C#", "الذكاء_الاصطناعي"]

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 1, language="ar"))
    tags_line = next(line for line in result.splitlines() if "#C#" in line)

    assert tags_line == "**الوسوم**: \u2068`#C#`\u2069، \u2068`#الذكاء_الاصطناعي`\u2069"
    soup = BeautifulSoup(_render_email_markdown(_prepare_email_markdown(tags_line)), "html.parser")
    assert [code.get_text() for code in soup.find_all("code")] == ["#C#", "#الذكاء_الاصطناعي"]


def test_tags_carry_no_invisible_controls():
    item = _make_item(1)
    item.processing.analysis.tags = [
        "&#8238;spoof", "a&#8207;b\u2069", "bel\x07l", "F#\n(beta)", "zero\u200bwidth", "&#65279;", "می\u200cشود",
    ]

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 1))

    assert "**Tags**: `#spoof`, `#ab`, `#bell`, `#F# (beta)`, `#zerowidth`, `#می\u200cشود`" in result


def test_tags_line_is_omitted_when_no_tag_survives():
    item = _make_item(1)
    item.processing.analysis.tags = ["[]", "[ ] `", "  "]

    result = _run_async(DailySummarizer().generate_summary([item], "2026-04-25", 1))

    assert "**Tags**" not in result


def test_generate_summary_rejects_unsafe_urls_and_quote_injection():
    summarizer = DailySummarizer()
    item = _make_item(1)
    item.metadata["discussion_url"] = 'javascript:alert("discussion")'
    item.processing.artifacts["en"].sources = [
        ArtifactSource(
            id="quoted",
            title='Quoted "><script>alert(1)</script>',
            url='https://example.com/\" onmouseover=\"alert(1)',
        ),
        ArtifactSource(id="js", title="JavaScript", url="javascript:alert(1)"),
        ArtifactSource(
            id="data",
            title="Data",
            url="data:text/html,<script>alert(1)</script>",
        ),
    ]

    result = _run_async(summarizer.generate_summary([item], "2026-04-25", 1))

    assert 'href="https://example.com/%22%20onmouseover=%22alert%281%29"' in result
    assert '<li>JavaScript</li>' in result
    assert '<li>Data</li>' in result
    assert 'href="javascript:' not in result
    assert 'href="data:' not in result
    assert '<script>' not in result


def test_summary_preserves_http_links_and_lists_each_reference_url_once():
    summarizer = DailySummarizer()
    item = _make_item(1)
    item.metadata["discussion_url"] = "https://example.com/discuss?id=1#comments"
    url = "https://docs.example.com/path?q=one&lang=en"
    artifact = item.processing.artifacts["en"]
    artifact.blocks = [
        ContentBlock(id="background", title="Background", content="Context.", source_refs=["a"]),
        ContentBlock(id="impact", title="Impact", content="Effect.", source_refs=["b", "c"]),
    ]
    artifact.sources = [
        ArtifactSource(id="a", title="Useful reference", url=url),
        ArtifactSource(id="b", title="Duplicate", url=url),
        ArtifactSource(id="c", title="Other", url="https://docs.example.com/path?q=two"),
    ]

    result = _run_async(summarizer.generate_summary([item], "2026-04-25", 1))

    assert "[Important Item 1](https://example.com/items/1)" in result
    assert "[Discussion](https://example.com/discuss?id=1#comments)" in result
    assert re.findall(r'<li><a href="([^"]+)">([^<]+)</a></li>', result) == [
        ("https://docs.example.com/path?q=one&amp;lang=en", "Useful reference"),
        ("https://docs.example.com/path?q=two", "Other"),
    ]


@pytest.mark.parametrize(
    "text",
    ["2026. A big year.", "1. Install\n2. Run", "   10. Indented", "- dash", "+ plus"],
)
def test_escape_markdown_keeps_line_start_markers_literal(text):
    rendered = markdown.markdown(_escape_markdown(text))

    soup = BeautifulSoup(rendered, "html.parser")
    assert soup.find(["ol", "ul"]) is None
    assert soup.get_text() == text.lstrip()


@pytest.mark.parametrize(
    "text",
    [
        "OpenAI's \"open\" model isn't small",
        "R&D <b>isn't</b> free",
        "Type &#x27; or &quot; in HTML",
        "\"><img src=x onerror='alert(1)'>",
    ],
)
def test_escape_markdown_keeps_quotes_plain_and_html_literal(text):
    escaped = _escape_markdown(text)

    assert escaped.count("'") == text.count("'")
    assert escaped.count('"') == text.count('"')
    soup = BeautifulSoup(markdown.markdown(escaped), "html.parser")
    assert soup.find(["b", "img"]) is None
    assert soup.get_text() == text


def test_digest_and_webhook_messages_show_plain_quotes():
    item = _make_item(1)
    artifact = item.processing.artifacts["en"]
    artifact.title = "OpenAI's \"R&D\" model"
    artifact.blocks[0].content = "It isn't small."
    summarizer = DailySummarizer()

    digest = _run_async(summarizer.generate_summary([item], "2026-04-25", 1))
    overview = summarizer.generate_webhook_overview([item], "2026-04-25", 1)
    detail = summarizer.generate_webhook_item(item, language="en", index=1, total=1)

    for output in (digest, overview, detail):
        assert "[OpenAI's \"R&amp;D\" model](" in output
    for output in (digest, detail):
        assert "It isn't small." in output


def test_cleaned_summary_has_no_links_to_the_anchors_it_removes():
    item = _make_item(1)
    item.processing.artifacts["en"].title = "[Release] Python 3.14"
    summarizer = DailySummarizer(profile_names={"tech-news": {"default": "Tech News"}})
    summary = _run_async(
        summarizer.generate_summary([item], date="2026-04-25", total_fetched=1, language="en")
    )
    assert "](#item-tech-news-1)" in summary

    cleaned = BeautifulSoup(markdown.markdown(clean_app_summary_markdown(summary)), "html.parser")

    assert [link["href"] for link in cleaned.find_all("a")] == ["https://example.com/items/1"]
    assert "1. [Release] Python 3.14" in cleaned.get_text()


def test_cleaning_leaves_links_written_in_an_article_alone():
    text = "Write `[text](#item-1)` for a link, or:\n\n```md\n1. [text](#item-2)\n```"

    assert clean_app_summary_markdown(text) == text


def test_sinhala_has_every_label_without_english_fallback():
    assert "si" in LABELS
    assert set(LABELS["si"]) == set(LABELS["en"])
    for key in ("header", "source", "background", "discussion", "references", "tags",
                "card_digest_label", "card_read_text", "empty_body"):
        assert LABELS["si"][key] != LABELS["en"][key], key


def test_sinhala_empty_summary_is_localized():
    result = _run_async(DailySummarizer().generate_summary([], "2026-04-25", 10, language="si"))

    assert result.startswith(f"# {LABELS['si']['header']} - 2026-04-25")
    assert LABELS["si"]["empty_analyzed"].format(total=10) in result
    assert "Horizon Daily" not in result


def test_sinhala_webhook_overview_and_item_are_localized():
    summarizer = DailySummarizer()
    item = _make_item(1)

    overview = summarizer.generate_webhook_overview([item], "2026-04-25", 10, language="si")
    detail = summarizer.generate_webhook_item(item, language="si", index=1, total=1)

    assert LABELS["si"]["overview_selected"].format(selected=1, total=10) in overview
    assert LABELS["si"]["overview_details"] in overview
    assert detail.startswith(LABELS["si"]["item_position"].format(index=1, total=1) + "\n\n")


def test_every_builtin_profile_names_itself_in_every_localized_language():
    profiles = ProfileRegistry.load(Path(__file__).resolve().parents[1] / "profiles", "tech-news")
    languages = set(LABELS) - {"en"}

    for profile_id, names in profiles.names.items():
        assert languages <= set(names), (profile_id, languages - set(names))


def test_sinhala_summary_uses_the_localized_profile_heading():
    profiles = ProfileRegistry.load(Path(__file__).resolve().parents[1] / "profiles", "tech-news")
    summarizer = DailySummarizer(profile_names=profiles.names)

    result = _run_async(summarizer.generate_summary([_make_item(1)], "2026-04-25", 10, language="si"))

    assert "## තාක්ෂණ පුවත්\n" in result
    assert "Technology News" not in result
    assert LABELS["si"]["selected_items"].format(total=10, selected=1) in result
