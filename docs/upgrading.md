---
layout: default
title: Upgrading Horizon
---

# Upgrading to Horizon 2.0

If your `config.json` contains a top-level `filtering` or `version` key,
Horizon 2.0 will reject it. Follow the steps below before your next run.
If you already use `processing`, `collection` and `digest` without those old
keys, skip to [Check your installation](#check-your-installation).

## Back up your current setup

Pause scheduled runs. Record your current commit (`git rev-parse HEAD`) or
image ID and save a private copy of your config, `.env` and data directory
outside the checkout. Use the actual paths from `--config`, `--data-dir` or
your Docker mounts. Keep existing Markdown summaries; they need no conversion.

## Move the old settings

Edit a copy of your configuration. Keep `ai`, `sources` and delivery settings
in place. The examples below show **only the sections to replace**, not a
complete configuration.

Before, using the [pre-profile example](https://github.com/Thysrael/Horizon/blob/v1.0.0/data/config.example.json):

```json
{
  "version": "1.0",
  "filtering": {
    "ai_score_threshold": 6.0,
    "time_window_hours": 24,
    "max_items": null,
    "category_groups": {},
    "default_group": "other",
    "default_group_limit": null
  }
}
```

After, keeping the same numeric cutoff for all five built-in profiles:

```json
{
  "collection": {
    "time_window_hours": 24
  },
  "processing": {
    "default_profile": "tech-news",
    "profile_settings": {
      "tech-news":      { "threshold": 6.0 },
      "tech-blog":      { "threshold": 6.0 },
      "finance-news":   { "threshold": 6.0 },
      "ai-creator":     { "threshold": 6.0 },
      "flightsim-news": { "threshold": 6.0 }
    }
  },
  "digest": {
    "max_items": null,
    "category_groups": {},
    "default_group": "other",
    "default_group_limit": null
  }
}
```

- Delete `version` and `filtering`. Do **not** set `version` to `"2.0"`.
- Move your own positive `time_window_hours` to `collection`. Move the four
  quota settings shown above to `digest`, keeping their values. Quotas still
  use source categories by default.
- Use your old `ai_score_threshold` for each profile you use. The old example
  used `6.0`, but the old default when omitted was `7.0`. In 2.0, a missing
  or `null` threshold disables score filtering for that profile. Include any
  custom profiles and remove entries for profiles you don't have installed.
- A source without `profile` now uses AI routing. `default_profile` is a
  fallback, not a forced route. To skip the classification call, set
  `"profile": "tech-news"` directly on each relevant feed or source entry.
  Different [profile rubrics](profiles.md) may select different stories even
  at the same cutoff.

## Check your installation

- Use Python 3.11.5 or newer. Remove the `trafilatura` extra from `uv sync`,
  pip requirements or Docker `EXTRAS`; keep any other extras you need.
- If you copied the old OpenAI example, replace `gpt-4` with a model available
  to your account. The new OpenAI example uses `gpt-5.6-sol`. Do not rename
  Azure deployments based on the OpenAI example.
- Remove `sources.ossinsight` if present. The service has shut down.
- The Docker container now runs as user and group 1000 instead of 10001. If
  `id -u` or `id -g` shows another number, set `HORIZON_UID` and `HORIZON_GID`
  in `.env`. If an earlier container created files in `data/`, make them yours:
  `sudo chown -R "$(id -u):$(id -g)" data`.
- If you relied on `.github/workflows/daily-summary.yml`, set up a replacement
  schedule before resuming automatic delivery. The bundled workflow is disabled.

## Validate before sending a briefing

From the 2.0 checkout, run these checks against the edited config. They do not
fetch articles, call an AI model or send messages.

```sh
uv run --locked horizon --version
uv run --locked python skills/horizon/scripts/horizon_ops.py validate_config \
  --params '{"config_path":"data/config.json"}'
```

Substitute your config path if different. Expect `Horizon 2.0.0` for the
initial 2.0 build and `"ok": true` for a valid config. Check `data.missing_env`,
`data.warnings`, the collection window and the digest limits too. This check
does not test live credentials. Before resuming scheduled delivery, run once
with email, webhook and WeChat disabled and inspect the generated digest.
That run can incur normal model costs.

## If you use MCP or process saved items

Start a new run with a new ID. Old item JSON is not a 2.0 checkpoint.
Read `score`, `reason`, `summary` and `tags` from `processing.analysis` instead
of the top-level `ai_*` fields. Check that analysis exists before reading it.
Localized output is under `processing.artifacts` by language. In MCP results,
`score_items` reports `selected` instead of `above_threshold`, and `filter_items`
reports `threshold_override` instead of a single effective `threshold`.

## Roll back

Stop the scheduler and switch back to the commit or image you recorded. Restore
the matching config and data backup, then reinstall that version's dependencies
or restart its container. Do not use the 2.0 config with pre-profile code.
