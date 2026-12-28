import asyncio
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from src import main as cli
from src.mcp.errors import HorizonMcpError
from src.mcp.service import HorizonPipelineService
from src.models import CollectionConfig
from src.orchestrator import HorizonOrchestrator
from src.processing.collection_window import collection_hours


@pytest.mark.parametrize("hours", [0, -1, True])
def test_boundary_rejects_nonpositive_collection_windows(hours):
    with pytest.raises(ValueError, match="hours must be greater than 0"):
        collection_hours(hours)


def test_boundary_accepts_positive_collection_windows():
    assert collection_hours(1) == 1
    assert collection_hours(24, None) == 24
    assert collection_hours(24, 3) == 3
    assert collection_hours(8760) == 8760


def test_boundary_rejects_a_window_that_cannot_be_subtracted_from_now():
    with pytest.raises(ValueError, match="hours must fit in a datetime range"):
        collection_hours(100_000_000)


def test_config_stores_a_nonpositive_window_without_checking():
    assert CollectionConfig(time_window_hours=0).time_window_hours == 0
    assert CollectionConfig(time_window_hours=-1).time_window_hours == -1


def test_config_rejects_boolean_window_before_integer_coercion():
    with pytest.raises(ValidationError, match="time_window_hours must be an integer"):
        CollectionConfig.model_validate({"time_window_hours": True})


@pytest.mark.parametrize(
    "configured, args", [(24, ["--hours", "0"]), (24, ["--hours", "-1"]), (0, [])]
)
def test_cli_rejects_nonpositive_hours_at_the_boundary(configured, args, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["horizon", *args])
    monkeypatch.setattr(cli, "print_banner", lambda: None)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)
    config = SimpleNamespace(
        display=SimpleNamespace(icon_style="ascii"),
        ai=SimpleNamespace(provider="none"),
        collection=SimpleNamespace(time_window_hours=configured),
    )
    monkeypatch.setattr(
        cli,
        "StorageManager",
        lambda *args, **kwargs: SimpleNamespace(load_config=lambda: config, config_path=Path("x")),
    )
    started = []
    monkeypatch.setattr(cli, "HorizonOrchestrator", lambda *args, **kwargs: started.append(True))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert started == []
    assert "hours must be greater than 0" in capsys.readouterr().err


def test_cli_rejects_an_unrepresentable_hours_override(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["horizon", "--hours", "100000000"])
    monkeypatch.setattr(cli, "print_banner", lambda: None)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)
    config = SimpleNamespace(
        display=SimpleNamespace(icon_style="ascii"),
        ai=SimpleNamespace(provider="none"),
        collection=SimpleNamespace(time_window_hours=24),
    )
    monkeypatch.setattr(
        cli,
        "StorageManager",
        lambda *args, **kwargs: SimpleNamespace(load_config=lambda: config, config_path=Path("x")),
    )
    started = []
    monkeypatch.setattr(cli, "HorizonOrchestrator", lambda *args, **kwargs: started.append(True))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert started == []
    assert "hours must fit in a datetime range" in capsys.readouterr().err


@pytest.mark.parametrize("hours", [0, -1])
def test_mcp_fetch_routes_nonpositive_hours_through_boundary(hours, tmp_path):
    service = HorizonPipelineService(runs_root=tmp_path)
    with pytest.raises(HorizonMcpError, match="hours must be greater than 0") as exc:
        asyncio.run(service.fetch_items(hours=hours))
    assert exc.value.code == "HZ_INVALID_INPUT"


def test_mcp_fetch_routes_an_unrepresentable_window_through_boundary(tmp_path):
    repo_root = Path(__file__).resolve().parents[1]
    config_path = tmp_path / "config.json"
    shutil.copy(repo_root / "data" / "config.example.json", config_path)
    service = HorizonPipelineService(runs_root=tmp_path / "runs")
    with pytest.raises(HorizonMcpError, match="hours must fit in a datetime range") as exc:
        asyncio.run(
            service.fetch_items(
                hours=100_000_000,
                horizon_path=str(repo_root),
                config_path=str(config_path),
            )
        )
    assert exc.value.code == "HZ_INVALID_INPUT"


def test_orchestrator_uses_the_resolved_window_without_checking_again():
    orchestrator = object.__new__(HorizonOrchestrator)
    orchestrator.config = SimpleNamespace(collection=SimpleNamespace(time_window_hours=0))
    since = orchestrator._determine_time_window(3)
    delta = datetime.now(timezone.utc) - since
    assert timedelta(hours=3) - timedelta(seconds=2) <= delta <= timedelta(hours=3) + timedelta(seconds=2)
    # A stored 0 is used as given. The boundary already ran before this call.
    since = orchestrator._determine_time_window(None)
    delta = datetime.now(timezone.utc) - since
    assert delta <= timedelta(seconds=2)
