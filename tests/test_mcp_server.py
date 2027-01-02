import asyncio
import json
from pathlib import Path

import pytest

from src.mcp import server
from src.mcp.horizon_adapter import ServerWorkspace
from src.mcp.service import HorizonPipelineService


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("HORIZON_PATH", raising=False)
    monkeypatch.delenv("HORIZON_MCP_CONFIG_PATH", raising=False)
    monkeypatch.delenv("HORIZON_MCP_SECRETS_PATH", raising=False)
    monkeypatch.setenv("HZ_TEST_LABEL", "sample-value")
    config = tmp_path / "data/config.json"
    config.parent.mkdir()
    config.write_text(json.dumps({
        "ai": {"provider": "openai", "model": "demo", "api_key_env": "UNUSED"},
        "sources": {"rss": [{"name": "${HZ_TEST_LABEL}", "url": "https://example.org/feed"}]},
        "processing": {"profiles_dir": str(Path(__file__).resolve().parents[1] / "profiles")},
    }))
    assert server.service.server_workspace is not None
    service = HorizonPipelineService(server_workspace=ServerWorkspace.from_environment())
    monkeypatch.setattr(server, "service", service)
    return config


def test_server_uses_startup_paths_and_masks_interpolated_fields(workspace, monkeypatch):
    monkeypatch.setenv("HORIZON_PATH", "different")
    monkeypatch.setenv("HORIZON_MCP_CONFIG_PATH", "different.json")
    result = asyncio.run(server.hz_validate_config(
        horizon_path=str(workspace.parents[1]), config_path="data/config.json", check_env=False,
    ))
    assert result["ok"] and result["data"]["config_path"] == str(workspace)
    assert server.service.runs_root == workspace.parent / "mcp-runs"
    resource = server.r_effective_config()
    assert resource["data"]["config"]["sources"]["rss"][0]["name"] == "<redacted>"
    assert "sample-value" not in json.dumps(resource)


def test_operator_can_select_custom_config(workspace, monkeypatch):
    custom = workspace.rename(workspace.parent / "custom.json")
    monkeypatch.setenv("HORIZON_PATH", str(workspace.parents[1]))
    monkeypatch.setenv("HORIZON_MCP_CONFIG_PATH", "data/custom.json")
    service = HorizonPipelineService(server_workspace=ServerWorkspace.from_environment())
    monkeypatch.setattr(server, "service", service)
    assert server.r_effective_config()["data"]["config_path"] == str(custom)
    assert asyncio.run(server.hz_validate_config(config_path=str(custom)))["ok"]


def test_validation_reloads_the_selected_file_without_echoing_expansions(workspace):
    assert asyncio.run(server.hz_validate_config(check_env=False))["data"]["ai"]["model"] == "demo"
    data = json.loads(workspace.read_text())
    data["ai"] = {"models": [{**data["ai"], "model": "${HZ_TEST_LABEL}"}]}
    workspace.write_text(json.dumps(data))
    result = asyncio.run(server.hz_validate_config(check_env=False))
    assert result["data"]["ai"]["model"] == "<redacted>"
    assert result["data"]["ai"]["api_key_env"] == "UNUSED"


@pytest.mark.parametrize("paths", [
    {"horizon_path": "different"},
    {"config_path": "data/other.json"},
    {"config_path": "../other.json"},
])
def test_server_rejects_unapproved_paths_before_loading_environment(workspace, monkeypatch, paths):
    monkeypatch.setattr("src.mcp.service.load_environment", lambda _: pytest.fail("unexpected workspace load"))
    for tool, kwargs in [
        (server.hz_validate_config, {}), (server.hz_run_pipeline, {}),
        (server.hz_fetch_items, {}), (server.hz_send_webhook, {"date": "2027-01-01"}),
    ]:
        result = asyncio.run(tool(**paths, **kwargs))
        assert result["error"]["code"] == "HZ_PATH_NOT_ALLOWED"
    assert not server.service.runs_root.exists()


def test_resume_requires_the_recorded_workspace_and_config_to_match(workspace):
    store = server.service.run_store
    run_id = store.create_run()
    store.save_items(run_id, "raw", [])
    store.update_meta(run_id, {"config_path": "other.json"})
    for tool in (server.hz_score_items, server.hz_filter_items, server.hz_enrich_items, server.hz_generate_summary):
        result = asyncio.run(tool(run_id, source_stage="raw", config_path=str(workspace)))
        assert result["error"]["code"] == "HZ_PATH_NOT_ALLOWED"


def test_server_rejects_retargeted_config(workspace):
    actual = workspace.rename(workspace.with_name("different.json"))
    try:
        workspace.symlink_to(actual)
    except OSError:
        pytest.skip("Symlinks unavailable")
    assert server.r_effective_config()["error"]["code"] == "HZ_PATH_NOT_ALLOWED"


def test_server_validation_error_does_not_echo_settings(workspace):
    workspace.write_text(json.dumps({"ai": {"temperature": "${HZ_TEST_LABEL}"}, "sources": {}}))
    for result in (server.r_effective_config(), asyncio.run(server.hz_validate_config())):
        assert result["error"]["code"] == "HZ_CONFIG_INVALID"
        assert "sample-value" not in json.dumps(result)


def test_metrics_snapshot_counts_only_completed_calls():
    first = server.hz_get_metrics()["data"]
    assert sum(first["tool_calls_by_name"].values()) == first["tool_calls_total"]

    second = server.hz_get_metrics()["data"]
    assert second["tool_calls_total"] == first["tool_calls_total"] + 1
    assert second["tool_calls_by_name"]["hz_get_metrics"] == (
        first["tool_calls_by_name"].get("hz_get_metrics", 0) + 1
    )


def test_log_level_flag_is_forwarded_to_configure_logging(monkeypatch):
    logging_calls = []

    monkeypatch.setattr(
        server,
        "configure_logging",
        lambda console, level=None: logging_calls.append(level),
    )
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    monkeypatch.setattr("sys.argv", ["horizon-mcp", "--log-level", "debug"])

    server.main()

    assert logging_calls == ["DEBUG"]


def test_log_level_defaults_to_info(monkeypatch):
    logging_calls = []

    monkeypatch.setattr(
        server,
        "configure_logging",
        lambda console, level=None: logging_calls.append(level),
    )
    monkeypatch.setattr(server.mcp, "run", lambda: None)
    monkeypatch.setattr("sys.argv", ["horizon-mcp"])

    server.main()

    assert logging_calls == ["INFO"]


def test_main_starts_the_mcp_server(monkeypatch):
    run_calls = []

    monkeypatch.setattr(server, "configure_logging", lambda console, level=None: None)
    monkeypatch.setattr(server.mcp, "run", lambda: run_calls.append(True))
    monkeypatch.setattr("sys.argv", ["horizon-mcp"])

    server.main()

    assert run_calls == [True]
