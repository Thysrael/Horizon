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
    translations = tmp_path / "docs/i18n"
    translations.mkdir(parents=True)
    for readme in (release.README, translations / "README.fr.md", translations / "README.es.md"):
        readme.write_text(
            "## What's New\n\n<!-- whats-new:start -->\n"
            "- **[v2.0.0: Custom Profiles](https://github.com/owner/Horizon/releases/tag/v2.0.0)**\n"
            "<!-- whats-new:end -->\n"
        )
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


def test_reviewed_breaking_changes_keep_the_warning_and_never_allow_patch():
    history = "fix(docker)!: require an env file\0refactor: update config\n\nBREAKING CHANGE: rename keys"
    notes = release.changes(history, "minor", allow_breaking_minor=True)
    assert notes == release.changes(history, "major")
    assert notes == "### Breaking Changes\n\n- fix(docker)!: require an env file\n- refactor: update config"
    with pytest.raises(SystemExit, match="Breaking changes"):
        release.changes(history, "patch", allow_breaking_minor=True)


@pytest.mark.skipif(not shutil.which("uv"), reason="uv is required for release preparation")
def test_prepare_updates_project_lock_changelog_and_whats_new(project, monkeypatch):
    monkeypatch.setenv("UV_OFFLINE", "1")
    subprocess.run(["uv", "lock"], check=True)
    real_output = release.output
    git = Mock(side_effect=["v2.0.0", "feat(review): add weekly review (#310)\0fix: parse dates\0", ""])
    monkeypatch.setattr(release, "output", lambda *args: git(*args) if args[0] == "git" else real_output(*args))
    release.prepare("minor")
    assert release.project_version() == "2.1.0"
    assert tomllib.loads((project / "uv.lock").read_text())["package"][0]["version"] == "2.1.0"
    text = release.CHANGELOG.read_text()
    assert text.index("## 2.1.0") < text.index("### Added") < text.index("### Fixed") < text.index("## 2.0.0")
    title = release.release_title("v2.1.0")
    assert title == "v2.1.0: Add weekly review"
    for readme in release.readmes():
        whats_new = readme.read_text()
        assert whats_new.index(title) < whats_new.index("v2.0.0: Custom Profiles")


def test_sync_only_updates_missing_translations(project):
    translation = project / "docs/i18n/README.pt-BR.md"
    translation.write_text("<!-- whats-new:start -->\n<!-- whats-new:end -->\n")
    original = release.README.read_text()
    assert release.write_whats_new("v2.0.0", "Translated headline")
    assert "v2.0.0: Translated headline" in translation.read_text()
    assert release.README.read_text() == original
    assert not release.write_whats_new("v2.0.0", "Translated headline")


@pytest.mark.parametrize("title", [
    "v2.1.0: Weekly Review",
    "Horizon v2.1.0: Weekly Review",
    "Horizon v2.1.0 — Weekly Review",
])
def test_sync_whats_new_from_manual_github_release(project, monkeypatch, title):
    event_file = project / "event.json"
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
    runs = Mock()
    outputs = Mock(side_effect=["[]", "created", "[]", "created"])
    monkeypatch.setattr(subprocess, "run", runs)
    monkeypatch.setattr(release, "output", outputs)

    # Already present (v2.0.0) or patch release (v2.0.1) should be ignored.
    for tag in ("v2.0.0", "v2.0.1"):
        event_file.write_text(json.dumps({"release": {"tag_name": tag, "name": f"{tag}: Fix"}}))
        release.sync_whats_new()
    runs.assert_not_called()

    # Manual minor release with explicit subtitle syncs title and opens a PR.
    event_file.write_text(json.dumps({"release": {"tag_name": "v2.1.0", "name": title}}))
    release.sync_whats_new()
    for readme in release.readmes():
        assert "v2.1.0: Weekly Review" in readme.read_text()
    pr_args = outputs.call_args.args
    assert pr_args[:3] == ("gh", "pr", "create")
    assert pr_args[pr_args.index("--assignee") + 1] == "owner"
    assert "v2.1.0: Weekly Review" in pr_args[-1]

    # Manual minor release without subtitle uses placeholder and asks maintainer.
    event_file.write_text(json.dumps({"release": {"tag_name": "v2.2.0", "name": "v2.2.0"}}))
    release.sync_whats_new()
    assert "published without a subtitle" in outputs.call_args.args[-1]


@pytest.mark.skipif(not shutil.which("uv"), reason="uv is required for release preparation")
def test_prepare_patch_skips_whats_new(project, monkeypatch):
    monkeypatch.setenv("UV_OFFLINE", "1")
    subprocess.run(["uv", "lock"], check=True)
    real_output = release.output
    before = {readme: readme.read_text() for readme in release.readmes()}
    git = Mock(side_effect=["v2.0.0", "fix: parse dates\0", ""])
    monkeypatch.setattr(release, "output", lambda *args: git(*args) if args[0] == "git" else real_output(*args))
    release.prepare("patch")
    assert release.project_version() == "2.0.1"
    assert release.release_title("v2.0.1") == "v2.0.1"
    assert {readme: readme.read_text() for readme in release.readmes()} == before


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
    assert create.call_args.args[0][:8] == [
        "gh", "release", "create", "v2.0.0", "--target", sha, "--title", "v2.0.0: Custom Profiles"
    ]
    assert create.call_args.kwargs["input"] == "Highlights\n\nPrevious notes."
