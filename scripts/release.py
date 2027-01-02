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
README = Path("README.md")
WHATS_NEW_START = "<!-- whats-new:start -->"
WHATS_NEW_END = "<!-- whats-new:end -->"
MAX_WHATS_NEW = 5
VERSION = r"\d+\.\d+\.\d+"


def output(*args: str) -> str:
    return subprocess.check_output(args, text=True).strip()


def project_version() -> str:
    version = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if not re.fullmatch(VERSION, version):
        raise SystemExit(f"Expected a stable X.Y.Z version, got {version}")
    return version


def changes(history: str, bump: str | None = None, *, allow_breaking_minor: bool = False) -> str:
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
        if bump != "minor" or not allow_breaking_minor:
            raise SystemExit("Breaking changes require a major release or explicit approval for a minor release.")
        print("Review these breaking changes and include migration steps in the release notes:")
        print("\n".join(groups["Breaking Changes"]))
    if groups["Added"] and bump == "patch":
        raise SystemExit("Features require at least a minor release.")
    if bump and not any(groups.values()):
        raise SystemExit("No releasable changes since the last tag.")
    return "\n\n".join(
        f"### {group}\n\n" + "\n".join(items) for group, items in groups.items() if items
    )


def pending_changes(bump: str | None = None, *, allow_breaking_minor: bool = False) -> str | None:
    base = f"v{project_version()}"
    if not output("git", "tag", "--merged", "HEAD", "--list", base):
        return None
    history = output("git", "log", "--no-merges", "--format=%B%x00", f"{base}..HEAD")
    return changes(history, bump, allow_breaking_minor=allow_breaking_minor)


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


def clean_headline(title: str) -> str:
    text = " ".join(title.split())
    if re.fullmatch(r"(?:Horizon\s+)?v?\d+\.\d+(?:\.\d+)?", text, flags=re.I):
        return ""
    headline = re.sub(
        r"^(?:Horizon\s+)?v?\d+\.\d+(?:\.\d+)?\s*[—–:-]\s*", "", text, flags=re.I
    )
    if "[" in headline or "]" in headline:
        raise SystemExit("Release title cannot contain '[' or ']'.")
    return headline


def default_headline(notes: str) -> str:
    subjects = []
    for line in notes.splitlines():
        match = re.match(r"^- (?:feat|(?:\w+)(?:\([^)]+\))?!)(?:\([^)]+\))?!?:\s+(.+)", line)
        if match:
            subject = re.sub(r"\s*\(#\d+\)\s*$", "", match.group(1)).strip().rstrip(".")
            if subject:
                subjects.append(subject[0].upper() + subject[1:])
    if not subjects:
        return "New Features and Improvements"
    return subjects[0] if len(subjects) == 1 else f"{subjects[0]} and More"


def release_label(tag: str, headline: str) -> str:
    return f"{tag}: {headline}"


def release_title(tag: str) -> str:
    """Reuse the What's New headline for major/minor releases; patches use the tag."""
    if not tag.endswith(".0") or not README.exists():
        return tag
    _, _, rest = README.read_text(encoding="utf-8").partition(WHATS_NEW_START)
    middle, _, _ = rest.partition(WHATS_NEW_END)
    match = re.search(rf"^- \*\*\[{re.escape(tag)}\s*[:—]\s+([^\]]+)\]\(", middle, re.M)
    return release_label(tag, match.group(1)) if match else tag


def readmes() -> list[Path]:
    return [README, *sorted(Path("docs/i18n").glob("README.*.md"))]


def whats_new_sections() -> dict[Path, tuple[str, str, str]]:
    """Validate every README before updating any release files."""
    sections = {}
    for readme in readmes():
        before, start, rest = readme.read_text(encoding="utf-8").partition(WHATS_NEW_START)
        middle, end, after = rest.partition(WHATS_NEW_END)
        if not start or not end:
            raise SystemExit(f"Missing What's New markers in {readme}.")
        sections[readme] = (before + start, middle, end + after)
    return sections


def write_whats_new(tag: str, headline: str) -> bool:
    repo = os.environ.get("GITHUB_REPOSITORY", "Thysrael/Horizon")
    entry = f"- **[{release_label(tag, headline)}](https://github.com/{repo}/releases/tag/{tag})**"
    changed = False
    for readme, (before, middle, after) in whats_new_sections().items():
        if re.search(rf"\[{re.escape(tag)}(?:\s|:|—|\])", middle):
            continue
        existing = [line for line in middle.strip().splitlines() if line.strip()]
        items = [entry, *existing][:MAX_WHATS_NEW]
        readme.write_text(f"{before}\n" + "\n".join(items) + f"\n{after}", encoding="utf-8")
        changed = True
    return changed


def prepare(bump: str, title: str = "", *, allow_breaking_minor: bool = False) -> None:
    headline = clean_headline(title)
    notes = pending_changes(bump, allow_breaking_minor=allow_breaking_minor)
    if notes is None:
        raise SystemExit(f"Publish v{project_version()} manually first. No matching tag on this branch.")
    if bump in ("minor", "major") and not headline:
        headline = default_headline(notes)
    previous = CHANGELOG.read_text(encoding="utf-8")
    intro, heading, rest = previous.partition("\n## ")
    if not heading or not rest or "(Unreleased)" in rest.splitlines()[0]:
        raise SystemExit("Finalize the previous changelog entry first.")

    target = output("uv", "version", "--bump", bump, "--dry-run", "--short", "--no-sync")
    if output("git", "tag", "--list", f"v{target}"):
        raise SystemExit(f"Tag v{target} already exists.")
    if bump in ("minor", "major"):
        whats_new_sections()
    subprocess.run(["uv", "lock", "--check"], check=True)
    subprocess.run(["uv", "version", "--no-sync", target], check=True)
    subprocess.run(["uv", "lock", "--check"], check=True)
    today = datetime.now(timezone.utc).date()
    CHANGELOG.write_text(
        f"{intro}\n## {target} - {today}\n\n{notes}\n{heading}{rest}", encoding="utf-8"
    )
    if bump in ("minor", "major"):
        write_whats_new(f"v{target}", headline)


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
        ["gh", "release", "create", tag, "--target", sha, "--title", release_title(tag),
         "--notes-file", "-"],
        input=f"{highlights.strip()}\n\n{notes.strip()}".strip(), text=True, check=True,
    )


def sync_whats_new() -> None:
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    rel = event.get("release") or {}
    tag = rel.get("tag_name") or ""
    if rel.get("draft") or rel.get("prerelease") or not re.fullmatch(r"v\d+\.\d+\.0", tag):
        return
    raw_headline = clean_headline(rel.get("name") or "")
    headline = raw_headline or "New Features and Improvements"
    if not write_whats_new(tag, headline):
        return
    repo = os.environ["GITHUB_REPOSITORY"]
    owner = repo.split("/")[0]
    branch = f"docs/whats-new-{tag}"
    existing = output("gh", "pr", "list", "--base", "main", "--head", branch, "--state", "open", "--json", "number")
    if json.loads(existing or "[]"):
        return
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], check=True)
    subprocess.run(["git", "add", *map(str, readmes())], check=True)
    subprocess.run(["git", "diff", "--cached", "--check"], check=True)
    subprocess.run(["git", "commit", "-m", f"docs(readme): add {tag} to What's New"], check=True)
    subprocess.run(["gh", "auth", "setup-git"], check=True)
    subprocess.run(["git", "push", "--force-with-lease", "origin", f"HEAD:refs/heads/{branch}"], check=True)
    prompt = (
        f"@{owner} — `{tag}` was published without a subtitle, so a placeholder title was used. "
        "Edit the READMEs on this branch if you want a custom phrasing, then squash and merge."
        if not raw_headline
        else f"@{owner} — synced `{release_label(tag, headline)}` from the published GitHub Release into the READMEs. Squash and merge, or edit the wording first."
    )
    output("gh", "pr", "create", "--base", "main", "--head", branch,
           "--title", f"docs(readme): add {tag} to What's New",
           "--assignee", owner, "--body", prompt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("remind")
    prepare_cmd = commands.add_parser("prepare")
    prepare_cmd.add_argument("bump", choices=["patch", "minor", "major"])
    prepare_cmd.add_argument("--title", default="")
    prepare_cmd.add_argument("--allow-breaking-minor", action="store_true",
                             help="Allow reviewed breaking changes in a minor release only.")
    commands.add_parser("publish")
    commands.add_parser("sync-whats-new")
    args = parser.parse_args()
    if args.command == "remind":
        remind(datetime.now(timezone.utc).date())
    elif args.command == "prepare":
        prepare(args.bump, args.title, allow_breaking_minor=args.allow_breaking_minor)
    elif args.command == "sync-whats-new":
        sync_whats_new()
    else:
        publish()
