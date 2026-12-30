# Contributing to Horizon

Thanks for your interest in contributing to Horizon.

## Ways to Contribute

You can contribute in more than one way:

- Report bugs or suggest features by opening an issue
- Improve code, documentation, or examples through pull requests
- Contribute reusable processing profiles for new content domains
- Share valuable news sources with the community through the website

## Reporting bugs

Describe the workflow, what went wrong for the user, and how you found the
problem. Include the smallest steps or input that reproduce it. A production
incident isn't required: if you use a mock, explain how the input can arise
in supported use, for example by linking to an upstream API contract.

AI-assisted reports are welcome. Please verify the behavior yourself and
distinguish what you observed from what you inferred. Avoid filing batches of
speculative issues from automated scans. We prioritize reproducible problems
that affect real-world use.

Use **one issue** for examples that share a root cause or show the same
failure in one module. If an issue already covers the problem, add your
example there. Keep unrelated bugs separate.

We may close reports as **not planned** if they only demonstrate a hypothetical
state with no clear impact on users. New evidence is welcome on the original issue.

## Code Contributions

If you want to contribute code or docs:

1. Fork the repository
2. Create a new branch
3. Make your changes
4. Open a pull request with a clear description

Please keep pull requests focused and easy to review.

### README translations

The [English README](README.md) is the source of truth. We welcome community
translations in any language, including AI-assisted translations.

Before merging, we require a human review of the translated text against the
English README for accuracy and natural phrasing. You can do this yourself if
you’re fluent in the target language. Please confirm the review in the PR
description or a comment.

Contributing a translation doesn’t commit you to maintaining it. Feature PRs
only need to update the English version. Community translations may lag behind,
and maintainers may remove translations that are substantially out of date.

To add a language:

1. Create `docs/i18n/README.<language-code>.md` (for example, `README.fr.md`).
   Use `../` for other files in `docs/` and `../../` for repository-root links.
2. Update the language row in the English README and [all translations](docs/i18n/).
   Use each language's native name and bold the current language.
3. Keep the `<!-- whats-new:start -->` and `<!-- whats-new:end -->` markers
   intact. Release automation discovers these files and adds major and minor
   release headlines automatically. You can translate the headlines without
   changing their version tags or links.

### Digest translations

Copy [en.json](src/ai/locales/en.json) to `src/ai/locales/<language-tag>.json`
(for example, `ur-Latn.json`). Set `direction` to `ltr` or `rtl` for the script.
Translate every label, keeping the Markdown and named arguments. You can reorder
arguments and adapt dates: `{dt.day}` and `{dt:%d}` both use `dt`.
For localized section headings, add the tag to `display_names` in each relevant
`profiles/<id>/profile.json`.

Run `uv run pytest tests/test_summarizer.py tests/test_rtl_layout.py` and confirm
in the PR that a fluent speaker reviewed the translation.

### Where to put code

- Give each module a clear responsibility. For example, the orchestrator decides when to publish; the publisher decides how to deliver a digest.
- Keep related behavior together. Changing how one source parses a feed should rarely require edits to the rest of the pipeline.
- Keep a helper near its caller until another part of Horizon needs the same behavior.
- Use public interfaces across packages. Avoid circular imports and dependencies on another package's private helpers.
- Treat the current layout as a guide. If a new responsibility doesn't fit an existing module, introduce one and explain the boundary in your PR.

### PR titles and commits

We recommend [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)
for PR titles and commits on `main`: `type(scope): description`. The scope is
optional. Use a short English description that says what the change does:

- `feat(profiles): add a finance news profile`
- `fix(rss): resolve relative article links after redirects`
- `perf(ai): reuse prompt prefixes across languages`
- `docs: explain how to configure model fallback`

Use `feat` for new features, `fix` for bug fixes, and `perf` for performance
improvements. Other common types are `docs`, `test`, `refactor`, `ci`, `build`,
`style`, `chore`, and `revert`.

For a breaking change, add `!` before the colon and explain who is affected
and what they must do in the PR summary. For example:

```text
feat(config)!: split collection settings from digest settings

BREAKING CHANGE: Move filtering.time_window_hours to collection.time_window_hours.
```

We recommend **Squash and merge** for focused PRs. Maintainers should check
the final commit title and preserve any `BREAKING CHANGE:` footer. You don't
need to rewrite your branch's commits or update `CHANGELOG.md` yourself.

## Contribute a Processing Profile

A processing profile is a reusable editorial policy for one content domain. It
defines what content belongs to the domain, how Horizon scores it, and which
content blocks Horizon generates. Profiles are prompt and JSON files, so adding
one does not require changing Python code.

Add a new directory under `profiles/<id>/` containing:

- `profile.json` for the profile contract and output blocks
- `match.md` for content routing rules
- `analysis.md` for the scoring rubric
- `enrichment.md` for output instructions

Built-in profiles participate in automatic routing. Contributions should
therefore describe a clear content domain, be useful beyond one person's source
list, and avoid overlapping an existing profile without a meaningful difference
in evaluation or output. Keep personal thresholds and topic-deduplication
preferences in runtime configuration rather than the profile.

See [Processing Profiles](docs/profiles.md#contributing-a-profile) for the full
format and submission checklist.

## Share Sources

Horizon also welcomes **source contributions**, not just code.

If you discover high-quality sources worth sharing with other users, please submit them via **[horizon1123.top](https://horizon1123.top)**.

Good examples include:

- niche RSS or Atom feeds
- valuable Hacker News or Reddit sources
- notable GitHub repositories or release sources
- high-signal Telegram channels
- other reliable tech news sources

## Before You Submit

Please make sure your contribution is:

- relevant to Horizon users
- clear and well-described
- respectful of copyright and platform rules

## Questions

If you are unsure whether something fits, feel free to start a thread in [GitHub Discussions](https://github.com/Thysrael/Horizon/discussions) or open an issue first.
