"""Remind the maintainer, prepare a version bump or publish a CI-tested release PR."""

import argparse
import json
import os
import re
import subprocess
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path


CHANGELOG = Path("CHANGELOG.md")
VERSION = r"\d+\.\d+\.\d+"


def output(*args: str) -> str:
    return subprocess.check_output(args, text=True).strip()


def project_version() -> str:
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if not re.fullmatch(VERSION, version):
        raise SystemExit(f"Expected a stable X.Y.Z version, got {version}")
    return version


def changes(history: str, bump: str | None = None) -> str:
    groups = {name: [] for name in ("Breaking Changes", "Added", "Fixed", "Performance", "Other")}
    for commit in history.split("\0"):
        title, _, body = commit.strip().partition("\n")
        match = re.match(r"^(\w+)(?:\([^)]+\))?(!)?:\s+", title)
        kind = match[1] if match else None
        if (match and match[2]) or re.search(r"^BREAKING[ -]CHANGE:", body, re.M):
            group = "Breaking Changes"
        elif kind in {"docs", "ci", "test", "refactor", "style", "build", "chore"} or not title:
            continue
        else:
            group = {"feat": "Added", "fix": "Fixed", "perf": "Performance"}.get(kind, "Other")
        groups[group].append(f"- {title}")

    if groups["Breaking Changes"] and bump not in (None, "major"):
        raise SystemExit("Breaking changes require a major release.")
    if groups["Added"] and bump == "patch":
        raise SystemExit("Features require at least a minor release.")
    if bump and not any(groups.values()):
        raise SystemExit("No releasable changes since the last tag.")
    return "\n\n".join(
        f"### {group}\n\n" + "\n".join(items) for group, items in groups.items() if items
    )


def pending_changes(bump: str | None = None) -> str | None:
    base = f"v{project_version()}"
    if not output("git", "tag", "--merged", "HEAD", "--list", base):
        return None
    history = output("git", "log", "--no-merges", "--format=%B%x00", f"{base}..HEAD")
    return changes(history, bump)


def remind(today: date) -> None:
    # Count weeks from a Monday, not ISO week numbers (some years have 53 weeks).
    if (today - date(2026, 12, 28)).days // 7 % 2:
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    owner = repo.split("/")[0]
    url = f"https://github.com/{repo}"
    tag = f"v{project_version()}"
    notes = pending_changes()
    if notes == "":
        return
    if notes is None:
        summary = (
            f"No tag for {tag} on main. [Review the changelog]({url}/blob/main/CHANGELOG.md) "
            "and finish the current release before preparing another one."
        )
    else:
        summary = (
            f"[Compare changes since {tag}]({url}/compare/{tag}...main) · "
            f"[Prepare a release]({url}/actions/workflows/release.yml)\n\n"
            + "\n".join(notes.splitlines()[:30])
        )
    marker = "<!-- horizon-release-reminder -->"
    body = f"{marker}\n@{owner} — release check-in for {today}. Close this issue to dismiss.\n\n{summary}"
    issues = f"repos/{repo}/issues"
    number = output(
        "gh", "api", "--paginate", f"{issues}?state=open&per_page=100", "--jq",
        f'.[] | select(.user.login == "github-actions[bot]" and (.pull_request == null) '
        f'and ((.body // "") | startswith("{marker}"))) | .number',
    )
    if number:
        output("gh", "issue", "comment", number.splitlines()[0], "--body", body)
    else:
        output("gh", "issue", "create", "--title", "Horizon release check-in",
               "--assignee", owner, "--body", body)


def prepare(bump: str) -> None:
    notes = pending_changes(bump)
    if notes is None:
        raise SystemExit(f"Publish v{project_version()} manually first. No matching tag on this branch.")
    previous = CHANGELOG.read_text(encoding="utf-8")
    intro, heading, rest = previous.partition("\n## ")
    if not heading or not rest or "(Unreleased)" in rest.splitlines()[0]:
        raise SystemExit("Finalize the previous changelog entry first.")

    target = output("uv", "version", "--bump", bump, "--dry-run", "--short", "--no-sync")
    if output("git", "tag", "--list", f"v{target}"):
        raise SystemExit(f"Tag v{target} already exists.")
    subprocess.run(["uv", "lock", "--check"], check=True)
    subprocess.run(["uv", "version", "--no-sync", target], check=True)
    subprocess.run(["uv", "lock", "--check"], check=True)
    today = datetime.now(timezone.utc).date()
    CHANGELOG.write_text(
        f"{intro}\n## {target} - {today}\n\n{notes}\n{heading}{rest}", encoding="utf-8"
    )


def publish() -> None:
    repo = os.environ["GITHUB_REPOSITORY"]
    sha = output("git", "rev-parse", "HEAD")
    pulls = json.loads(output("gh", "api", f"repos/{repo}/commits/{sha}/pulls"))
    for pr in pulls:
        if (
            pr["merged_at"]
            and pr["merge_commit_sha"] == sha
            and pr["base"]["ref"] == "main"
            and pr["user"]["login"] == "github-actions[bot]"
            and (pr["head"]["repo"] or {}).get("full_name") == repo
            and pr["head"]["ref"].startswith("release/v")
        ):
            break
    else:
        print("Not a merged Horizon release PR; nothing to publish.")
        return

    version = project_version()
    tag = f"v{version}"
    parent = output("git", "rev-parse", "HEAD^")
    if pr["head"]["ref"] != f"release/{tag}-{parent[:12]}":
        raise SystemExit("Release version or main changed after preparation. Review before tagging.")
    section = CHANGELOG.read_text(encoding="utf-8").partition("\n## ")[2].partition("\n## ")[0]
    heading, _, notes = section.partition("\n")
    if not heading.startswith(f"{version} - ") or not notes.strip():
        raise SystemExit(f"Missing changelog for {tag}.")
    highlights, marker, _ = (pr["body"] or "").partition("<!-- release-checklist -->")
    if not marker:
        raise SystemExit("Missing release checklist in PR description.")
    existing = output("git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}")
    if existing:
        if existing.splitlines()[-1].split()[0] != sha:
            raise SystemExit(f"Refusing to publish over existing tag {tag}.")
        print(f"{tag} already points to the tested commit; skipping.")
        return
    subprocess.run(
        ["gh", "release", "create", tag, "--target", sha, "--title", f"Horizon {tag}",
         "--notes-file", "-"],
        input=f"{highlights.strip()}\n\n{notes.strip()}".strip(), text=True, check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("remind")
    commands.add_parser("prepare").add_argument("bump", choices=["patch", "minor", "major"])
    commands.add_parser("publish")
    args = parser.parse_args()
    if args.command == "remind":
        remind(datetime.now(timezone.utc).date())
    elif args.command == "prepare":
        prepare(args.bump)
    else:
        publish()
