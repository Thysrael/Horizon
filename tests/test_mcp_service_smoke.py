from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from src.models import (
    AIConfig,
    ClassificationResult,
    Comment,
    Config,
    ContentAnalysis,
    ContentArtifact,
    ContentBlock,
    ContentItem,
    DigestConfig,
    ProcessingConfig,
    ProcessingResult,
    ProfileSettingsConfig,
    SourcesConfig,
    SourceType,
    TwitterConfig,
)
from src.ai.summarizer import DailySummarizer
from src.ai.enricher import EnrichmentBatchResult
from src.mcp import horizon_adapter
from src.mcp.server import hz_get_metrics
from src.mcp.errors import HorizonMcpError
from src.mcp.service import HorizonPipelineService
from src.orchestrator import HorizonOrchestrator
from src.processing.filtering import BalancedDigestResult
from src.processing.selection import FilteringPipelineResult
from src.scrapers.collector import FetchReport, SourceCollector, SourceFetchOutcome
from src.scrapers.twitter import TwitterScraper
from src.services.webhook import WebhookDeliveryResult, WebhookDeliveryStatus
from src.processing import ProfileRegistry


PROFILES = ProfileRegistry.load(
    Path(__file__).resolve().parents[1] / "profiles", "tech-news"
)


def make_item(item_id: str, score: float | None = None) -> ContentItem:
    item = ContentItem(
        id=item_id,
        source_type=SourceType.RSS,
        title=f"Item {item_id}",
        url=f"https://example.com/{item_id}",
        content="content",
        author="tester",
        published_at=datetime.now(timezone.utc),
        profile="tech-news",
        processing=ProcessingResult(
            classification=ClassificationResult(
                profile="tech-news", method="source_override"
            ),
            analysis=(
                ContentAnalysis(score=score, reason="test", summary=item_id)
                if score is not None
                else None
            ),
        ),
    )
    return item


def test_validate_config_smoke(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    config_path = tmp_path / "config.json"
    config_path.write_text(
        (repo_root / "data" / "config.example.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    result = asyncio.run(
        service.validate_config(
            horizon_path=str(repo_root),
            config_path=str(config_path),
            check_env=False,
        )
    )

    assert result["config_path"] == str(config_path.resolve())
    assert result["enabled_sources"]
    assert result["missing_env"] == []


def test_validate_config_checks_model_list_keys(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HZ_TEST_FIRST", "configured")
    monkeypatch.delenv("HZ_TEST_BACKUP", raising=False)
    models = [
        {"provider": "openai", "model": "primary", "api_key_env": "HZ_TEST_FIRST"},
        {"provider": "openai", "model": "backup", "api_key_env": "HZ_TEST_BACKUP"},
    ]
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"ai": {"models": models}, "sources": {}}))
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    result = asyncio.run(service.validate_config(
        horizon_path=str(Path(__file__).resolve().parents[1]),
        config_path=str(path),
        check_env=True,
    ))
    assert result["ai"]["model"] == "primary"
    assert result["missing_env"] == ["HZ_TEST_BACKUP"]


def test_zhihu_key_only_required_for_selected_targets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("HZ_TEST_KEY", "configured")
    monkeypatch.setenv("ZHIHU_ACCESS_SECRET", "")
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "HZ_TEST_KEY"},
        "sources": {"zhihu": [{"type": "hot_list"}]},
    }))
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")

    def missing(source):
        result = asyncio.run(service.validate_config(
            horizon_path=str(Path(__file__).resolve().parents[1]), config_path=str(path), sources=[source],
        ))
        return result["missing_env"]

    assert missing("zhihu") == ["ZHIHU_ACCESS_SECRET"]
    assert missing("hackernews") == []
    monkeypatch.setenv("ZHIHU_ACCESS_SECRET", "configured")
    assert missing("zhihu") == []


@pytest.mark.parametrize("as_fallback", [False, True])
def test_validate_config_checks_azure_endpoint(tmp_path: Path, monkeypatch, as_fallback) -> None:
    monkeypatch.setenv("HZ_TEST_KEY", "configured")
    monkeypatch.delenv("HZ_TEST_ENDPOINT", raising=False)
    azure = {
        "provider": "azure",
        "model": "deployment",
        "api_key_env": "HZ_TEST_KEY",
        "azure_endpoint_env": "HZ_TEST_ENDPOINT",
        "api_version": "2024-10-21",
    }
    ai = azure
    if as_fallback:
        ai = {"models": [
            {"provider": "openai", "model": "primary", "api_key_env": "HZ_TEST_KEY"},
            azure,
            {**azure, "model": "other-deployment"},
        ]}
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"ai": ai, "sources": {}}))
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")

    def missing_env(check_env=True):
        result = asyncio.run(service.validate_config(
            horizon_path=str(Path(__file__).resolve().parents[1]),
            config_path=str(path),
            check_env=check_env,
        ))
        return result["missing_env"]

    assert missing_env() == ["HZ_TEST_ENDPOINT"]
    assert missing_env(check_env=False) == []
    monkeypatch.setenv("HZ_TEST_ENDPOINT", "https://example.openai.azure.com")
    assert missing_env() == []


@pytest.mark.parametrize("overrides", [
    {"sources": {"telegram": {"channels": [{"channel": "news", "profile": ["tech-news", "missing-profile"]}]}}},
    {"processing": {"profile_settings": {"missing-profile": {"threshold": 7}}}},
    {"digest": {"profile_order": ["missing-profile"]}},
    {"digest": {
        "group_by": "profile",
        "category_groups": {"tech": {"limit": 1, "categories": ["tech-news", "missing-profile"]}},
    }},
])
def test_validate_config_rejects_unknown_profile_references(tmp_path: Path, overrides) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    config = {
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {},
        **overrides,
    }
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    with pytest.raises(HorizonMcpError) as exc_info:
        asyncio.run(
            service.validate_config(
                horizon_path=str(repo_root),
                config_path=str(config_path),
                check_env=False,
            )
        )

    assert exc_info.value.code == "HZ_CONFIG_INVALID"
    assert "missing-profile" in exc_info.value.details["error"]


def test_get_effective_config_can_filter_sources(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    config_path = tmp_path / "config.json"
    config_path.write_text(
        (repo_root / "data" / "config.example.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    result = service.get_effective_config(
        horizon_path=str(repo_root),
        config_path=str(config_path),
        sources=["rss"],
    )

    assert result["selected_sources"] == ["rss"]
    assert result["config"]["sources"]["github"] == []
    assert result["config"]["sources"]["rss"]


def test_get_effective_config_redacts_expanded_query_and_header_secrets(
    tmp_path: Path, monkeypatch
) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    config = json.loads((repo_root / "data" / "config.example.json").read_text(encoding="utf-8"))
    config["sources"]["rss"][0]["url"] = "https://example.com/feed?key=${FEED_TOKEN}&view=full"
    config["sources"]["rss"][1]["url"] = "https://${URL_USER}:${URL_PASSWORD}@example.com/private"
    config["webhook"]["headers"] = "Authorization: Bearer ${AUTH_TOKEN}\nX-Trace: useful"
    config["webhook"]["request_body"] = {"api_key": "${BODY_KEY}", "message": "useful"}
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("FEED_TOKEN", "feed-secret")
    monkeypatch.setenv("AUTH_TOKEN", "header-secret")
    monkeypatch.setenv("BODY_KEY", "body-secret")
    monkeypatch.setenv("URL_USER", "private-user")
    monkeypatch.setenv("URL_PASSWORD", "private-password")

    result = HorizonPipelineService(runs_root=tmp_path / "runs").get_effective_config(
        horizon_path=str(repo_root), config_path=str(config_path)
    )
    rendered = json.dumps(result)

    assert "feed-secret" not in rendered
    assert "header-secret" not in rendered
    assert "body-secret" not in rendered
    assert "private-user" not in rendered
    assert "private-password" not in rendered
    assert result["config"]["sources"]["rss"][0]["url"] == (
        "https://example.com/feed?key=%3Credacted%3E&view=full"
    )
    assert result["config"]["sources"]["rss"][1]["url"] == "https://<redacted>@example.com/private"
    assert result["config"]["webhook"]["headers"] == "Authorization: <redacted>\nX-Trace: useful"
    assert result["config"]["webhook"]["request_body"] == {
        "api_key": "<redacted>",
        "message": "useful",
    }
    assert result["config"]["ai"]["api_key_env"] == "OPENAI_API_KEY"


def test_metrics_tool_smoke() -> None:
    result = hz_get_metrics()

    assert result["ok"] is True
    assert result["tool"] == "hz_get_metrics"


@pytest.fixture
def pipeline_config(tmp_path: Path, monkeypatch) -> dict[str, str]:
    monkeypatch.setattr("src.mcp.service.load_environment", lambda _: {})
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({
        "ai": {"provider": "openai", "model": "test", "api_key_env": "TEST_API_KEY"},
        "sources": {},
    }), encoding="utf-8")
    return {
        "horizon_path": str(Path(__file__).resolve().parents[1]),
        "config_path": str(config_path),
    }


@pytest.mark.parametrize("method", ["fetch_items", "run_pipeline"])
@pytest.mark.parametrize(
    "configured, override, expected",
    [
        (96, {}, 96),
        (96, {"hours": 6}, 6),
        (None, {}, 24),
        (0, {}, None),
        (0, {"hours": 6}, 6),
        (96, {"hours": 0}, None),
    ],
)
def test_mcp_collection_window(
    tmp_path, monkeypatch, pipeline_config, method, configured, override, expected
):
    from src.mcp import server

    config_path = Path(pipeline_config["config_path"])
    config = json.loads(config_path.read_text())
    if configured is not None:
        config["collection"] = {"time_window_hours": configured}
    config_path.write_text(json.dumps(config), encoding="utf-8")
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    monkeypatch.setattr(server, "service", service)
    fetch = AsyncMock(return_value=FetchReport([]))
    monkeypatch.setattr(SourceCollector, "fetch", fetch)

    # An empty source result avoids model calls while exercising both the service
    # and the public MCP tool's real argument defaults and run metadata.
    arguments = {**pipeline_config, **override}
    tool = getattr(server, f"hz_{method}")
    if expected is None:
        with pytest.raises(HorizonMcpError, match="hours must be greater than 0") as exc:
            asyncio.run(getattr(service, method)(**arguments))
        assert exc.value.code == "HZ_INVALID_INPUT"
        result = asyncio.run(tool(**arguments))
        assert result["ok"] is False
        assert result["error"]["code"] == "HZ_INVALID_INPUT"
        fetch.assert_not_called()
        return

    response = asyncio.run(getattr(service, method)(**arguments))
    assert response["meta"]["hours"] == expected
    result = asyncio.run(tool(**arguments))
    assert result["ok"] is True
    assert result["data"]["meta"]["hours"] == expected
    assert fetch.await_count == 2
    for call in fetch.await_args_list:
        seconds = (datetime.now(timezone.utc) - call.args[0]).total_seconds()
        assert abs(seconds - expected * 3600) < 5


def test_disabled_github_sources_do_not_trigger_token_warning(tmp_path, pipeline_config, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    path = Path(pipeline_config["config_path"])
    config = json.loads(path.read_text())
    config["sources"]["github"] = [{"type": "user_events", "username": "alice", "enabled": False}]
    path.write_text(json.dumps(config))

    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    result = asyncio.run(service.validate_config(**pipeline_config))

    assert "github" not in result["enabled_sources"]
    assert not any("GITHUB_TOKEN" in warning for warning in result["warnings"])


@pytest.mark.parametrize("stage,code", [
    ("unknown", "HZ_INVALID_STAGE"),
    ("", "HZ_INVALID_STAGE"),
    ("raw", "HZ_STAGE_NOT_FOUND"),
])
def test_stage_errors_match_across_read_and_pipeline_tools(tmp_path, pipeline_config, stage, code):
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    run_id = service.run_store.create_run()
    with pytest.raises(HorizonMcpError) as read_error:
        service.get_run_stage(run_id, stage)
    assert read_error.value.code == code

    for tool in (service.score_items, service.filter_items, service.enrich_items, service.generate_summary):
        with pytest.raises(HorizonMcpError) as exc:
            asyncio.run(tool(run_id, source_stage=stage, **pipeline_config))
        assert exc.value.code == code
        assert exc.value.details == read_error.value.details


def test_pipeline_counts_before_merging_but_scores_only_unique_items(
    tmp_path, monkeypatch, pipeline_config
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    story = make_item("item-1", score=9)
    duplicate = story.model_copy(update={"id": "item-2", "source_type": SourceType.HACKERNEWS})
    report = FetchReport([
        SourceFetchOutcome("RSS Feeds", "success", [story]),
        SourceFetchOutcome("Hacker News", "success", [duplicate]),
        SourceFetchOutcome("GitHub", "failure", error="down"),
    ])
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))
    monkeypatch.setattr(HorizonOrchestrator, "analyze_items", AsyncMock(side_effect=lambda items: items))

    result = asyncio.run(service.run_pipeline(**pipeline_config, enrich=False, languages=["en", "zh"]))

    run_id = result["run_id"]
    fetch = result["fetch"]
    assert fetch["fetch_status"] == "partial_failure"
    assert fetch["raw_before_merge"] == fetch["fetch_report"]["item_count"] == 2
    assert fetch["fetched"] == result["score"]["scored"] == 1
    assert Path(fetch["artifact"]) == service.run_store.run_dir(run_id) / "raw_items.json"
    assert [item["id"] for item in service.run_store.load_items(run_id, "raw")] == ["item-1"]
    assert [summary["total_fetched"] for summary in result["summaries"]] == [2, 2]

    resumed = asyncio.run(service.generate_summary(run_id, **pipeline_config))
    assert resumed["total_fetched"] == 2


def test_mcp_excludes_before_fetch_checkpoint_and_after_routing(tmp_path, monkeypatch, pipeline_config):
    path = Path(pipeline_config["config_path"])
    config = json.loads(path.read_text())
    config["collection"] = {"filters": {"exclude_authors": ["muted"]}}
    config["processing"] = {"profile_settings": {"tech-news": {"filters": {"exclude_keywords": ["NFT"]}}}}
    path.write_text(json.dumps(config))
    muted, fixed, auto, kept = (make_item(key) for key in ("muted", "fixed", "auto", "kept"))
    muted.author = "muted"
    fixed.title = auto.title = kept.title = "NFT markets"
    auto.profile = None
    kept.profile = "finance-news"
    report = FetchReport([SourceFetchOutcome("RSS", "success", [muted, fixed, auto, kept])])
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))
    client = AsyncMock()
    client.complete.side_effect = [
        '{"profile":"tech-news","confidence":1,"reason":"tech"}',
        '{"score":8,"reason":"markets","summary":"Market update"}',
    ]
    monkeypatch.setattr("src.orchestrator.create_ai_client", lambda _: client)
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    fetch = asyncio.run(service.fetch_items(**pipeline_config))
    run_id = fetch["run_id"]
    assert (fetch["raw_before_merge"], fetch["fetched"]) == (4, 2)
    assert [row["id"] for row in service.run_store.load_items(run_id, "raw")] == ["auto", "kept"]
    score = asyncio.run(service.score_items(run_id))
    assert score["scored"] == 1 and client.complete.await_count == 2
    assert [row["id"] for row in service.run_store.load_items(run_id, "scored")] == ["kept"]


def test_summary_defaults_to_config_then_reads_last_generated_language(tmp_path, monkeypatch, pipeline_config):
    from src.mcp import server

    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    monkeypatch.setattr(server, "service", service)
    run_id = service.run_store.create_run()
    service.run_store.save_items(run_id, "filtered", [])
    path = Path(pipeline_config["config_path"])
    config = json.loads(path.read_text())
    config["ai"]["languages"] = ["ru", "en"]
    path.write_text(json.dumps(config))

    result = asyncio.run(server.hz_generate_summary(run_id, **pipeline_config))
    assert result["data"]["language"] == "ru"
    assert server.hz_get_run_summary(run_id)["data"]["language"] == "ru"
    asyncio.run(service.generate_summary(run_id, language="en", **pipeline_config))
    assert service.get_run_summary(run_id)["language"] == "en"
    assert service.get_run_summary(run_id, "ru")["language"] == "ru"


def test_preview_clears_the_published_path_of_the_previous_summary(tmp_path, pipeline_config):
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    run_id = service.run_store.create_run()
    service.run_store.save_items(run_id, "filtered", [])

    published = asyncio.run(
        service.generate_summary(run_id, language="en", save_to_horizon_data=True, **pipeline_config)
    )
    assert published["meta"]["summary_published_path"] == published["published_path"]
    asyncio.run(service.generate_summary(run_id, language="zh", **pipeline_config))

    meta = service.get_run_meta(run_id)["meta"]
    assert (meta["summary_language"], meta["summary_published_path"]) == ("zh", None)
    assert Path(published["published_path"]).is_file()


def test_workspace_environment_isolated_across_pipeline_calls(tmp_path, monkeypatch):
    from src.ai.client import _resolve_api_key
    from src.common.environment import getenv

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".cursor").mkdir()
    (tmp_path / ".cursor/mcp.secrets.json").write_text('{"HZ_TEST_KEY":"unrelated"}')
    for key in ("HORIZON_MCP_SECRETS_PATH", "PYTHON_DOTENV_DISABLED", "HZ_TEST_KEY", "HZ_TEST_COLOR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HZ_TEST_HOST", "host")
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    for name in ("red", "blue", "empty"):
        root = tmp_path / name
        (root / "data").mkdir(parents=True)
        (root / "data/config.json").write_text(json.dumps({
            "ai": {"provider": "openai", "model": name, "api_key_env": "HZ_TEST_KEY"},
            "processing": {"profiles_dir": str(Path(__file__).resolve().parents[1] / "profiles")},
            "sources": {},
        }))
        if name != "empty":
            (root / ".env").write_text(f"HZ_TEST_COLOR={name}\nHZ_TEST_HOST=local\n")
            (root / "data/mcp.secrets.json").write_text(json.dumps({
                "HZ_TEST_KEY": name, "HZ_TEST_COLOR": "shadowed",
            }))

    async def collect(orchestrator, since):
        await asyncio.sleep(0)  # Interleave the two workspaces before reading any settings.
        model = orchestrator.config.ai
        assert await asyncio.to_thread(_resolve_api_key, model) == model.model
        assert getenv("HZ_TEST_COLOR") == model.model
        assert getenv("HZ_TEST_HOST") == "host"
        assert "HZ_TEST_COLOR" not in os.environ and "HZ_TEST_KEY" not in os.environ
        return FetchReport([]), []

    monkeypatch.setattr(HorizonOrchestrator, "collect_for_digest", collect)

    async def run():
        await asyncio.gather(
            service.run_pipeline(horizon_path="red"),
            service.fetch_items(horizon_path="blue"),
        )
        await service.fetch_items(horizon_path="red")
        assert getenv("HZ_TEST_KEY") is None
        result = await service.validate_config(horizon_path="empty")
        assert result["missing_env"] == ["HZ_TEST_KEY"]
        existing = service.run_store.create_run("existing")
        with pytest.raises(HorizonMcpError, match="HZ_RUN_ID_EXISTS"):
            await service.fetch_items(horizon_path="blue", run_id=existing)
        assert getenv("HZ_TEST_COLOR") is None

    asyncio.run(run())


def test_stages_reuse_fetch_paths_unless_overridden(tmp_path, monkeypatch, pipeline_config):
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=FetchReport([])))
    result = asyncio.run(service.fetch_items(**pipeline_config))
    run_id = result["run_id"]
    other = tmp_path / "other"
    (other / "data").mkdir(parents=True)
    default = other / "data/config.json"
    default.write_bytes(Path(pipeline_config["config_path"]).read_bytes())
    monkeypatch.setenv("HORIZON_PATH", str(other))

    def paths(workspace=None, config=None):
        _, ctx = service._load_stage_items(run_id, "raw", workspace, config)
        return ctx.horizon_path, ctx.config_path

    original = Path(pipeline_config["horizon_path"])
    custom = Path(pipeline_config["config_path"])
    assert paths(config=str(default)) == (original, default)
    assert paths(str(other)) == (other, default)
    assert paths(str(original)) == paths() == (original, custom)
    assert asyncio.run(service.generate_summary(run_id))["language"] == "en"


@pytest.mark.parametrize("partial", [False, True])
def test_pipeline_reuses_setup_only_within_one_run(tmp_path, monkeypatch, pipeline_config, partial) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    config_path = Path(pipeline_config["config_path"])
    config = json.loads(config_path.read_text())
    config["ai"]["languages"] = ["en", "zh"]
    config_path.write_text(json.dumps(config))
    load = Mock(wraps=horizon_adapter.load_config)
    build = Mock(wraps=HorizonOrchestrator)
    profiles = Mock(wraps=ProfileRegistry.from_config)
    read_stage = Mock(wraps=service.run_store.load_items)
    monkeypatch.setattr(service.run_store, "load_items", read_stage)
    monkeypatch.setattr("src.mcp.service.load_config", load)
    monkeypatch.setattr("src.mcp.service.HorizonOrchestrator", build)
    monkeypatch.setattr(ProfileRegistry, "from_config", profiles)

    async def fetch(collector, since):
        # A config edit during collection should only take effect on the next call.
        config["ai"]["languages"] = ["zh"]
        config["processing"] = {"profile_settings": {"tech-news": {"threshold": 10}}}
        config_path.write_text(json.dumps(config))
        return FetchReport([SourceFetchOutcome("RSS Feeds", "success", [make_item("story", score=9)])])

    monkeypatch.setattr(SourceCollector, "fetch", fetch)
    monkeypatch.setattr(HorizonOrchestrator, "analyze_items", AsyncMock(side_effect=lambda items: items))

    async def enrich(orchestrator, items):
        for lang in orchestrator.config.ai.languages:
            if partial and lang == "zh":
                continue
            items[0].processing.artifacts[lang] = ContentArtifact(language=lang, title="Story")
        if partial:
            return EnrichmentBatchResult(partial=[("story", "zh: translation failed")])
        return EnrichmentBatchResult(succeeded_ids=["story"])

    monkeypatch.setattr(HorizonOrchestrator, "enrich_items", enrich)

    result = asyncio.run(service.run_pipeline(**pipeline_config, save_to_horizon_data=True))

    assert (load.call_count, build.call_count, profiles.call_count) == (1, 1, 1)
    read_stage.assert_not_called()
    assert result["filter"]["kept"] == 1
    assert result["enrich"]["partial"] == int(partial)
    assert [s["language"] for s in result["summaries"]] == (["en"] if partial else ["en", "zh"])
    assert all(Path(s["published_path"]).is_file() for s in result["summaries"])
    for summary in result["summaries"]:
        assert "  \n> ⏱\ufe0e " in summary["preview"]
        assert " tokens · " not in summary["preview"]
    run_id = result["run_id"]
    assert service.run_store.latest_stage(run_id) == "enriched"

    rerun = asyncio.run(service.filter_items(run_id, **pipeline_config))
    read_stage.assert_called_once_with(run_id, "scored")
    assert rerun["kept"] == 0
    assert (load.call_count, build.call_count, profiles.call_count) == (2, 2, 2)
    assert service.run_store.latest_stage(run_id) == "filtered"


@pytest.mark.parametrize("outcomes", [
    [],
    [SourceFetchOutcome("RSS Feeds", "empty")],
    [SourceFetchOutcome("RSS Feeds", "empty"), SourceFetchOutcome("GitHub", "failure", error="down")],
])
def test_pipeline_stops_normally_without_new_content(
    tmp_path, monkeypatch, pipeline_config, outcomes
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    report = FetchReport(outcomes)
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))
    monkeypatch.setattr(HorizonOrchestrator, "analyze_items", AsyncMock(side_effect=AssertionError()))

    result = asyncio.run(service.run_pipeline(**pipeline_config, save_to_horizon_data=True))

    assert result["fetch"]["fetch_status"] == report.status
    assert result["fetch"]["fetched"] == 0
    assert result["score"] is result["filter"] is result["enrich"] is None
    assert result["summaries"] == []
    assert service.run_store.latest_stage(result["run_id"]) == "raw"
    assert not list((tmp_path / "summaries").glob("*.md"))


def test_pipeline_distinguishes_failed_sources_from_an_empty_fetch(
    tmp_path, monkeypatch, pipeline_config
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "failure", error="unavailable")])
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))

    with pytest.raises(HorizonMcpError) as exc:
        asyncio.run(service.run_pipeline(**pipeline_config))

    assert exc.value.code == "HZ_FETCH_FAILED"
    run_id = exc.value.details["run_id"]
    assert exc.value.details["fetch_report"] == report.to_dict()
    assert service.run_store.load_meta(run_id)["fetch_report"] == report.to_dict()
    assert service.run_store.latest_stage(run_id) == "raw"
    fetch = asyncio.run(service.fetch_items(**pipeline_config))
    assert fetch["fetch_status"] == "failure"
    assert fetch["fetch_report"] == report.to_dict()
    with pytest.raises(HorizonMcpError, match="HZ_EMPTY_INPUT"):
        asyncio.run(service.score_items(fetch["run_id"], **pipeline_config))


def test_fetch_items_reports_run_id_collision_without_replacing_existing_run(
    tmp_path: Path, monkeypatch
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    run_id = service.run_store.create_run("run-existing")
    service.run_store.save_items(run_id, "raw", [{"id": "original"}])

    monkeypatch.setattr(
        service,
        "_build_context",
        lambda **kwargs: (SimpleNamespace(environment={}), ["rss"], []),
    )
    monkeypatch.setattr(service, "_orchestrator", lambda ctx: object())

    with pytest.raises(HorizonMcpError, match="HZ_RUN_ID_EXISTS"):
        asyncio.run(service.fetch_items(hours=6, run_id=run_id))

    assert service.run_store.load_items(run_id, "raw") == [{"id": "original"}]


def test_fetch_items_includes_fetch_report_in_response_and_metadata(
    tmp_path: Path, monkeypatch, pipeline_config
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    report = FetchReport([
        SourceFetchOutcome("RSS Feeds", "success", [make_item("item-1")]),
        SourceFetchOutcome("GitHub", "failure", error="RuntimeError: down"),
    ])
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))

    result = asyncio.run(service.fetch_items(hours=6, **pipeline_config))

    assert result["fetch_status"] == "partial_failure"
    assert result["fetch_report"]["failed"] == 1
    assert result["fetch_report"]["sources"][1]["source"] == "GitHub"
    assert result["meta"]["fetch_status"] == "partial_failure"
    assert service.run_store.load_meta(result["run_id"])["fetch_report"] == result["fetch_report"]


def test_filter_items_uses_public_filtering_pipeline_api(tmp_path: Path, monkeypatch) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    service.run_store.create_run("run-topic-dedup")

    monkeypatch.setattr(
        service,
        "_load_stage_items",
        lambda **kwargs: (
            [make_item("item-1", score=9.0), make_item("item-2", score=8.0)],
            SimpleNamespace(environment={}, config=SimpleNamespace(ai=SimpleNamespace(provider="openai"))),
        ),
    )

    class FakeOrchestrator:
        async def select_digest_items(self, items, **kwargs):  # type: ignore[no-untyped-def]
            assert kwargs == {"threshold": None, "topic_dedup": True, "log": False}
            kept = items[:1]
            return FilteringPipelineResult(
                threshold_count=2,
                topic_dedup_count=1,
                eligible_count=1,
                balanced_digest=BalancedDigestResult(items=kept),
            )

    monkeypatch.setattr(service, "_orchestrator", lambda ctx: FakeOrchestrator())

    result = asyncio.run(service.filter_items(run_id="run-topic-dedup", topic_dedup=True))

    assert result["kept"] == 1
    assert result["removed_by_topic_dedup"] == 1
    assert service.run_store.load_items("run-topic-dedup", "filtered")[0]["id"] == "item-1"


def test_filter_items_applies_balanced_digest(tmp_path: Path, monkeypatch) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    service.run_store.create_run("run-balanced")
    monkeypatch.setattr(
        service,
        "_load_stage_items",
        lambda **kwargs: (
            [make_item("item-1", score=9.0), make_item("item-2", score=8.0)],
            SimpleNamespace(environment={}),
        ),
    )

    class FakeOrchestrator:
        async def select_digest_items(self, items, **kwargs):  # type: ignore[no-untyped-def]
            assert kwargs == {"threshold": None, "topic_dedup": False, "log": False}
            kept = items[:1]
            return FilteringPipelineResult(
                threshold_count=2,
                topic_dedup_count=2,
                eligible_count=2,
                balanced_digest=BalancedDigestResult(
                    items=kept,
                    enabled=True,
                    group_counts={"other": 1},
                ),
            )

    monkeypatch.setattr(service, "_orchestrator", lambda ctx: FakeOrchestrator())

    result = asyncio.run(
        service.filter_items(run_id="run-balanced", topic_dedup=False)
    )

    assert result["kept"] == 1
    assert result["removed_by_balanced_digest"] == 1
    assert result["balanced_digest_enabled"] is True
    assert result["group_counts"] == {"other": 1}


def test_filter_items_matches_native_filtering_pipeline(tmp_path: Path, monkeypatch) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    service.run_store.create_run("run-parity")
    config = Config(
        ai=AIConfig(provider="openai", model="test", api_key_env="TEST_API_KEY"),
        digest=DigestConfig(max_items=1),
        processing=ProcessingConfig(
            profile_settings={
                "tech-news": ProfileSettingsConfig(threshold=7.0)
            }
        ),
        sources=SourcesConfig(),
    )
    items = [
        make_item("mid", score=8.0),
        make_item("top", score=10.0),
        make_item("low", score=6.0),
        make_item("second", score=9.0),
    ]

    client = AsyncMock()
    client.complete.return_value = '{"duplicates": [[0, 1]]}'
    monkeypatch.setattr("src.orchestrator.create_ai_client", lambda config: client)
    orchestrator = HorizonOrchestrator(config, SimpleNamespace(), profiles=PROFILES)
    native_result = asyncio.run(
        orchestrator.select_digest_items(
            [item.model_copy(deep=True) for item in items], topic_dedup=True, log=False
        )
    )
    monkeypatch.setattr(
        service,
        "_load_stage_items",
        lambda **kwargs: (
            items,
            SimpleNamespace(
                environment={},
                horizon_path=Path(__file__).resolve().parents[1],
                config_path=tmp_path / "config.json",
                config=config,
            ),
        ),
    )
    monkeypatch.setattr("src.mcp.service.make_storage", lambda config_path: object())

    mcp_result = asyncio.run(service.filter_items(run_id="run-parity"))

    assert [item.id for item in native_result.items] == ["top"]
    assert native_result.threshold_count == 3
    assert native_result.topic_dedup_count == 2
    assert native_result.topic_dedup_removed == 1
    assert mcp_result["kept"] == len(native_result.items)
    assert mcp_result["removed_by_topic_dedup"] == native_result.topic_dedup_removed
    assert mcp_result["removed_by_balanced_digest"] == (
        native_result.topic_dedup_count - len(native_result.items)
    )
    assert mcp_result["balanced_digest_enabled"] == native_result.balanced_digest.enabled
    assert mcp_result["group_counts"] == native_result.balanced_digest.group_counts
    assert [
        item["id"] for item in service.run_store.load_items("run-parity", "filtered")
    ] == [item.id for item in native_result.items]


def test_filter_items_counts_reanalysis_before_quotas(tmp_path, monkeypatch) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    run_id = service.run_store.create_run("run-reanalysis")
    config = Config(
        ai=AIConfig(provider="openai", model="test", api_key_env="TEST_API_KEY"),
        sources=SourcesConfig(twitter=TwitterConfig(fetch_reply_text=True)),
        digest=DigestConfig(max_items=1),
        processing=ProcessingConfig(profile_settings={"tech-news": ProfileSettingsConfig(threshold=7)}),
    )
    tweet = make_item("tweet", score=10)
    tweet.source_type = SourceType.TWITTER
    items = [tweet, make_item("kept", score=9), make_item("over-quota", score=8)]
    orchestrator = HorizonOrchestrator(config, SimpleNamespace(), profiles=PROFILES)
    orchestrator.ai_client = AsyncMock()
    orchestrator.ai_client.complete.return_value = '{"score": 7.5, "reason": "reply", "summary": "updated"}'
    monkeypatch.setattr(TwitterScraper, "fetch_replies_for_item", AsyncMock(return_value=[Comment(text="reply")]))
    ctx = SimpleNamespace(environment={}, config=config)
    monkeypatch.setattr(service, "_load_stage_items", lambda **kwargs: (items, ctx))
    monkeypatch.setattr(service, "_orchestrator", lambda ctx: orchestrator)

    result = asyncio.run(service.filter_items(run_id=run_id, threshold=8, topic_dedup=False))

    orchestrator.ai_client.complete.assert_awaited_once()
    assert tweet.processing.analysis.score == 7.5
    assert result["removed_by_topic_dedup"] == 0
    assert result["removed_after_reanalysis"] == result["meta"]["reanalysis_filtered_count"] == 1
    assert result["removed_by_balanced_digest"] == result["meta"]["balanced_digest_removed"] == 1
    assert [item["id"] for item in service.run_store.load_items(run_id, "filtered")] == ["kept"]


def test_generate_summary_persists_informative_empty_summary(tmp_path: Path) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    service.run_store.create_run("run-empty")
    service.run_store.save_items("run-empty", "raw", [make_item("low").model_dump(mode="json")])
    service.run_store.save_items("run-empty", "filtered", [])

    result = asyncio.run(
        service.generate_summary(
            run_id="run-empty", language="en",
            horizon_path=str(Path(__file__).resolve().parents[1]),
            config_path="data/config.example.json",
        )
    )

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    expected = asyncio.run(
        DailySummarizer().generate_summary([], date_str, 1, language="en")
    )
    persisted = Path(result["summary_path"]).read_text(encoding="utf-8")

    assert result["source_stage"] == "filtered"
    assert result["items_used"] == 0
    assert persisted == expected
    assert result["preview"] == expected[:1200]


@pytest.mark.parametrize("created_at, expected", [
    ("2026-12-01T23:30:00+00:00", "2026-12-01"),
    (None, None),
])
def test_summary_is_dated_by_its_run(tmp_path, pipeline_config, created_at, expected) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    run_id = service.run_store.create_run()
    service.run_store.save_items(run_id, "filtered", [])
    service.run_store.update_meta(run_id, {"created_at": created_at})
    today = datetime.now(timezone.utc).date().isoformat()

    result = asyncio.run(service.generate_summary(run_id, save_to_horizon_data=True, **pipeline_config))

    date = expected or today
    assert Path(result["published_path"]).name == f"horizon-{date}-en.md"
    assert date in result["preview"].splitlines()[0]


def test_generate_summary_requires_a_saved_stage(tmp_path: Path) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    run_id = service.run_store.create_run()

    with pytest.raises(HorizonMcpError) as exc:
        asyncio.run(service.generate_summary(run_id))

    assert exc.value.code == "HZ_STAGE_NOT_FOUND"


@pytest.mark.parametrize("order,expected", [
    ([], ["Technology Blog", "Financial News", "Technology News"]),
    (["tech-news"], ["Technology News", "Financial News", "Technology Blog"]),
])
def test_summary_profile_order_matches_publisher(tmp_path, order, expected) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    run_id = service.run_store.create_run()
    config = Config(
        ai=AIConfig(provider="openai", model="test", api_key_env="TEST_API_KEY"),
        sources=SourcesConfig(),
        digest=DigestConfig(profile_order=order),
    )
    path = tmp_path / "config.json"
    path.write_text(config.model_dump_json(), encoding="utf-8")
    items = [make_item(profile, 8) for profile in ("tech-blog", "finance-news", "tech-news")]
    for item in items:
        item.processing.classification.profile = item.id
    service.run_store.save_items(run_id, "filtered", [item.model_dump(mode="json") for item in items])

    result = asyncio.run(service.generate_summary(
        run_id, language="en", horizon_path=str(Path(__file__).resolve().parents[1]), config_path=str(path)
    ))
    markdown = Path(result["summary_path"]).read_text(encoding="utf-8")
    publisher = HorizonOrchestrator(config, SimpleNamespace(), profiles=PROFILES).publisher
    groups = publisher.summarizer.build_view(items, "en").groups

    assert [group.name for group in groups] == expected
    assert [line[3:] for line in markdown.splitlines() if line.startswith("## ")] == expected
    assert config.digest.profile_order == order


def test_run_pipeline_skips_enrichment_when_filter_is_empty(
    tmp_path: Path, monkeypatch, pipeline_config
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "success", [make_item("low", score=1)])])
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))
    monkeypatch.setattr(HorizonOrchestrator, "analyze_items", AsyncMock(side_effect=lambda items: items))
    monkeypatch.setattr(HorizonOrchestrator, "enrich_items", AsyncMock(side_effect=AssertionError()))

    result = asyncio.run(service.run_pipeline(**pipeline_config, threshold=7, languages=["en", "zh"]))

    assert result["filter"]["kept"] == 0
    assert result["enrich"] is None
    assert [summary["language"] for summary in result["summaries"]] == ["en", "zh"]
    for summary in result["summaries"]:
        assert summary["source_stage"] == "filtered"
        assert summary["items_used"] == 0
        assert summary["total_fetched"] == 1
        assert Path(summary["summary_path"]).is_file()


def test_failed_enrichment_blocks_pipeline_and_staged_publication_until_retry(
    tmp_path: Path, monkeypatch, pipeline_config
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "success", [make_item("story", score=9)])])
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))
    monkeypatch.setattr(HorizonOrchestrator, "analyze_items", AsyncMock(side_effect=lambda items: items))

    failure = EnrichmentBatchResult(failures=[("story", "failed")])
    monkeypatch.setattr(HorizonOrchestrator, "enrich_items", AsyncMock(return_value=failure))
    with pytest.raises(HorizonMcpError) as error:
        asyncio.run(service.run_pipeline(**pipeline_config, save_to_horizon_data=True))
    assert error.value.code == "HZ_ENRICHMENT_FAILED"
    run_id = error.value.details["run_id"]
    assert error.value.details["failed_ids"] == ["story"]
    assert service.run_store.latest_stage(run_id) == "filtered"
    with pytest.raises(HorizonMcpError) as staged:
        asyncio.run(service.generate_summary(run_id, save_to_horizon_data=True))
    assert staged.value.code == "HZ_ENRICHMENT_FAILED"
    assert not list(tmp_path.rglob("*.md"))

    async def retry(orchestrator, items):
        items[0].processing.artifacts["en"] = ContentArtifact(
            language="en", title="Enriched title",
            blocks=[ContentBlock(id="summary", title="Summary", content="Recovered", primary=True)],
        )
        return EnrichmentBatchResult(succeeded_ids=["story"])

    monkeypatch.setattr(HorizonOrchestrator, "enrich_items", retry)
    asyncio.run(service.enrich_items(run_id))
    result = asyncio.run(service.generate_summary(run_id))
    assert result["items_used"] == 1
    assert "Recovered" in result["preview"]


def test_enrich_items_propagates_batch_failure(tmp_path: Path, monkeypatch) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    item = make_item("failed", score=9.0)

    class FailingOrchestrator:
        async def enrich_items(self, items) -> None:  # type: ignore[no-untyped-def]
            raise RuntimeError("enrichment failed")

    ctx = SimpleNamespace(
        environment={},
        config=SimpleNamespace(ai=SimpleNamespace(provider="openai", languages=["en"])),
    )
    monkeypatch.setattr(service, "_load_stage_items", lambda **kwargs: ([item], ctx))
    monkeypatch.setattr(service, "_orchestrator", lambda loaded_ctx: FailingOrchestrator())

    with pytest.raises(RuntimeError, match="enrichment failed"):
        asyncio.run(service.enrich_items("run-failed"))


def test_enrich_items_reports_partial_failure_truthfully(
    tmp_path: Path, monkeypatch, pipeline_config
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    service.run_store.create_run("run-partial")
    successful_item = make_item("successful", score=9.0)
    failed_item = make_item("failed", score=8.0)
    successful_item.processing.artifacts["en"] = ContentArtifact(
        language="en", title="Published story",
        blocks=[ContentBlock(id="summary", title="Summary", content="Full story", primary=True)],
    )

    class PartiallyFailingOrchestrator:
        async def enrich_items(self, items):  # type: ignore[no-untyped-def]
            return EnrichmentBatchResult(
                succeeded_ids=[successful_item.id],
                failures=[(failed_item.id, "ValueError: empty story")],
            )

    service.run_store.save_items(
        "run-partial", "filtered", horizon_adapter.items_to_dicts([successful_item, failed_item])
    )
    monkeypatch.setattr(
        service,
        "_orchestrator",
        lambda loaded_ctx: PartiallyFailingOrchestrator(),
    )

    result = asyncio.run(service.enrich_items("run-partial", **pipeline_config))

    assert result["status"] == "partial_failure"
    assert result["enriched"] == 1
    assert result["failed"] == 1
    assert result["failed_ids"] == [failed_item.id]
    assert result["meta"]["enrichment_status"] == "partial_failure"
    assert result["meta"]["enriched_count"] == 1
    assert len(service.run_store.load_items("run-partial", "enriched")) == 2
    summary = asyncio.run(service.generate_summary("run-partial", **pipeline_config))
    assert summary["items_used"] == 1
    assert "Published story" in summary["preview"]
    assert "Item failed" not in summary["preview"]
    other = asyncio.run(service.generate_summary("run-partial", language="zh", **pipeline_config))
    assert other["items_used"] == 0


def test_enrich_items_does_not_create_stage_when_all_items_fail(
    tmp_path: Path, monkeypatch
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    service.run_store.create_run("run-all-failed")
    item = make_item("failed", score=8.0)

    class FailingOrchestrator:
        async def enrich_items(self, items):  # type: ignore[no-untyped-def]
            return EnrichmentBatchResult(
                failures=[(item.id, "ValueError: empty story")]
            )

    ctx = SimpleNamespace(environment={}, config=SimpleNamespace(ai=SimpleNamespace(provider="openai")))
    monkeypatch.setattr(service, "_load_stage_items", lambda **kwargs: ([item], ctx))
    monkeypatch.setattr(service, "_orchestrator", lambda loaded_ctx: FailingOrchestrator())

    with pytest.raises(HorizonMcpError) as error:
        asyncio.run(service.enrich_items("run-all-failed"))
    assert error.value.code == "HZ_ENRICHMENT_FAILED"
    assert service.run_store.load_meta("run-all-failed")["enrichment_status"] == "failure"
    assert service.run_store.has_stage("run-all-failed", "enriched") is False


def test_send_webhook_reports_delivery_failure_truthfully(
    tmp_path: Path, monkeypatch
) -> None:
    service = HorizonPipelineService(runs_root=tmp_path / "mcp-runs")
    webhook_config = SimpleNamespace(enabled=True)
    monkeypatch.setattr(
        service,
        "_build_context",
        lambda **kwargs: (
            SimpleNamespace(environment={}, config=SimpleNamespace(webhook=webhook_config, ai=SimpleNamespace(languages=["en"]))),
            [],
            [],
        ),
    )

    class FakeNotifier:
        def __init__(self, config, console) -> None:  # type: ignore[no-untyped-def]
            assert config is webhook_config
            assert console is service.console

        async def notify(self, variables):  # type: ignore[no-untyped-def]
            return WebhookDeliveryResult(
                WebhookDeliveryStatus.PLATFORM_FAILURE,
                status_code=200,
                detail="platform rejected payload",
            )

    monkeypatch.setattr("src.mcp.service.WebhookNotifier", FakeNotifier)

    result = asyncio.run(service.send_webhook(date="2026-04-24", summary="digest"))

    assert result["variables"]["language"] == "en"
    assert result["sent"] is False
    assert result["status"] == "platform_failure"
    assert result["status_code"] == 200


@pytest.mark.parametrize("requested, expected", [
    (None, ["en"]),
    ([], ["en"]),
    (["en"], ["en"]),
    (["zh"], ["zh"]),
    (["zh", "fr"], ["zh", "fr"]),
])
def test_pipeline_language_override_controls_enrichment_and_summary(
    tmp_path, monkeypatch, pipeline_config, requested, expected
):
    from src.mcp import server

    config_path = Path(pipeline_config["config_path"])
    config = json.loads(config_path.read_text())
    config["ai"]["languages"] = ["en"]
    config_path.write_text(json.dumps(config), encoding="utf-8")
    saved_config = config_path.read_bytes()
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    monkeypatch.setattr(server, "service", service)
    story = make_item("story", score=9)
    report = FetchReport([SourceFetchOutcome("RSS Feeds", "success", [story])])
    monkeypatch.setattr(SourceCollector, "fetch", AsyncMock(return_value=report))
    monkeypatch.setattr(
        HorizonOrchestrator, "analyze_items", AsyncMock(side_effect=lambda items: items)
    )

    # No external calls: use actual enrichment with deterministic model replies.
    complete = AsyncMock(side_effect=[
        json.dumps({"tool_requests": []}),
        *[json.dumps({"title": "Story", "blocks": [
            {"id": "summary", "title": "Summary", "content": "Story text"},
            {"id": "background", "title": "Background", "content": "Context"},
        ]})] * len(expected),
    ])
    monkeypatch.setattr("src.orchestrator.create_ai_client", lambda _: SimpleNamespace(complete=complete))

    result = asyncio.run(server.hz_run_pipeline(**pipeline_config, languages=requested, topic_dedup=False))
    assert result["ok"], result
    data = result["data"]
    assert data["enrich"]["status"] == "success"
    assert data["enrich"]["enriched"] == 1
    assert [(s["language"], s["items_used"]) for s in data["summaries"]] == [
        (lang, 1) for lang in expected
    ]
    stored = service.run_store.load_items(data["run_id"], "enriched")
    assert list(stored[0]["processing"]["artifacts"]) == expected
    assert config_path.read_bytes() == saved_config
    for call, lang in zip(complete.await_args_list[1:], expected, strict=True):
        assert f"`{lang}`" in call.kwargs["user"].rsplit("# Target language", 1)[1]


@pytest.mark.parametrize("requested", [["en/../../bad"], ["zh-CN", "zh_CN"]])
def test_pipeline_rejects_invalid_language_overrides_before_fetch(
    tmp_path, monkeypatch, pipeline_config, requested
):
    from src.mcp import server

    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    monkeypatch.setattr(server, "service", service)
    fetch = AsyncMock(return_value=FetchReport([]))
    monkeypatch.setattr(SourceCollector, "fetch", fetch)
    result = asyncio.run(server.hz_run_pipeline(**pipeline_config, languages=requested))
    assert not result["ok"]
    assert result["error"]["code"] == "HZ_INVALID_INPUT"
    fetch.assert_not_awaited()
