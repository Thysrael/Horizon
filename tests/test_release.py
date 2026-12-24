"""Offline release checks. No GitHub writes or real Git refs."""

import json
import shutil
import subprocess
import tomllib
from datetime import date
from unittest.mock import Mock

import pytest

from scripts import release


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/Horizon")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "horizon"\nversion = "2.0.0"\n')
    release.CHANGELOG.write_text("# Changelog\n\n## 2.0.0 - 2026-12-25\n\nPrevious notes.\n")
    return tmp_path


def test_check_in_every_other_monday_reuses_open_issue(project, monkeypatch):
    api = Mock(side_effect=["", "created", "42", "commented"])
    monkeypatch.setattr(release, "output", api)
    monkeypatch.setattr(release, "pending_changes", lambda: "### Fixed\n\n- fix: parse dates")
    release.remind(date(2026, 12, 28))
    create = api.call_args.args
    assert create[:3] == ("gh", "issue", "create")
    assert create[create.index("--assignee") + 1] == "owner"
    assert "compare/v2.0.0...main" in create[-1]
    assert "fix: parse dates" in create[-1]
    release.remind(date(2027, 1, 4))
    assert api.call_count == 2
    release.remind(date(2027, 1, 11))
    assert api.call_args.args[:4] == ("gh", "issue", "comment", "42")
    assert "@owner" in api.call_args.args[-1]


def test_no_reminder_for_maintenance_only(project, monkeypatch):
    calls = Mock(side_effect=["v2.0.0", "docs: typo\0ci: run tests\0"])
    monkeypatch.setattr(release, "output", calls)
    release.remind(date(2027, 1, 11))
    assert calls.call_count == 2


def test_first_release_stays_manual(project, monkeypatch):
    calls = Mock(return_value="")
    monkeypatch.setattr(release, "output", calls)
    with pytest.raises(SystemExit, match="Publish v2.0.0 manually"):
        release.prepare("patch")
    release.remind(date(2026, 12, 28))
    assert "No tag for v2.0.0" in calls.call_args.args[-1]
    assert "Prepare a release" not in calls.call_args.args[-1]


@pytest.mark.parametrize("history,bump", [
    ("feat(rss): add support", "patch"),
    ("feat(config)!: rename option", "minor"),
    ("refactor: change defaults\n\nBREAKING CHANGE: remove old keys", "minor"),
    ("docs: update guide", "patch"),
])
def test_reject_incompatible_or_empty_release(history, bump):
    with pytest.raises(SystemExit):
        release.changes(history, bump)


@pytest.mark.skipif(not shutil.which("uv"), reason="uv is required for release preparation")
def test_prepare_updates_project_lock_and_changelog(project, monkeypatch):
    monkeypatch.setenv("UV_OFFLINE", "1")
    subprocess.run(["uv", "lock"], check=True)
    real_output = release.output
    git = Mock(side_effect=["v2.0.0", "feat: add reports\0fix: parse dates\0", ""])
    monkeypatch.setattr(release, "output", lambda *args: git(*args) if args[0] == "git" else real_output(*args))
    release.prepare("minor")
    assert release.project_version() == "2.1.0"
    assert tomllib.loads((project / "uv.lock").read_text())["package"][0]["version"] == "2.1.0"
    text = release.CHANGELOG.read_text()
    assert text.index("## 2.1.0") < text.index("### Added") < text.index("### Fixed") < text.index("## 2.0.0")


def test_publish_only_reviewed_release_at_tested_commit(project, monkeypatch):
    sha, base = "a" * 40, "b" * 40
    pr = {
        "user": {"login": "github-actions[bot]"}, "merged_at": "2027-01-11",
        "merge_commit_sha": sha, "base": {"ref": "main"},
        "head": {"repo": {"full_name": "owner/Horizon"}, "ref": f"release/v2.0.0-{base[:12]}"},
        "body": "Highlights\n<!-- release-checklist -->\nInternal checklist",
    }
    create = Mock()
    monkeypatch.setattr(subprocess, "run", create)
    calls = Mock(side_effect=[sha, "[]", sha, json.dumps([pr]), "c" * 40,
                              sha, json.dumps([pr]), base, ""])
    monkeypatch.setattr(release, "output", calls)
    release.publish()
    with pytest.raises(SystemExit, match="main changed"):
        release.publish()
    create.assert_not_called()
    release.publish()
    create.assert_called_once()
    assert create.call_args.args[0][:6] == ["gh", "release", "create", "v2.0.0", "--target", sha]
    assert create.call_args.kwargs["input"] == "Highlights\n\nPrevious notes."
