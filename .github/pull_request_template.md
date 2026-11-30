<!--
One PR = one focused change. Reviewers cannot see your session history, so state what you ran and what it returned.
AI agents: keep these headings, and write "not run" for anything you did not verify.
Never paste API keys, webhook URLs, or chat IDs.
-->

## Summary

<!-- What changes and why. Use "Fixes #123" when this closes an issue. Put breaking changes or migration steps here. -->

## Changes

<!-- Bullets. Call out user-visible behavior, config keys, and changed defaults. -->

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

## Checklist

- [ ] One focused change; unrelated edits are split out or called out
- [ ] Tests cover the new behavior, or the gap is explained above
- [ ] Docs and config examples updated if behavior or defaults changed

<!-- AI-assisted? Name the tool; write "none" otherwise. -->
AI assistance:
