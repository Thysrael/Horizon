import asyncio
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from src.ai.localization import LABELS
from src.ai.summarizer import DailySummarizer
from src.models import (
    ClassificationResult,
    ContentAnalysis,
    ContentArtifact,
    ContentBlock,
    ContentItem,
    ProcessingResult,
    SourceType,
)
from src.processing.history import HistorySearchTool
from src.processing.tools import ToolRegistry


BEFORE = date(2026, 4, 2)


def story(title, summary, url="https://example.com/story", level=3, extra=""):
    return (
        f"{'#' * level} [{title}]({url}) ⭐️ 8.0/10\n\n"
        f"{summary}\n\nrss · Example · Apr 1, 10:00\n\n{extra}\n\n---\n\n"
    )


def search(tool, query, **kwargs):
    return asyncio.run(tool.execute({"query": query}, before=BEFORE, **kwargs))


def test_search_reads_current_renderer_and_does_not_index_background(tmp_path):
    item = ContentItem(
        id="rss:example:release",
        source_type=SourceType.RSS,
        title="Atlas preview",
        url="https://example.com/atlas",
        published_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
        processing=ProcessingResult(
            classification=ClassificationResult(profile="tech-news", method="source_override"),
            analysis=ContentAnalysis(score=8, reason="Release", summary="Atlas preview", tags=["Atlas"]),
            artifacts={"en": ContentArtifact(
                language="en",
                title="Atlas preview",
                blocks=[
                    ContentBlock(id="summary", title="Summary", content="Atlas adds batch inference.", primary=True),
                    ContentBlock(id="background", title="Background", content="Previous callback mentions Zephyr."),
                ],
            )},
        ),
    )
    digest = asyncio.run(DailySummarizer().generate_summary([item], "2026-04-01", 1))
    (tmp_path / "horizon-2026-04-01-en.md").write_text(digest, encoding="utf-8")
    tool = HistorySearchTool(tmp_path)

    results = search(tool, "Atlas batch inference")

    assert len(results) == 1
    assert results[0]["url"] == "https://example.com/atlas"
    assert "2026-04-01" in results[0]["title"]
    assert "Atlas adds batch inference." in results[0]["text"]
    assert "Zephyr" not in results[0]["text"]
    assert search(tool, "Zephyr") == []


def test_history_skips_google_news_source_line_without_summary(tmp_path):
    item = ContentItem(
        id="google_news:article:atlas",
        source_type=SourceType.GOOGLE_NEWS,
        title="Atlas preview",
        url="https://example.com/atlas",
        author="Zephyr",
        published_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
    )
    digest = asyncio.run(DailySummarizer().generate_summary([item], "2026-04-01", 1))
    (tmp_path / "horizon-2026-04-01-en.md").write_text(digest, encoding="utf-8")
    tool = HistorySearchTool(tmp_path)

    assert search(tool, "Zephyr") == []
    [result] = search(tool, "Atlas")
    assert result["text"].endswith("Archived summary: Atlas preview")


@pytest.mark.parametrize(
    "url",
    [
        "https://en.wikipedia.org/wiki/Rust_(programming_language)",
        "https://en.wikipedia.org/wiki/Rust_%28programming_language%29",
    ],
)
def test_excludes_current_url_that_the_renderer_percent_encodes(tmp_path, url):
    item = ContentItem(
        id="rss:example:rust",
        source_type=SourceType.RSS,
        title="Rust release",
        url=url,
        published_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
    )
    digest = asyncio.run(DailySummarizer().generate_summary([item], "2026-04-01", 1))
    (tmp_path / "horizon-2026-04-01-en.md").write_text(digest, encoding="utf-8")
    tool = HistorySearchTool(tmp_path)

    assert len(search(tool, "Rust")) == 1
    assert search(tool, "Rust", exclude_url=str(item.url)) == []


@pytest.mark.parametrize("level", [2, 3])
def test_legacy_headings_and_chinese_search(tmp_path, level):
    (tmp_path / "horizon-2026-04-01-zh-model.md").write_text(
        story("推理框架更新", "新版本优化了显存占用。", level=level, extra="**标签**: `#vLLM`"),
        encoding="utf-8",
    )
    tool = HistorySearchTool(tmp_path)

    assert len(search(tool, "显存优化")) == 1
    assert len(search(tool, "VLLM")) == 1
    assert search(tool, "机器人") == []


@pytest.mark.parametrize(
    ("title", "summary", "query", "unrelated"),
    [
        ("Яндекс открыл языковую модель", "Компания опубликовала веса.", "языковую модель Яндекс", "Роскомнадзор"),
        ("أرامكو تطلق منصة جديدة", "المنصة متاحة اليوم.", "أرامكو منصة", "النفط"),
        ("اتفاق بين Microsoft وGoogle", "وقّعت الشركتان الاتفاق.", "Google", "OpenAI"),
        ("トヨタがロボットを公開", "ソフトバンクと共同開発した。", "トヨタ ロボット", "ニンテンドー"),
        ("米アップルが新工場を建設", "投資額は50億ドル。", "米", "株"),
        ("삼성전자가 새 메모리를 공개", "전력 소모를 줄였다.", "삼성전자 메모리", "네이버"),
        ("Universität Würzburg testet Roboter", "Der Versuch läuft bis Mai.", "Würzburg", "Tübingen"),
        ("İstanbul", "News", "istanbul", "İzmir"),
        ("istanbul", "News", "I\u0307stanbul", "ıstanbul"),
        ("İzmir", "News", "İzmir", "İstanbul"),
        ("Cafe\u0301", "News", "Café", "Cafe"),
        ("München", "News", "Mu\u0308nchen", "Munchen"),
        ("한글", "News", "\u1112\u1161\u11ab\u1100\u1173\u11af", "한국"),
        ("أول هاتف مطوَّر محليًا", "News", "مطور", "محل"),
        ("هاتف مطور محليا", "News", "محليًا", "محل"),
        ("生成ＡＩの普及", "News", "AI", "AI2"),
        ("OpenAI", "News", "ＯｐｅｎＡＩ", "ＡＩ"),
        ("Ｃ＋＋入門", "News", "C++", "C#"),
        ("Python 3.13", "News", "３．１３", "３．１２"),
        ("שָׁלוֹם", "News", "שלום", "שלט"),
        ("שלום", "News", "שָׁלוֹם", "שָׁלָב"),
        ("Ｘ２", "News", "X2", "X²"),
        ("ＩＴ企業", "News", "ＩＴ", "it"),
        ("आज।दिन", "News", "दिन", "दान"),
        ("দিন", "News", "দিন", "দান"),
        ("हिन्दी", "News", "हिन्दी", "हाथ"),
    ],
    ids=[
        "ru", "ar", "ar-latin-name", "ja", "ja-one-kanji", "ko", "de",
        "tr-dotted-title", "tr-dotted-query", "tr-dotted-unrelated", "fr-nfd", "de-nfd", "ko-nfd",
        "ar-marks-in-digest", "ar-marks-in-query",
        "ja-fullwidth", "fullwidth-query", "cpp", "version",
        "he-marks-in-digest", "he-marks-in-query", "superscript", "fullwidth-stopword",
        "hi-vowel-signs", "bn-vowel-signs", "hi-virama",
    ],
)
def test_search_in_other_languages(tmp_path, title, summary, query, unrelated):
    (tmp_path / "horizon-2026-04-01.md").write_text(story(title, summary), encoding="utf-8")
    tool = HistorySearchTool(tmp_path)

    [result] = search(tool, query)
    assert result["title"].endswith(title)
    assert search(tool, unrelated) == []


@pytest.mark.parametrize("language", LABELS)
def test_indexes_the_localized_tags_line(tmp_path, language):
    item = ContentItem(
        id="rss:example:tagged",
        source_type=SourceType.RSS,
        title="Atlas preview",
        url="https://example.com/atlas",
        published_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
        processing=ProcessingResult(
            classification=ClassificationResult(profile="tech-news", method="source_override"),
            analysis=ContentAnalysis(score=8, reason="Release", summary="Atlas preview", tags=["inference"]),
        ),
    )
    digest = asyncio.run(DailySummarizer().generate_summary([item], "2026-04-01", 1, language=language))
    (tmp_path / f"horizon-2026-04-01-{language}.md").write_text(digest, encoding="utf-8")

    assert len(search(HistorySearchTool(tmp_path), "inference")) == 1


def test_bm25_prioritizes_specific_project_and_title(tmp_path):
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas inference", "Atlas improves batch throughput.", "https://example.com/relevant")
        + story("Inference industry overview", "Inference performance " * 100, "https://example.com/general")
        + story("Hardware performance", "Inference performance is improving.", "https://example.com/hardware"),
        encoding="utf-8",
    )

    results = search(HistorySearchTool(tmp_path), "Atlas inference performance")

    assert results[0]["url"] == "https://example.com/relevant"


def test_bm25_combines_partial_matches_and_breaks_ties_by_date(tmp_path):
    (tmp_path / "horizon-2026-03-31.md").write_text(
        story("Atlas release", "Preview", "https://example.com/old")
        + story("Atlas inference", "Preview", "https://example.com/both"),
        encoding="utf-8",
    )
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas release", "Preview", "https://example.com/new")
        + story("Other release", "Preview", "https://example.com/other"),
        encoding="utf-8",
    )

    results = search(HistorySearchTool(tmp_path), "Atlas inference missing")

    assert [result["url"] for result in results] == [
        "https://example.com/both",
        "https://example.com/new",
        "https://example.com/old",
    ]


def test_version_numbers_do_not_match_unrelated_versions(tmp_path):
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("GPT-5.6 pricing", "GPT-5.6 prices changed.", "https://example.com/gpt")
        + story("Seedance 2.5", "Seedance now accepts 5 images.", "https://example.com/seedance"),
        encoding="utf-8",
    )

    results = search(HistorySearchTool(tmp_path), "GPT-5.6 pricing")

    assert [entry["url"] for entry in results] == ["https://example.com/gpt"]


def test_dates_come_from_filename_and_current_or_future_digests_are_excluded(tmp_path):
    for day in ("2025-01-01", "2026-04-01", "2026-04-02", "2026-04-03"):
        (tmp_path / f"horizon-{day}-en.md").write_text(
            story("Atlas release", "Atlas release notes.", f"https://example.com/{day}"),
            encoding="utf-8",
        )
    (tmp_path / "horizon-2026-02-31.md").write_text("invalid date", encoding="utf-8")

    results = search(HistorySearchTool(tmp_path), "Atlas")

    assert [entry["url"] for entry in results] == ["https://example.com/2026-04-01"]


def test_can_extend_history_window(tmp_path):
    (tmp_path / "horizon-2025-11-01.md").write_text(story("Atlas", "Atlas preview."), encoding="utf-8")
    tool = HistorySearchTool(tmp_path)

    assert search(tool, "Atlas") == []
    assert len(asyncio.run(tool.execute({"query": "Atlas", "days": 365}, before=BEFORE))) == 1


def test_deduplicates_translations_and_excludes_current_url_before_limit(tmp_path):
    original = story("Atlas preview", "Atlas preview.", "https://example.com/atlas")
    (tmp_path / "horizon-2026-04-01-en.md").write_text(original, encoding="utf-8")
    (tmp_path / "horizon-2026-04-01-zh.md").write_text(
        story("Atlas 预览", "Atlas 预览。", "https://example.com/atlas/#section")
        + "".join(story("Atlas extension", "Atlas extension.", f"https://example.com/{i}") for i in range(5)),
        encoding="utf-8",
    )
    tool = HistorySearchTool(tmp_path)

    results = search(tool, "Atlas")
    assert len(results) == 3
    assert len({entry["url"].split("#")[0].rstrip("/") for entry in results}) == 3
    excluded = search(tool, "Atlas", exclude_url="https://example.com/atlas/#new")
    assert len(excluded) == 3
    assert all("/atlas" not in entry["url"] for entry in excluded)


def test_treats_tracking_and_slash_variants_as_the_same_story(tmp_path):
    for day, url in enumerate(
        [
            "https://example.com/atlas/?edition=uk",
            "https://example.com/atlas?utm_source=feed&edition=uk",
            "https://example.com/atlas?edition=us",
            "https://example.com:bad/atlas",
        ],
        start=1,
    ):
        (tmp_path / f"horizon-2026-03-0{day}-en.md").write_text(
            story("Atlas preview", "Atlas preview.", url), encoding="utf-8"
        )
    tool = HistorySearchTool(tmp_path)

    results = search(tool, "Atlas", exclude_url="https://example.com/atlas?edition=uk")

    assert {entry["url"] for entry in results} == {
        "https://example.com/atlas?edition=us",
        "https://example.com:bad/atlas",
    }
    malformed = search(tool, "Atlas", exclude_url="https://example.com:bad/atlas/#section")
    assert "https://example.com:bad/atlas" not in {entry["url"] for entry in malformed}


def test_malformed_link_with_fragment_does_not_break_history_search(tmp_path):
    broken = "https://[::1/atlas#intro"
    valid = "https://example.com/atlas"
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas preview", "First release", broken) + story("Atlas update", "New release", valid),
        encoding="utf-8",
    )
    tool = HistorySearchTool(tmp_path)

    assert {entry["url"] for entry in search(tool, "Atlas")} == {broken, valid}
    [result] = search(tool, "Atlas", exclude_url="https://[::1/atlas/#details")
    assert result["url"] == valid


@pytest.mark.parametrize("path", ["pdf/2409.06203.pdf", "html/2409.06203"])
def test_history_excludes_an_arxiv_paper_linked_in_another_format(tmp_path, path):
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas paper", "Atlas results.", f"https://arxiv.org/{path}"),
        encoding="utf-8",
    )
    tool = HistorySearchTool(tmp_path)

    assert search(tool, "Atlas", exclude_url="https://arxiv.org/abs/2409.06203") == []
    assert len(search(tool, "Atlas", exclude_url="https://arxiv.org/abs/2409.06203v1")) == 1


def test_history_excludes_a_youtube_video_linked_in_another_form(tmp_path):
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas talk", "Atlas results.", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        encoding="utf-8",
    )
    tool = HistorySearchTool(tmp_path)

    assert search(tool, "Atlas", exclude_url="https://youtu.be/dQw4w9WgXcQ?si=abcDEF123") == []
    assert len(search(tool, "Atlas", exclude_url="https://youtu.be/9bZkp7q19f0")) == 1


def test_history_excludes_a_twitter_or_x_post_linked_in_another_form(tmp_path):
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas launch", "Atlas results.", "https://twitter.com/Dev_1/status/42"),
        encoding="utf-8",
    )
    tool = HistorySearchTool(tmp_path)

    assert search(tool, "Atlas", exclude_url="https://mobile.x.com/dev_1/status/42?s=46&t=abc123") == []
    assert len(search(tool, "Atlas", exclude_url="https://x.com/dev_1/status/43")) == 1
    assert len(search(tool, "Atlas", exclude_url="https://x.com/dev_2/status/42")) == 1


def test_bounds_returned_summary_and_handles_missing_archive(tmp_path):
    tool = HistorySearchTool(tmp_path / "missing")
    assert search(tool, "Atlas") == []
    assert not (tmp_path / "missing").exists()
    assert search(HistorySearchTool(), "Atlas") == []

    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas", "Atlas " + "x" * 10000), encoding="utf-8",
    )
    results = search(HistorySearchTool(tmp_path), "Atlas")
    assert len(results[0]["text"].split("Archived summary: ")[1]) == 500


def test_loads_archive_once_for_concurrent_queries(tmp_path, monkeypatch):
    import src.processing.history as history

    (tmp_path / "horizon-2026-04-01.md").write_text(story("Atlas", "Atlas preview."), encoding="utf-8")
    read_entries = history._read_entries
    calls = []

    def record_read(directory):
        calls.append(directory)
        return read_entries(directory)

    monkeypatch.setattr(history, "_read_entries", record_read)
    tool = HistorySearchTool(tmp_path)

    async def queries():
        return await asyncio.gather(*(
            tool.execute({"query": "Atlas"}, before=BEFORE) for _ in range(3)
        ))

    assert all(asyncio.run(queries()))
    assert calls == [tmp_path]


@pytest.mark.parametrize("arguments", [{"query": " "}, {"query": "Atlas", "days": 0}, {"query": "Atlas", "days": True}])
def test_rejects_invalid_tool_arguments(tmp_path, arguments):
    with pytest.raises(ValueError):
        asyncio.run(HistorySearchTool(tmp_path).execute(arguments))


def test_registry_uses_current_item_context_instead_of_model_supplied_exclusions(tmp_path):
    (tmp_path / "horizon-2026-04-01.md").write_text(
        story("Atlas preview", "Atlas preview.")
        + story("Atlas earlier release", "Atlas release.", "https://example.com/earlier"),
        encoding="utf-8",
    )
    (tmp_path / "horizon-2026-04-03.md").write_text(
        story("Atlas later release", "Atlas release.", "https://example.com/later"), encoding="utf-8",
    )
    result = asyncio.run(ToolRegistry(tmp_path).execute(
        "tool-1", "background", "history_search", {"query": "Atlas", "before": "2099-01-01"},
        current_item=SimpleNamespace(
            url="https://example.com/story",
            published_at=datetime(2026, 4, 2, tzinfo=timezone.utc),
        ),
    ))

    assert result.tool == "history_search"
    assert [entry["url"] for entry in result.results] == ["https://example.com/earlier"]


def test_archived_summary_drops_line_start_escapes(tmp_path):
    summary = "2026\\. Atlas ships.\n\\- faster"
    (tmp_path / "horizon-2026-04-01-en.md").write_text(story("Atlas", summary), encoding="utf-8")

    results = search(HistorySearchTool(tmp_path), "Atlas")

    assert "2026. Atlas ships.\n- faster" in results[0]["text"]
