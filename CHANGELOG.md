# Changelog

Notable changes for Horizon users and contributors.

## 2.0.0 - 2026-12-24

**Upgrading to Horizon 2.0?** Read the [migration guide](docs/upgrading.md)
before running your next digest. The old `filtering` section is no longer valid.

### Breaking Changes

- Replace the global `filtering` section with `collection`, `processing` and
  `digest`. Remove the top-level `version` key. Score thresholds now apply to
  individual profiles; an unset threshold means no score cutoff for that profile.
- Update integrations that read stored items: scores, summaries, reasons and
  tags moved under `processing.analysis`. Localized output lives in
  `processing.artifacts`. Start a fresh MCP run instead of resuming old items.
- Python 3.11.5 or newer is required. Trafilatura is now a core dependency;
  remove `trafilatura` from installation extras.

### Added

- [Processing profiles](docs/profiles.md) let you define which articles belong
  together, how to score them and what to include in the briefing. Assign a
  profile to a source or let the model choose from all or selected profiles.
- Set the order of profile sections and [apply digest quotas by profile](https://github.com/Thysrael/Horizon/pull/181)
  instead of source category.
- The `tech-news` profile can [search past Markdown digests](docs/profiles.md#historical-news-search)
  for context on earlier developments. No external index is needed.
- Configure [ordered model fallback](docs/configuration.md) with separate
  endpoints and credentials per model. New provider options include
  [ChatGPT sign-in](docs/chatgpt.md), [LiteLLM](https://github.com/Thysrael/Horizon/pull/287)
  and [Atlas Cloud](https://github.com/Thysrael/Horizon/pull/259).
- Search X by [keyword](https://github.com/Thysrael/Horizon/pull/157) alongside
  account timelines. Extract full RSS articles with [Firecrawl, Outcrawl or SpecStream](docs/extractors.md).
- Deliver briefings to [WeChat](https://github.com/Thysrael/Horizon/pull/159),
  use STARTTLS for email and generate [Russian Markdown digests](https://github.com/Thysrael/Horizon/pull/263).
- Configure and run Horizon through the [agent skill](docs/agent-skill.md).
  Check the installed version with `horizon --version`.

### Changed

- RSS feeds on different hosts can load concurrently. Requests to the same
  host stay serialized, and rate-limited feeds respect `Retry-After`.
- Generate enrichment blocks together per language and reuse the prompt prefix
  across languages where the provider supports caching.
- Updated the OpenAI, Anthropic, Gemini and MiniMax defaults. Existing config
  files are not rewritten; check explicitly configured model names.

### Fixed

- Skip publication if all sources fail or no item receives a valid AI score.
  Exclude failed enrichments from published briefings.
- [Model fallback](https://github.com/Thysrael/Horizon/pull/301) now handles
  billing errors, server failures, connection failures and empty chat choices.
- Resolve [relative RSS links](https://github.com/Thysrael/Horizon/pull/299)
  after redirects, including `xml:base` and relative `Content-Location`.
  Preserve separate entries without article links.
- Preserve discussion and article text separately when merging duplicates.
  Keep the highest-scoring item as the primary story in a topic group.

### Removed

- OSS Insight collection ended after the upstream service shut down.
  Existing `sources.ossinsight` settings are ignored.
- The bundled daily GitHub Actions workflow is disabled. Check your own
  schedule if you used it to publish briefings.

### Security

- Strip credentials and query strings from RSS fallback URLs, redact provider
  tokens in webhook previews and limit streamed article response sizes.

## 1.0.0 (Legacy)

[`v1.0.0`](https://github.com/Thysrael/Horizon/tree/v1.0.0) retrospectively
marks the last commit before processing profiles. Its package metadata still
says `0.1.0`. It was not a GitHub Release and is no longer maintained.
