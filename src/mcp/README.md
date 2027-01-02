# Horizon MCP

Horizon includes a built-in MCP server that exposes the native Horizon pipeline as staged tools and read-only resources.

The MCP layer does not reimplement Horizon business logic. It reuses the existing fetch, score, filter, enrich, and summarize modules from the main codebase.

## Tools

| Tool | Description |
| --- | --- |
| `hz_validate_config` | Validate Horizon config and required environment variables |
| `hz_fetch_items` | Fetch and deduplicate content into the `raw` stage |
| `hz_score_items` | Score items from a stage into `scored` |
| `hz_filter_items` | Filter scored items into `filtered` |
| `hz_enrich_items` | Enrich filtered items into `enriched` |
| `hz_generate_summary` | Generate markdown from a stage |
| `hz_run_pipeline` | Run fetch -> score -> filter -> enrich -> summarize |
| `hz_list_runs` | List recent run artifacts |
| `hz_get_run_meta` | Read metadata for a run |
| `hz_get_run_stage` | Read items from a run stage |
| `hz_get_run_summary` | Read a generated summary |
| `hz_get_metrics` | Read in-memory server metrics |

## Resources

- `horizon://server/info`
- `horizon://metrics`
- `horizon://runs`
- `horizon://runs/{run_id}/meta`
- `horizon://runs/{run_id}/items/{stage}`
- `horizon://runs/{run_id}/summary/{language}`
- `horizon://config/effective`

## Install and Start

```bash
uv sync
uv run horizon-mcp
```

| Option | Default | Description |
|--------|---------|-------------|
| `-l`, `--log-level LEVEL` | `INFO` | Logging level (DEBUG/INFO/WARNING/ERROR/CRITICAL) |

The server runs over stdio and is intended to be launched by an MCP client. Stdout is reserved for the MCP protocol; progress, logs, warnings, and errors are written to stderr through one shared Rich console.

### Workspace and application version

Each `horizon-mcp` process uses one trusted workspace and one configuration file.
Set `HORIZON_PATH` in the server environment (default: startup working directory).
The config defaults to `<workspace>/data/config.json`. For a custom file, set
`HORIZON_MCP_CONFIG_PATH` before starting the server. Relative config and Profile
paths resolve from the workspace. Point to the actual file, not a symlink.

Omit `horizon_path` and `config_path` in tool calls. Older clients may still
pass matching paths. A different path returns `HZ_PATH_NOT_ALLOWED`. To switch
workspaces, use a separate server or restart with the new settings. See the
[client example](integration.md#workspace-and-config). The server always uses
the Horizon version that launched it.

## Run Artifacts

Each run writes artifacts under `<workspace>/data/mcp-runs/<run_id>/`:

- `meta.json`
- `raw_items.json`
- `scored_items.json`
- `filtered_items.json`
- `enriched_items.json`
- `summary-<lang>.md`

Both `hz_fetch_items` and `hz_run_pipeline` use
`collection.time_window_hours` when `hours` is omitted or null (24 hours by
default in the config). An explicit positive `hours` overrides the setting,
just like the CLI's `--hours`.

A non-empty `languages` list passed to `hz_run_pipeline` overrides
`ai.languages` for both enrichment and summary generation in that run. Omit it
or pass an empty list to use the configured languages. The override does not
modify the configuration file.

When `language` is omitted or null, `hz_generate_summary` and `hz_send_webhook`
use the first entry in `ai.languages` (`en` if empty). `hz_get_run_summary`
reads the most recently generated language for that run (`zh` for legacy runs
without language metadata). Pass `language` explicitly to select another version.

Fetch responses and run metadata include `fetch_status` and `fetch_report`.
Source reports preserve named failures, including partial failures within a
source type (for example, one unavailable RSS feed among several working feeds).
`hz_fetch_items` creates a new run. A supplied `run_id` must be unused; a
collision returns `HZ_RUN_ID_EXISTS` and leaves the existing run artifacts
unchanged. Continue a staged run with the `run_id` returned by the fetch step.
Scoring, filtering, enrichment and summary generation reload the server's
config at each stage. A saved run with different recorded paths cannot be
resumed on this server. Start the server with the original settings instead.

Like the CLI, `hz_run_pipeline` stops before scoring if there is no new content.
It returns the fetch report, `null` for skipped stages, and an empty `summaries`
list. If every attempted source failed, it returns `HZ_FETCH_FAILED` with the
`run_id` and fetch report instead. `hz_fetch_items` still returns diagnostics
in both cases. If scoring and filtering leave no items, the pipeline generates
an empty digest as usual.

As in the CLI, enriched summaries include only items with an artifact in the
requested language. The enrichment counts `enriched`, `partial` and `failed`
cover items with all, some or none of the requested languages, respectively.
If items were selected, the pipeline skips languages with no usable output.
If every selected item fails enrichment, `hz_enrich_items`
and `hz_run_pipeline` return `HZ_ENRICHMENT_FAILED`. The filtered items and
failure details remain available. Retry `hz_enrich_items` before generating a
summary for that run. To skip enrichment intentionally, use `enrich: false`
on a new pipeline run.

`total_fetched` in a summary counts entries before exclusions and cross-source
deduplication (`raw_before_merge`). `fetched` counts the items saved for scoring
after global exclusions, pinned-profile exclusions and merging. Automatic and
candidate routes apply the resolved profile's exclusions in the scoring stage,
before the scoring prompt. Re-fetch to apply changed pre-merge rules to source items.

Rerunning a stage replaces its output and clears later stages, their statistics,
and all saved run summaries. For example, scoring again keeps the raw items but
discards earlier filtering and enrichment results. By default, `hz_generate_summary`
uses the last available stage in `raw → scored → filtered → enriched` order,
even when that stage contains no items.

A summary has the date (UTC) on which its run was created. With
`save_to_horizon_data`, it replaces a saved digest of that day and language.

## Design Principles

1. Keep Horizon as the single source of business logic.
2. Preserve staged re-entry so a run can continue from intermediate artifacts.
3. Default to no extra side effects unless explicitly requested.

## Client Setup

See [integration.md](integration.md).
