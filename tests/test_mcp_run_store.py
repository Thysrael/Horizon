from __future__ import annotations

from pathlib import Path
import errno
import os

import pytest

from src.common import files as file_utils
from src.mcp.run_store import RunStore


def test_create_run_writes_meta(tmp_path: Path) -> None:
    store = RunStore(tmp_path)

    run_id = store.create_run()
    meta = store.load_meta(run_id)

    assert run_id.startswith("run-")
    assert meta["run_id"] == run_id
    assert "created_at" in meta


def test_create_run_rejects_existing_id_without_changing_artifacts(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-existing")
    store.save_items(run_id, "raw", [{"title": "original"}])
    store.save_items(run_id, "scored", [{"title": "scored"}])
    store.save_summary(run_id, "en", "original summary")
    original_meta = store.load_meta(run_id)

    with pytest.raises(FileExistsError):
        store.create_run(run_id)

    assert store.load_items(run_id, "raw") == [{"title": "original"}]
    assert store.load_items(run_id, "scored") == [{"title": "scored"}]
    assert store.load_summary(run_id, "en") == "original summary"
    assert store.load_meta(run_id) == original_meta


def test_save_and_load_stage_items(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-fixed")
    items = [{"title": "foo"}, {"title": "bar"}]

    path = store.save_items(run_id, "raw", items)
    loaded = store.load_items(run_id, "raw")

    assert path.name == "raw_items.json"
    assert loaded == items
    assert store.has_stage(run_id, "raw") is True


def test_update_meta_sets_updated_at(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-meta")

    meta = store.update_meta(run_id, {"status": "done"})

    assert meta["status"] == "done"
    assert "updated_at" in meta


def test_save_and_load_summary(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-summary")

    saved = store.save_summary(run_id, "zh", "# 摘要")
    content = store.load_summary(run_id, "zh")

    assert saved.name == "summary-zh.md"
    assert content == "# 摘要"


def test_saving_upstream_stage_invalidates_downstream_artifacts(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-invalidation")
    for stage in ("raw", "scored", "filtered", "enriched"):
        store.save_items(run_id, stage, [{"stage": stage}])
    store.save_summary(run_id, "en", "old summary")
    store.update_meta(
        run_id,
        {
            "raw_count": 3,
            "scored_count": 2,
            "filtered_count": 1,
            "reanalysis_filtered_count": 1,
            "balanced_digest_removed": 0,
            "enrichment_status": "success",
            "summary_stage": "enriched",
        },
    )

    store.save_items(run_id, "scored", [{"stage": "new scored"}])

    assert store.has_stage(run_id, "raw") is True
    assert store.has_stage(run_id, "scored") is True
    assert store.has_stage(run_id, "filtered") is False
    assert store.has_stage(run_id, "enriched") is False
    with pytest.raises(FileNotFoundError):
        store.load_summary(run_id, "en")
    meta = store.load_meta(run_id)
    assert meta["raw_count"] == 3
    assert meta["scored_count"] == 2
    assert "filtered_count" not in meta
    assert "reanalysis_filtered_count" not in meta
    assert "balanced_digest_removed" not in meta
    assert "enrichment_status" not in meta
    assert "summary_stage" not in meta


def test_failed_enrichment_discards_old_results_but_keeps_filter_stats(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run()
    store.save_items(run_id, "filtered", [{"id": "selected"}])
    store.save_items(run_id, "enriched", [{"id": "old"}])
    for language in ("en", "zh"):
        store.save_summary(run_id, language, "stale")
    store.update_meta(run_id, {
        "reanalysis_filtered_count": 2,
        "enriched_count": 1,
        "citation_count": 3,
        "summary_stage": "enriched",
    })

    store.invalidate_from(run_id, "enriched")

    assert store.latest_stage(run_id) == "filtered"
    assert store.load_items(run_id, "filtered") == [{"id": "selected"}]
    assert not store.has_stage(run_id, "enriched")
    for language in ("en", "zh"):
        with pytest.raises(FileNotFoundError):
            store.load_summary(run_id, language)
    meta = store.load_meta(run_id)
    assert meta["reanalysis_filtered_count"] == 2
    assert not {"enriched_count", "citation_count", "summary_stage"} & meta.keys()


def test_invalidating_raw_clears_stage_results_but_keeps_run_context(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run()
    store.save_items(run_id, "raw", [])
    store.save_items(run_id, "scored", [])
    store.update_meta(run_id, {
        "config_path": "config.json", "raw_count": 0, "fetch_status": "success",
        "fetch_report": {}, "scored_count": 0, "selected_count": 0,
    })

    store.invalidate_from(run_id, "raw")

    assert store.latest_stage(run_id) is None
    meta = store.load_meta(run_id)
    assert meta["config_path"] == "config.json"
    assert not {"raw_count", "fetch_status", "fetch_report", "scored_count", "selected_count"} & meta.keys()


def test_unsupported_stage_raises(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-invalid-stage")

    with pytest.raises(ValueError, match="Unsupported stage"):
        store.save_items(run_id, "unknown", [])


def test_missing_run_raises(tmp_path: Path) -> None:
    store = RunStore(tmp_path)

    with pytest.raises(FileNotFoundError, match="Run not found"):
        store.run_dir("missing-run")


def test_rejects_path_traversal_run_id(tmp_path: Path) -> None:
    store = RunStore(tmp_path / "runs")

    with pytest.raises(ValueError, match="Invalid run_id"):
        store.create_run("../outside")

    assert not (tmp_path / "outside").exists()


def test_rejects_unsafe_summary_language(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-summary-safe")

    with pytest.raises(ValueError, match="Invalid summary language"):
        store.save_summary(run_id, "../zh", "# unsafe")


def test_missing_artifact_raises(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-missing-file")

    with pytest.raises(FileNotFoundError, match="Artifact not found"):
        store.read_json(run_id, "does-not-exist.json")


def test_list_runs_returns_desc_order(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    run1 = store.create_run("run-1")
    store.update_meta(run1, {"seq": 1})
    run2 = store.create_run("run-2")
    store.save_items(run2, "raw", [])
    store.save_items(run2, "filtered", [])
    store.update_meta(run2, {"seq": 2})

    runs = store.list_runs(limit=10)

    assert runs[0]["run_id"] == "run-2"
    assert runs[0]["stages"] == {"raw": True, "scored": False, "filtered": True, "enriched": False}
    assert runs[1]["run_id"] == "run-1"
    assert not any(runs[1]["stages"].values())


@pytest.mark.parametrize(
    ("filename", "save"),
    [
        ("raw_items.json", lambda store, run_id: store.save_items(run_id, "raw", [])),
        ("summary-en.md", lambda store, run_id: store.save_summary(run_id, "en", "new")),
    ],
)
def test_replace_failure_preserves_destination_and_cleans_temp(
    tmp_path: Path, monkeypatch, filename, save
) -> None:
    store = RunStore(tmp_path)
    run_id = store.create_run("run-atomic")
    destination = store.run_dir(run_id) / filename
    destination.write_text("existing", encoding="utf-8")

    def fail_replace(source, target):
        raise OSError("replace failed")

    monkeypatch.setattr(file_utils.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        save(store, run_id)

    assert destination.read_text(encoding="utf-8") == "existing"
    assert list(destination.parent.glob(f".{destination.name}.*.tmp")) == []


def seed_stages(store):
    run_id = store.create_run("replacement")
    for stage in ("raw", "scored", "filtered", "enriched"):
        store.save_items(run_id, stage, [{"id": stage}])
    store.save_summary(run_id, "en", "old summary")
    store.save_summary(run_id, "zh", "old summary zh")
    store.update_meta(run_id, {
        "raw_count": 1, "scored_count": 1, "filtered_count": 1,
        "enriched_count": 1, "summary_language": "en",
    })
    return run_id


def artifact_snapshot(store, run_id):
    return {
        path.name: path.read_bytes()
        for path in store.run_dir(run_id).iterdir() if path.is_file()
    }


@pytest.mark.parametrize("failure", ["create", "write", "flush", "close"])
@pytest.mark.parametrize("source", ["raw", "filtered", "enriched"])
def test_preparation_failure_preserves_source_and_all_artifacts(
    tmp_path, monkeypatch, failure, source
):
    store = RunStore(tmp_path)
    run_id = seed_stages(store)
    before = artifact_snapshot(store, run_id)
    original = file_utils.tempfile.NamedTemporaryFile

    class FaultyFile:
        def __init__(self, *args, **kwargs):
            if failure == "create":
                raise OSError(errno.ENOSPC, "create failed")
            self.file = original(*args, **kwargs)

        def __enter__(self):
            self.file.__enter__()
            self.name = self.file.name
            return self

        def write(self, content):
            if failure == "write":
                raise OSError(errno.ENOSPC, "write failed")
            return self.file.write(content)

        def flush(self):
            if failure == "flush":
                raise OSError(errno.ENOSPC, "flush failed")
            return self.file.flush()

        def __exit__(self, *args):
            result = self.file.__exit__(*args)
            if failure == "close":
                raise OSError(errno.ENOSPC, "close failed")
            return result

    with monkeypatch.context() as patch:
        patch.setattr(file_utils.tempfile, "NamedTemporaryFile", FaultyFile)
        with pytest.raises(OSError, match=f"{failure} failed"):
            store.save_items(run_id, "scored", store.load_items(run_id, source))
    assert artifact_snapshot(store, run_id) == before
    assert not list(store.run_dir(run_id).glob(".*"))
    store.save_items(run_id, "scored", store.load_items(run_id, source))
    assert store.load_items(run_id, "scored") == [{"id": source}]


@pytest.mark.parametrize("failure", ["invalidation", "replacement"])
def test_failed_stage_replacement_restores_all_artifacts(tmp_path, monkeypatch, failure):
    store = RunStore(tmp_path)
    run_id = seed_stages(store)
    before = artifact_snapshot(store, run_id)
    original = os.replace

    def replace(source, destination):
        if Path(destination).name == "scored_items.json":
            raise OSError("replacement failed")
        return original(source, destination)

    invalidate = store.invalidate_after

    def partial_invalidation(*args):
        (store.run_dir(run_id) / "filtered_items.json").unlink()
        (store.run_dir(run_id) / "summary-en.md").unlink()
        store.update_meta(run_id, {"filtered_count": 99})
        raise OSError("invalidation failed")

    with monkeypatch.context() as patch:
        if failure == "invalidation":
            patch.setattr(store, "invalidate_after", partial_invalidation)
        else:
            patch.setattr(os, "replace", replace)
        with pytest.raises(OSError, match=f"{failure} failed"):
            store.save_items(run_id, "scored", [{"id": "new"}])
    assert artifact_snapshot(store, run_id) == before
    assert store.latest_stage(run_id) == "enriched"
    assert not list(store.run_dir(run_id).glob(".*"))
    store.save_items(run_id, "scored", [{"id": "new"}])
    assert store.load_items(run_id, "scored") == [{"id": "new"}]
    assert store.latest_stage(run_id) == "scored"
    meta = store.load_meta(run_id)
    assert not {"filtered_count", "enriched_count", "summary_language"} & meta.keys()
    assert not list(store.run_dir(run_id).glob("summary-*.md"))


def test_rollback_failure_keeps_recovery_copies(tmp_path, monkeypatch):
    store = RunStore(tmp_path)
    run_id = seed_stages(store)
    original = os.replace

    def fail_restore(source, destination):
        if Path(destination).name == "filtered_items.json":
            raise OSError("restore failed")
        return original(source, destination)

    def fail_invalidation(*args):
        (store.run_dir(run_id) / "filtered_items.json").unlink()
        raise OSError("invalidation failed")

    monkeypatch.setattr(store, "invalidate_after", fail_invalidation)
    monkeypatch.setattr(os, "replace", fail_restore)
    with pytest.raises(RuntimeError, match="invalidation failed.*restore failed.*Backups retained"):
        store.save_items(run_id, "scored", [{"id": "new"}])
    backups = list(store.run_dir(run_id).glob(".stage-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "filtered_items.json").read_bytes()


def test_interrupted_rollback_keeps_remaining_recovery_copies(tmp_path, monkeypatch):
    store = RunStore(tmp_path)
    run_id = seed_stages(store)
    run_dir = store.run_dir(run_id)
    filtered = (run_dir / "filtered_items.json").read_bytes()
    enriched = (run_dir / "enriched_items.json").read_bytes()

    def fail_invalidation(*args):
        (run_dir / "filtered_items.json").unlink()
        (run_dir / "enriched_items.json").unlink()
        raise OSError("invalidation failed")

    def interrupt_restore(source, destination):
        raise KeyboardInterrupt()

    monkeypatch.setattr(store, "invalidate_after", fail_invalidation)
    monkeypatch.setattr(os, "replace", interrupt_restore)
    with pytest.raises(KeyboardInterrupt) as exc:
        store.save_items(run_id, "scored", [{"id": "new"}])
    assert isinstance(exc.value.__context__, OSError)
    backups = list(run_dir.glob(".stage-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "filtered_items.json").read_bytes() == filtered
    assert (backups[0] / "enriched_items.json").read_bytes() == enriched


def test_successful_rollback_removes_backup_directory(tmp_path, monkeypatch):
    store = RunStore(tmp_path)
    run_id = seed_stages(store)
    before = artifact_snapshot(store, run_id)

    def fail_invalidation(*args):
        (store.run_dir(run_id) / "filtered_items.json").unlink()
        raise OSError("invalidation failed")

    monkeypatch.setattr(store, "invalidate_after", fail_invalidation)
    with pytest.raises(OSError, match="invalidation failed"):
        store.save_items(run_id, "scored", [{"id": "new"}])
    assert artifact_snapshot(store, run_id) == before
    assert not list(store.run_dir(run_id).glob(".stage-backup-*"))


def test_replace_then_interrupt_does_not_restore_stale_artifacts(tmp_path, monkeypatch):
    store = RunStore(tmp_path)
    run_id = seed_stages(store)
    run_dir = store.run_dir(run_id)
    original = os.replace

    def replace_then_interrupt(source, destination):
        result = original(source, destination)
        if Path(destination).name == "scored_items.json":
            raise KeyboardInterrupt()
        return result

    monkeypatch.setattr(os, "replace", replace_then_interrupt)
    with pytest.raises(KeyboardInterrupt):
        store.save_items(run_id, "scored", [{"id": "new"}])
    assert store.load_items(run_id, "scored") == [{"id": "new"}]
    assert store.latest_stage(run_id) == "scored"
    assert not list(run_dir.glob("summary-*.md"))
    backups = list(run_dir.glob(".stage-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "filtered_items.json").exists()
    assert (backups[0] / "enriched_items.json").exists()
