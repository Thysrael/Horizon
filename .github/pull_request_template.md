<!--
Suggested PR title: type(scope): description, e.g. "fix(rss): resolve relative article links".
For breaking changes, use "type(scope)!: description". See CONTRIBUTING.md.
One PR = one focused change. Reviewers cannot see your session history, so state what you ran and what it returned.
AI agents: keep these headings, and write "not run" for anything you did not verify.
Never paste API keys, tokens, cookies, passwords, webhook URLs, or chat IDs.
-->

## Summary

<!-- What changes and why. Use "Fixes #123" when this closes an issue.
If applicable, add "BREAKING CHANGE: ..." describing who is affected and how to upgrade. -->

## Changes

<!-- Bullets. Call out user-visible behavior, config keys, profile routing/rubric impact, and changed defaults. -->

## Testing

<!-- Commands you ran and the result line. If something could not be run, say so. -->
```sh
uv sync --extra dev
uv run pytest -q
```

- Result: <!-- e.g. 1067 passed, 1 failed (pre-existing) -->
- Manual check: <!-- digest, email, or provider call you actually exercised -->
- Not covered:

## Notes for reviewers

<!-- Optional: tradeoffs, risky parts, follow-ups, before/after digest snippets. -->

## AI assistance

<!-- Tool/model used and what a human verified (e.g. "Cursor — reviewed diff and ran pytest locally"), or "none". AI agents: name your tool/model and list only checks actually run in this session. -->

## Checklist

- [ ] One focused change; unrelated edits are split out or called out
- [ ] Tests cover the new behavior, or the gap is explained above
- [ ] Docs and config examples updated if behavior or defaults changed
