---
layout: default
title: Configuration Guide
---

# Configuration Guide

Horizon is configured through a `.env` file for secrets, a JSON file for runtime settings, and processing profiles for analysis and enrichment prompts. The JSON file defaults to `data/config.json`; profiles default to `profiles/`.

## Configuration Paths

`horizon`, `horizon-wizard`, `horizon-webhook`, and `horizon-wechat` all resolve configuration and state paths the same way:

| Option | Effect |
| --- | --- |
| `-d`, `--data-dir PATH` | Changes the state directory used for summaries, subscribers, and the default `<data-dir>/config.json` path. |
| `-c`, `--config PATH` | Uses an explicit config file without changing the state directory. |

```bash
uv run horizon --data-dir /srv/horizon
uv run horizon --config /etc/horizon/config.json
uv run horizon --data-dir /srv/horizon --config /etc/horizon/config.json
```

When both options are present, configuration is loaded from `--config`, while summaries and subscribers remain under `--data-dir`. Because this logic is identical across all three CLIs, passing the same `-d`/`-c` flags to each one keeps them pointed at the same files — for example, generating a config with `horizon-wizard --data-dir /srv/horizon`, then running `horizon --data-dir /srv/horizon` and testing with `horizon-webhook --data-dir /srv/horizon`.

Without either flag, all three default to `data/config.json`. To bootstrap a custom location without the wizard, initialize it manually:

```bash
mkdir -p /etc/horizon
cp data/config.example.json /etc/horizon/config.json
```

## Run one profile

Use the profile ID from `profile.json`, not its translated heading:

```bash
uv run horizon -p tech-news
uv run horizon --profile tech-news --include-unrouted --hours 48
```

Horizon skips unrelated sources **before fetching**. A source pinned to
`tech-news` is included, as is one with `["tech-news", "tech-blog"]` as its
candidate list. Candidate lists still use normal AI routing: an item routed
to `tech-blog` is dropped before scoring. Sources with no profile or with
`"profile": "auto"` are skipped unless you pass `--include-unrouted`, which
can add collection and classification costs.

This mode writes `horizon-<date>-<profile>-<language>.md` under
`<data-dir>/summaries/`, alongside the full briefing. It skips GitHub Pages,
subscription checks and notifications (including failure notifications).
Run without `--profile` for the usual full briefing and configured delivery.

## Interactive Wizard

`horizon-wizard` asks about your interests and generates `data/config.json` from matched presets and, optionally, AI recommendations:

```bash
uv run horizon-wizard
```

| Option | Default | Description |
|--------|---------|-------------|
| `-d`, `--data-dir PATH` | `data` | Path to the data directory |
| `-c`, `--config PATH` | `<data-dir>/config.json` | Path to config file |
| `-l`, `--log-level LEVEL` | `WARNING` | Logging level (DEBUG/INFO/WARNING/ERROR/CRITICAL) |

The wizard checks word boundaries for ASCII preset terms, including `C++` and `.NET`.
For example, `REST` matches “REST APIs” but skips “interested”.
Only the wizard lets three- and four-letter terms match a plural `s` or a version
number, as in `LLMs` and `GPT4`. Exclusion filters do not expand these suffixes.

## Terminal Icons

The `display.icon_style` setting controls icons printed to the terminal:

```json
{
  "display": {
    "icon_style": "nerd"
  }
}
```

Supported styles:

| Value | Description |
| --- | --- |
| `emoji` | Color emoji icons. This is the default when `display` is omitted. |
| `nerd` | Monochrome Nerd Font icons. Requires a Nerd Font in the terminal. |
| `ascii` | ASCII-only markers for terminals without Unicode icon support. |

This setting affects terminal output only. Icons embedded in generated Markdown
and webhook message content are unchanged.

## Run Summary

At the end of `horizon`, `Publication` lists the languages saved locally. Check `Delivery` separately: `Webhook 2/3` means two of three messages succeeded. Email counts recipients accepted by the SMTP server, and WeChat counts complete digests, even when sent in chunks. `skipped` means a language was filtered out or the email list was empty.

`Completed with warnings` keeps exit code 0. For example, a failed delivery or Pages copy does not invalidate the local digest. A fatal error, such as every active source failing, still exits with a nonzero code.

If you press Ctrl+C, `horizon`, `horizon-webhook`, and `horizon-wechat` exit with status 130. This keeps a shell command such as `horizon && publish` from running the next step after an interruption.

## Processing Profiles

Profiles define how to evaluate and present content; the runtime configuration
defines what you collect, how much you keep, and where it goes. Use `tech-news`
for events and context, `tech-blog` for engineering lessons, `finance-news` for
market developments, or `ai-creator` for content ideas.

The `processing` section controls profile discovery and the fallback used when
automatic matching cannot select a profile:

```json
{
  "processing": {
    "profiles_dir": "profiles",
    "default_profile": "tech-news",
    "profile_settings": {
      "tech-news": {
        "threshold": 7.0,
        "topic_dedup": true
      },
      "tech-blog": {
        "threshold": 4.0,
        "topic_dedup": false
      }
    }
  }
}
```

- `profiles_dir`: Directory containing one subdirectory per processing profile.
- `default_profile`: ID of a profile present in `profiles_dir`.
- `profile_settings`: User preferences keyed by profile ID. `threshold` accepts
  `0` through `10` or `null` for no score filter; `topic_dedup` defaults to
  `true`. Unknown profile IDs are rejected when Horizon starts.

Each profile owns its matching, analysis, and enrichment behavior. Runtime
filtering preferences stay in the main JSON configuration. See [Processing
Profiles](profiles.md) for the file layout, complete schema, source routing
rules, and block tool permissions.

## AI Providers

Configure which AI model analyzes and enriches your content.

Set `ai.languages` to `["ru"]` for Russian Markdown digests or `["en", "ru"]`
to produce both English and Russian digests. The same language setting applies
to the overview and individual articles in multipart Markdown webhooks, webhook
message titles, Feishu/Lark collapsible cards, and WeChat delivery notes.

Set `ai.languages` to `["ar"]` for Modern Standard Arabic digests. GitHub Pages
posts and email summaries are laid out right to left for Arabic (`ar`) and for
the other right-to-left tags `fa`, `he` and `ur`. Regional tags such as
`ar-SA` also use right-to-left layout and inherit Arabic labels.
When there is no exact locale, an explicit `Arab` or `Hebr` script selects
right-to-left layout (for example, `pa-Arab`), while `Latn` selects left-to-right.

Fixed interface text (headings, labels, dates, message titles) is built in for
`en`, `zh`, `ru`, `ar`, `fr`, `pa` (Punjabi, Gurmukhi), and `si` (Sinhala).
An exact locale match takes priority. A base
locale can opt in to sharing its labels with regional variants by setting
`"inherit_regions": true` alongside `"direction"` in its JSON file. This defaults
to false. Arabic, French and Russian opt in. Only a two-letter or three-digit
region qualifies. For example, `fr-CA` inherits French labels, while `ar-Latn`
and `zh-TW` fall back to English. This affects fixed labels and the profile names
used as section headings. AI-generated
content still follows the requested language.

Label and profile name lookups ignore case and treat `_` and `-` alike. For example,
`UR_latn` and `ur-Latn` both select Roman Urdu (left to right), distinct from `ur`.
See [Digest translations](../CONTRIBUTING.md#digest-translations) to add labels.

For eligible ChatGPT subscribers, [Sign in with ChatGPT](chatgpt.md) provides an
optional `openai-chatgpt` provider using the official ChatGPT plan-usage flow.
Run `uv run horizon-chatgpt login`, then select a model with
`uv run horizon-chatgpt models`, or choose `openai-chatgpt` in `horizon-wizard`.
This provider uses saved OAuth credentials instead of an API key.

`api_key_env` is always an environment variable name, not the API key value.
Store secrets in `.env` or your shell environment, then point `api_key_env` at
that variable:

```bash
OPENAI_API_KEY=sk-your-key
GOOGLE_API_KEY=your-gemini-key
```

When Horizon starts, environment variables have priority because
the active config file does not store the secret. For local VS Code runs, create
`.env` in the repository root and launch Horizon from that same root directory.

Common API key variable names:

| Provider | `api_key_env` value |
| --- | --- |
| Anthropic | `ANTHROPIC_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| Azure OpenAI | `AZURE_OPENAI_API_KEY` |
| Gemini | `GOOGLE_API_KEY` |
| MiniMax | `MINIMAX_API_KEY` |
| Aliyun DashScope | `DASHSCOPE_API_KEY` |
| Doubao | `DOUBAO_API_KEY` |
| DeepSeek | `DEEPSEEK_API_KEY` |
| Atlas Cloud | `ATLASCLOUD_API_KEY` |

**Ordered model fallback**:

Use `ai.models` instead of top-level `provider`, `model`, `api_key_env` or
`provider_chain` to choose each model and endpoint explicitly. Existing
single-model and `provider_chain` configurations still work without changes.

```json
{
  "ai": {
    "models": [
      {
        "provider": "deepseek",
        "model": "deepseek-v4-flash",
        "api_key_env": "DEEPSEEK_API_KEY"
      },
      {
        "provider": "openai",
        "model": "gpt-5-mini",
        "api_key_env": "OPENAI_API_KEY"
      },
      {
        "provider": "openai",
        "model": "qwen3.5",
        "base_url": "https://example.com/v1",
        "api_key_env": "QWEN_API_KEY"
      }
    ],
    "temperature": 0.3,
    "languages": ["zh"]
  }
}
```

Replace the example URL with your own OpenAI-compatible endpoint. Each request
starts at the first entry. On an empty response, rate limit, billing error
(HTTP 402), server error (HTTP 5xx), connection failure or other supported
fallback error, Horizon sends the same prompts to the next entry. The first
nonblank response wins. Other errors stop the request.

The list must contain at least one entry. Providers may repeat. Set connection
options and `extra_body` on each entry; keep `temperature`, `max_tokens`,
`languages`, throttling and concurrency settings on `ai`.

**Anthropic Claude**:

```json
{
  "ai": {
    "provider": "anthropic",
    "model": "claude-sonnet-5-5",
    "api_key_env": "ANTHROPIC_API_KEY",
    "throttle_sec": 0
  }
}
```

For Anthropic, Azure OpenAI, and OpenAI-compatible APIs, Horizon retries without `temperature` when the
model explicitly rejects it, then omits it for the rest of that client's lifetime.
This also applies to internal `temperature=0` overrides and a `temperature` field
in `ai.extra_body`. Models that accept temperature keep the configured value.
OpenAI-compatible and Azure clients can adapt both the token-limit parameter and
temperature in the same call, with at most one retry per parameter.
Horizon checks the provider's error code and parameter name first. When these
are incomplete, the error message must explicitly reject the parameter sent.
Ambiguous messages and ordinary out-of-range values leave the request unchanged.
If a model explicitly allows only the default temperature, Horizon omits the
parameter. The client remembers an adjustment only after the retry succeeds.

**OpenAI**:

```json
{
  "ai": {
    "provider": "openai",
    "model": "gpt-5.6-sol",
    "api_key_env": "OPENAI_API_KEY",
    "throttle_sec": 0
  }
}
```

**Gemini**:

```json
{
  "ai": {
    "provider": "gemini",
    "model": "gemini-3.6-flash",
    "api_key_env": "GOOGLE_API_KEY",
    "throttle_sec": 0
  }
}
```

**Azure OpenAI**:

```json
{
  "ai": {
    "provider": "azure",
    "model": "gpt-4o-production",
    "api_key_env": "AZURE_OPENAI_API_KEY",
    "azure_endpoint_env": "AZURE_OPENAI_ENDPOINT",
    "api_version": "2024-10-21",
    "throttle_sec": 0
  }
}
```

Set `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_ENDPOINT` in your `.env`. The `model` field should be your Azure deployment name, not just the base model family name.

**MiniMax**:

The built-in provider defaults to `MiniMax-M3.1-Flash` and the global
OpenAI-compatible endpoint:

```json
{
  "ai": {
    "provider": "minimax",
    "model": "MiniMax-M3.1-Flash",
    "api_key_env": "MINIMAX_API_KEY",
    "base_url": "https://api.minimax.io/v1",
    "throttle_sec": 0
  }
}
```

Recommended models: `MiniMax-M3.1-Flash` (default), `MiniMax-M3`.
Existing configurations and explicitly entered model IDs are left unchanged,
including when MiniMax is the configured provider in a fallback chain. Model
availability still depends on the configured endpoint and account.
By default Horizon leaves thinking and reasoning effort unset, using the API
defaults; Flash uses adaptive thinking with maximum effort. The completion
interface is single-turn and does not expose tool conversations; to send
provider-specific fields such as effort settings, use
[`ai.extra_body`](#extra-request-fields).

Use the endpoint for your account region and preferred compatible API:

| Region | OpenAI-compatible base URL | Anthropic-compatible base URL |
| --- | --- | --- |
| Global | `https://api.minimax.io/v1` | `https://api.minimax.io/anthropic` |
| China | `https://api.minimax.cn/v1` | `https://api.minimax.cn/anthropic` |

These are the current [China SDK endpoints](https://platform.minimaxi.com/docs/api-reference/text-openai-api).
Existing custom base URLs, including previously configured regional URLs, are
passed through unchanged.

For the Anthropic-compatible API, keep `provider` set to `minimax` and pass
the base URL directly without adding `/v1`. Horizon selects its Anthropic
client for this endpoint, and the SDK appends `/v1/messages` when sending a
request:

```json
{
  "ai": {
    "provider": "minimax",
    "model": "MiniMax-M3.1-Flash",
    "api_key_env": "MINIMAX_API_KEY",
    "base_url": "https://api.minimax.io/anthropic",
    "throttle_sec": 0
  }
}
```

**Aliyun DashScope** (OpenAI-compatible):

```json
{
  "ai": {
    "provider": "ali",
    "model": "qwen-plus",
    "api_key_env": "DASHSCOPE_API_KEY",
    "throttle_sec": 0
  }
}
```

Use the [DashScope compatible-mode](https://help.aliyun.com/zh/dashscope/developer-reference/use-dashscope-by-calling-openai-api) endpoint. Set `DASHSCOPE_API_KEY` in your `.env`. Optional: set `base_url` to override the default `https://dashscope.aliyuncs.com/compatible-mode/v1`.

**Atlas Cloud** (OpenAI-compatible gateway):

```json
{
  "ai": {
    "provider": "atlascloud",
    "model": "deepseek-ai/deepseek-v4-flash",
    "api_key_env": "ATLASCLOUD_API_KEY",
    "throttle_sec": 0
  }
}
```

Create a key in the [Atlas Cloud console](https://console.atlascloud.ai/api-keys?utm_source=github&utm_medium=link&utm_campaign=Horizon) and set `ATLASCLOUD_API_KEY` in your `.env`. The default `base_url` is `https://api.atlascloud.ai/v1`. Model ids use the `vendor/model` form; list the current ones with `GET https://api.atlascloud.ai/v1/models`.

**Ollama**:

```json
{
  "ai": {
    "provider": "ollama",
    "model": "llama3.1",
    "api_key_env": "",
    "base_url": "http://192.168.1.10:11434",
    "throttle_sec": 0
  }
}
```

Omit `base_url` to use the default `http://localhost:11434/v1`.
For remote Ollama servers, set `ai.base_url` in the active config file or set
`HORIZON_OLLAMA_BASE_URL` in `.env`. `OLLAMA_BASE_URL` and `OLLAMA_HOST` are
also recognized. If the value omits `/v1`, Horizon appends it automatically
for Ollama's OpenAI-compatible endpoint.

### AI throttling

If your model has a strict per-minute request cap, you can slow the scorer down in the active config file:

```json
{
  "ai": {
    "throttle_sec": 4.5
  }
}
```

- `throttle_sec`: Pause between scored items in seconds. Default is `0`.
- `4.5` is a reasonable starting point for free-tier models capped around 15 requests per minute.
- Set it back to `0` if you have enough throughput headroom and want maximum speed.

### AI Concurrency

By default, AI scoring and enrichment run one item at a time. If your API endpoint supports concurrent requests, you can increase throughput:

```json
{
  "ai": {
    "analysis_concurrency": 4,
    "enrichment_concurrency": 2
  }
}
```

- `analysis_concurrency`: Number of items scored in parallel. Default is `1`.
- `enrichment_concurrency`: Number of high-scoring items enriched in parallel. Default is `1`.
- Both values are clamped to a minimum of `1`.
- Preserve the existing retry behavior per item.
- Result ordering is preserved regardless of concurrency.
- If you also use `throttle_sec`, each concurrent task sleeps independently after finishing an item.

### Extra request fields

Some servers accept request fields that Horizon does not set itself. Use
`ai.extra_body` to send them with every request. For example, to turn off the
thinking phase of Qwen3-style models served by llama.cpp or vLLM, which
otherwise return reasoning text instead of the requested JSON:

```json
{
  "ai": {
    "provider": "ollama",
    "model": "qwen3",
    "api_key_env": "",
    "base_url": "http://127.0.0.1:8080",
    "extra_body": {
      "chat_template_kwargs": {"enable_thinking": false}
    }
  }
}
```

- `extra_body`: Optional JSON object merged into the request body as is. Which
  fields work depends on the server; Horizon does not validate them.
- Supported for OpenAI-compatible, Azure OpenAI and Anthropic-compatible
  providers. The `gemini` and `openai-chatgpt` providers reject it.
- With `provider_chain`, it applies only to the configured `provider`, like
  `base_url`.

**Custom Base URL** (for proxies):

```json
{
  "ai": {
    "provider": "anthropic",
    "base_url": "https://your-proxy.com/v1",
    ...
  }
}
```

For `gemini`, leave out the API version: `/v1beta` is added to the URL automatically.

For OpenAI-compatible gateways, Horizon sends `temperature` by default. If a newer reasoning-style model rejects that parameter with an error such as `temperature is deprecated for this model`, Horizon retries once without it and remembers that capability for later requests.

## Information Sources

> **OSS Insight has shut down.** The [service closed on December 4, 2026](https://ossinsight.io/blog/ossinsight-is-shutting-down)
> and its API returns `410 Gone`. The setup wizard omits it from new configs.
> Remove `sources.ossinsight` from older configs; Horizon ignores it and warns
> if it is enabled. To follow trending repositories, add a `{"type": "trending"}`
> entry to [`sources.github`](#github). The charts and filters differ from OSS Insight.

All sources are configured under the top-level `sources` key in `config.json`.
Source entries also accept `profile`:

| Value | Behavior |
| --- | --- |
| `"tech-blog"` | Use that profile directly, without an AI matching call |
| `"auto"` or omitted | Let AI choose one of all loaded profiles |
| `["tech-news", "finance-news"]` | Let AI choose one profile from this candidate list |

An unknown profile ID is an error. For nested sources, set the field on the
item-producing entry, such as an RSS feed, Reddit subreddit or user, Zhihu
hot list or search, Telegram channel, Bluesky user or keyword query, Mastodon
account or hashtag, or OpenBB watchlist. See
[Source Routing](profiles.md#source-routing) for validation and fallback rules.

### GitHub

```json
{
  "sources": {
    "github": [
      {
        "type": "user_events",
        "username": "gvanrossum",
        "enabled": true,
        "category": "oss",
        "profile": "tech-news"
      },
      {
        "type": "repo_releases",
        "owner": "python",
        "repo": "cpython",
        "enabled": true,
        "category": "oss"
      },
      {
        "type": "trending",
        "since": "weekly",
        "language": "python",
        "spoken_language": "zh",
        "enabled": true,
        "category": "github-trending",
        "profile": "tech-news"
      }
    ]
  }
}
```

The `trending` type scrapes the [GitHub Trending](https://github.com/trending) page — GitHub has no public Trending API. All filter fields are optional:

- `since` — chart period: `"daily"` (default), `"weekly"`, or `"monthly"`. It selects which Trending chart is read and is independent of the digest time window.
- `language` — programming language filter (e.g. `"python"`), matching the language path on the Trending page.
- `spoken_language` — spoken language, mapped to GitHub's `spoken_language_code` query parameter (e.g. `"zh"`). Omitting both language filters keeps the all-language behavior.

Trending items are snapshots of the live chart: item ids are date-scoped (`github:trending:<YYYY-MM-DD>:<owner>/<repo>`), so a repository that trends on consecutive days re-enters the digest, and the same repository appearing on several configured charts is merged into a single item per digest.

### Hacker News

```json
{
  "sources": {
    "hackernews": {
      "enabled": true,
      "fetch_top_stories": 30,
      "min_score": 100,
      "category": "tech"
    }
  }
}
```

### RSS Feeds

```json
{
  "sources": {
    "rss": [
      {
        "name": "Blog Name",
        "url": "https://example.com/feed.xml",
        "enabled": true,
        "category": "ai-ml",
        "profile": "auto"
      }
    ]
  }
}
```

### Reddit

[Redlisten](https://redlisten.com/docs) is an optional third-party data service
for public Reddit posts and comments. No browser or personal Reddit login is
required. With a key, existing subscriptions use Redlisten first, without
changing the editorial scoring or profile rules.

1. Get a key at [app.redlisten.com](https://app.redlisten.com/).
2. Add `REDLISTEN_KEY=your_key` to `.env` (or the server environment). For the
   example GitHub Actions workflow, add a repository secret named `REDLISTEN_KEY`.
3. Configure `sources.reddit` in `data/config.json`. Each target can specify
   `enabled`, `category`, `profile` and `fetch_limit`. Use bare community and
   user names without `r/` or `u/`.

```json
{
  "sources": {
    "reddit": {
      "enabled": true,
      "provider": "auto",
      "fetch_comments": 3,
      "subreddits": [
        {
          "subreddit": "MachineLearning",
          "sort": "hot",
          "fetch_limit": 5,
          "min_score": 10,
          "category": "ai-ml"
        }
      ],
      "users": [
        {
          "username": "spez",
          "sort": "new",
          "fetch_limit": 5,
          "category": "social"
        }
      ],
      "keywords": [
        {"query": "AI Agent", "fetch_limit": 5, "min_score": 0, "profile": "tech-news"}
      ]
    }
  }
}
```

`provider` selects the transport:

- `auto` (default): prefer Redlisten. With no key, or after a transient network
  or server error persists through one retry, try anonymous access for that
  subreddit or user. Keyword searches require Redlisten and have no fallback.
- `redlisten`: never contact Reddit directly. Missing credentials are reported
  as a source failure.
- `anonymous`: ignore Redlisten credentials. Public HTML/JSON access is best
  effort; a login redirect or 403 is not evidence that the community is missing.

Empty listings and posts filtered by time or score do not trigger another
provider. Neither do credential errors, redirects, or exhausted rate limits.
For a 401, check `REDLISTEN_KEY`. An exported value takes precedence over `.env`.

`fetch_comments` keeps up to this many top-level comments per post (default
`5`, `0` disables). Budget one request per listing plus one per qualifying
post unless its comment count is zero. The example uses up to 18 requests per
run before retries, or 540 over 30 daily runs. The provider also meters posts
and comments returned, including those later filtered locally. Lower
`fetch_limit` or turn off comments to conserve quota. The scraper takes one
page per target; plan limits may shorten it.

### Zhihu

Create an Access Secret on the [Zhihu Open Platform](https://developer.zhihu.com/profile).
Set `ZHIHU_ACCESS_SECRET` in `.env` or the process environment. For the sample
GitHub Actions workflow, use a repository secret with the same name. No browser
or login cookies are required.

`sources.zhihu` is a list, empty by default. The example configuration disables
both entries. Enable the ones you need or add entries like these:

```json
{
  "sources": {
    "zhihu": [
      {"type": "hot_list", "fetch_limit": 10, "category": "trending"},
      {"type": "search", "query": "AI Agent", "fetch_limit": 10, "min_votes": 0, "fetch_comments": 3, "profile": "tech-news"}
    ]
  }
}
```

Each entry accepts `enabled` (default `true`), `category` and `profile`.

- `hot_list` takes 1–30 entries (default 10). The API supplies no publication
  dates. Horizon treats the chart as a snapshot, not as articles published
  within `--hours`. A topic can appear again the next UTC day.
- `search` requires a nonblank `query`. `fetch_limit` is 1–10 (default 10),
  **before** filtering by the collection window and `min_votes` (default 0).
  Results are relevance-ranked, so older results can leave an empty window.
  `fetch_comments` keeps up to 3 featured comments by default; `0` disables
  comments. These come with the search results, without extra requests.

Horizon checks the account's remaining allowances once per run and skips
requests without confirmed quota. The hot list and each distinct query use
one call each, even if repeated across profiles. Different queries consume
the search allowance in configuration order. Quota reporting can lag; avoid
overlapping runs with the same key and check your account's billing settings.

### Telegram

Telegram scraping uses the public web preview at `https://t.me/s/<channel>`, so no API key is required. Only public channels are supported.

Horizon links to each Telegram post and stores the first valid external link in `metadata.external_url` if present. Posts sharing a footer link stay separate. An RSS entry pointing to the same external article also remains separate during URL deduplication.

If Telegram returns a landing page, as it does for public groups, Horizon reports a fetch failure for that username. A channel preview with no recent posts still counts as a successful empty result.

```json
{
  "sources": {
    "telegram": {
      "enabled": true,
      "channels": [
        {
          "channel": "zaihuapd",
          "enabled": true,
          "fetch_limit": 20,
          "category": "ai-news"
        }
      ]
    }
  }
}
```

- `enabled` — enable or disable Telegram fetching globally
- `channels` — list of public Telegram channels to monitor
- `channel` — Telegram channel username only, without `@` or the full `https://t.me/` URL
- `fetch_limit` — maximum number of recent messages to inspect per channel per run (default: `20`). Telegram shows about 20 messages per page; Horizon requests older pages until it reaches this limit or the start of the collection window.
- `category` — optional tag for balanced digest grouping (e.g., `"ai-news"`, `"finance"`)

### Twitter

Both modes fetch user timelines. Only Apify supports keyword searches and fetching reply text.

- **Apify** (default): requires an [Apify](https://apify.com) account. Set `APIFY_TOKEN` in your `.env` file. Usage counts against your Apify credits.
- **Playwright** (`"mode": "playwright"`): requires a logged-in X account, but no Apify account or fees. See the [Twitter / X Cookie Guide](twitter-cookies.md). The defaults for `cookie_dir` and `cookie_file_pattern` are `data` and `x_cookies_*.json`, respectively.

Example for Apify:

```json
{
  "sources": {
    "twitter": {
      "enabled": true,
      "mode": "apify",
      "users": ["karpathy", "ylecun"],
      "keywords": ["LLM", "open source"],
      "fetch_limit": 10,
      "category": "social",
      "fetch_reply_text": false,
      "max_replies_per_tweet": 3,
      "max_tweets_to_expand": 10,
      "reply_min_likes": 5
    }
  }
}
```

- `users` — Twitter screen names to monitor, without the `@` prefix
- `keywords` — independent X search queries fetched via Apify scweet `source_mode: "search"`. These search beyond the configured `users`; they do not filter those users' timelines. Playwright mode logs a warning and skips keyword fetching.
- `fetch_limit` — in Apify mode, the requested tweet limit per actor run is `max(100, fetch_limit)`. All configured users share one profile run, and each non-empty keyword query starts a separate search run. This is not a total limit for the Twitter source.
- `category` — optional tag for balanced digest grouping (applies to all tweets from this source)
- `fetch_reply_text` — when `true`, fetch actual reply bodies for important tweets and add them to each tweet's `comments` as typed entries (author, text, likes as `score`, reply count as `replies`). AI prompts render them under `--- Top Comments ---` so the AI can factor in community discussion. Disabled by default.
- `max_replies_per_tweet` — maximum reply comments to store per tweet (default: 3)
- `max_tweets_to_expand` — cap on how many tweets get reply expansion per run, to control Apify credit usage (default: 10)
- `reply_min_likes` — only include replies with at least this many likes (default: 0)

You can configure users, keywords, or both. Results are filtered to the current time window and merged, with duplicate tweet IDs removed across timelines and searches.

For example, the configuration above starts three discovery runs: one for both users and one for each of the two keywords. Each run requests up to 100 tweets, for up to 300 before time filtering and deduplication. Adding keyword queries increases Apify usage; optional reply expansion starts additional runs.

The scraper uses the `altimis/scweet` actor by default. You can override it with `actor_id` if needed.

### Bluesky

Bluesky scraping uses the unauthenticated ATProto AppView HTTP API, so no app password or session is required. Author feeds are fetched from `https://public.api.bsky.app` by default. Keyword search uses `https://api.bsky.app` by default because `public.api.bsky.app` rejects unauthenticated `searchPosts` requests. A custom `api_base` is used for both author feeds and searches. Author feeds and keyword searches are independent targets; duplicate posts are merged by AT URI within each profile route.

```json
{
  "sources": {
    "bluesky": {
      "enabled": true,
      "api_base": "https://public.api.bsky.app",
      "users": [
        {
          "handle": "bsky.app",
          "enabled": true,
          "fetch_limit": 30,
          "min_likes": 0,
          "exclude_replies": true,
          "exclude_reposts": true,
          "profile": "tech-news"
        }
      ],
      "keywords": [
        {
          "query": "open source LLM",
          "enabled": true,
          "fetch_limit": 30,
          "min_likes": 0,
          "lang": "en",
          "sort": "latest",
          "profile": "tech-news"
        }
      ]
    }
  }
}
```

- `enabled` — enable or disable Bluesky fetching globally (default: `false`)
- `api_base` — AppView origin for author feeds (default: `https://public.api.bsky.app`). Keyword search uses `https://api.bsky.app` when this is left at the default, because `public.api.bsky.app` rejects unauthenticated `searchPosts`. Any other value is used for both author feeds and searches.
- `users` — public accounts to monitor
- `handle` — Bluesky handle, with or without a leading `@`
- `keywords` — public post search queries
- `query` — search text passed to `app.bsky.feed.searchPosts`
- `fetch_limit` — maximum posts to inspect per user or query per run (default: `30`). Above 100, Horizon reads further pages. For author feeds it stops at the start of the collection window.
- `min_likes` — skip posts with fewer likes than this threshold (default: `0`)
- `exclude_replies` / `exclude_reposts` — user-feed filters (defaults: `true`)
- `lang` — optional language filter for keyword search
- `sort` — keyword search order: `"latest"` (default) or `"top"`
- `category` — optional tag for balanced digest grouping; set per user or query
- `profile` — optional processing profile on the source, a user, or a query

Results are limited to the current collection window. HTTP 429 responses wait for `Retry-After` (delta-seconds or HTTP-date) up to 60 seconds and retry once. If the server asks for a longer delay, Horizon skips that retry rather than sending it early. A failing handle or query is reported without aborting the rest of the Bluesky fetch.

### Mastodon

Horizon uses the public Mastodon REST API without a login or app token. Some instances restrict anonymous access, especially to hashtag timelines. Account feeds use `GET /api/v1/accounts/lookup` then `GET /api/v1/accounts/{id}/statuses`. Hashtag timelines use `GET /api/v1/timelines/tag/{tag}`.

`acct` accepts `@user@instance.tld`, `user@instance.tld`, or a local username with `instance` / `default_instance`. Instance values may include a scheme and trailing slashes (`https://mastodon.social/`) and are stored as hostnames. Within each profile route, the scraper keeps the first match for each instance and status ID. Cross-source URL deduplication runs separately.

```json
{
  "sources": {
    "mastodon": {
      "enabled": true,
      "default_instance": "mastodon.social",
      "accounts": [
        {
          "acct": "@Gargron@mastodon.social",
          "enabled": true,
          "fetch_limit": 40,
          "min_favourites": 0,
          "exclude_replies": true,
          "exclude_reblogs": true,
          "profile": "tech-news"
        }
      ],
      "hashtags": [
        {
          "tag": "opensource",
          "local": false,
          "fetch_limit": 40,
          "min_favourites": 0,
          "exclude_replies": true,
          "language": "en",
          "profile": "tech-news"
        }
      ]
    }
  }
}
```

- `enabled` — enable or disable Mastodon fetching globally (default: `false`)
- `default_instance` — hostname used when an account or hashtag omits `instance` (default: `mastodon.social`)
- `accounts` — public accounts to monitor
- `acct` — Mastodon address; a leading `@` is stripped. `user@instance` selects that instance. If `instance` names another server, the account is read through that server
- `hashtags` — public hashtag timelines
- `tag` — hashtag name; a leading `#` is stripped
- `instance` — optional hostname for that account or hashtag (scheme and trailing slashes are stripped)
- `local` — when `true`, hashtag results are limited to the selected instance
- `fetch_limit` — statuses requested per account or hashtag (default: `40`, API cap `40`)
- `min_favourites` — skip statuses with fewer favourites than this threshold (default: `0`)
- `exclude_replies` — skip replies, including boosted replies (defaults: `true`; also sent to the account statuses API)
- `exclude_reblogs` — skip boosts on account feeds (default: `true`; also sent to the account statuses API)
- `language` — optional case-insensitive match against `status.language`
- `category` — optional tag for balanced digest grouping; set per account or hashtag
- `profile` — optional processing profile on an account or hashtag

Results are limited to the current collection window. HTTP 429 responses wait for `Retry-After` (delta-seconds or HTTP-date) up to 60 seconds and retry once. If the server asks for a longer delay, Horizon skips that retry rather than sending it early. A failing account or hashtag is reported without aborting the rest of the Mastodon fetch.

### OpenBB Financial News

OpenBB is useful when you want equity or macro news from providers such as yfinance, Benzinga, FMP, Intrinio, Tiingo, SEC, or Federal Reserve through one SDK.

Install the optional dependency before enabling the source:

```bash
uv sync --extra openbb
```

If your platform struggles to build transitive dependencies, prefer:

```bash
uv pip install --only-binary=:all: openbb openbb-benzinga
```

```json
{
  "sources": {
    "openbb": {
      "enabled": true,
      "watchlists": [
        {
          "name": "megacaps",
          "enabled": true,
          "provider": "yfinance",
          "fetch_limit": 20,
          "category": "equities",
          "symbols": ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA"]
        }
      ]
    }
  }
}
```

- `enabled` — enable or disable the OpenBB source globally
- `watchlists` — list of named ticker groups; each watchlist becomes one `news.company()` call per run
- `name` — label shown in Horizon metadata and selection breakdowns
- `provider` — OpenBB provider name such as `yfinance` or `benzinga`
- `fetch_limit` — maximum news rows requested for that watchlist
- `category` — optional tag stored on fetched items
- `symbols` — ticker symbols to fetch together; group symbols by provider to keep requests efficient

OpenBB provider credentials are handled by the OpenBB SDK itself, using its own environment variables or user settings. Horizon does not pass those secrets through the active config file.

## Filtering

Score filtering is configured under `processing.profile_settings` in the runtime
configuration. Each profile can use a different `threshold`; set it to `null` or
omit that profile's settings to disable score filtering. See [Processing
Profiles](profiles.md#filtering) and [Scoring](scoring.md).

The runtime `collection` section controls the fetch window and optional
pre-scoring exclusions. Put rules for every profile in `collection.filters`
and additional rules for one profile in `processing.profile_settings.<id>.filters`.
Omitted or empty filters leave existing behavior unchanged.

```json
{
  "collection": {
    "time_window_hours": 24,
    "filters": {
      "exclude_keywords": ["giveaway", "抽奖"],
      "exclude_domains": ["spam.example"],
      "exclude_authors": ["@promo"]
    }
  },
  "processing": {
    "profile_settings": {
      "tech-news": {
        "threshold": 7,
        "filters": {"exclude_keywords": ["Bitcoin", "NFT"]}
      }
    }
  }
}
```

- `time_window_hours`: Fetch content from last N hours
- `filters.exclude_keywords`: Drop items whose title or body contains any of
  these keywords
- `filters.exclude_domains`: Drop items whose URL host — or a string
  `metadata.external_url` / `metadata.card_url` — is this domain or a subdomain.
  Configured values are normalized (scheme, path, port, leading `www.` / `.`,
  lowercase). `spam.com` matches `sub.spam.com` but not `notspam.com`.
  Internationalized domains match in either Unicode or Punycode form, such as
  `bücher.example` and `xn--bcher-kva.example`.
- `filters.exclude_authors`: Drop items whose author matches exactly after
  case-folding and stripping a leading `@`. For Bluesky, Mastodon, and Twitter,
  use the display name or the handle, such as `@alice.example.com`,
  `@alice@mastodon.social`, or `@alice`

Any matching rule excludes the item. A profile cannot override a global exclusion.
In this example, a Bitcoin story can still appear in `finance-news`.

- Global rules run on each fetched item **before** cross-source deduplication.
  The same applies to profile rules when a source is pinned to one profile.
  Muting one author leaves other authors' coverage of a shared link intact.
- For `auto`, omitted routes and candidate lists, the profile is known only
  **after** classification. Its rules check the merged title, content, primary
  author and links. A match drops the whole story before scoring. Classification
  can still cost tokens. Use global rules to remove a contributor before merging.

Keywords ignore case. An ASCII keyword or phrase matches literally
when neither adjacent character is an ASCII letter, digit, or underscore.
For example, `ai` matches `AI-powered` and `新AI技術` but skips `said` and
`email`. The same rule covers punctuation in keywords such as `c++` and
`.net`. Keywords containing any non-ASCII character match as substrings.
Unlike setup suggestions, excluding `GPT` does not exclude `GPT4`, and
excluding `API` does not exclude `APIs`. List each variant you want to mute.

The CLI dates each digest by the UTC day when collection starts, even if
processing finishes after midnight. Runs that start on the same UTC day
write to the same archive and GitHub Pages files for each language.

The runtime `digest` section controls final section order and optional balanced
digest limits:

```json
{
  "digest": {
    "max_items": 20,
    "profile_order": ["tech-news", "tech-blog", "finance-news"],
    "category_groups": {
      "ai": {
        "name": "AI / Machine Learning",
        "limit": 5,
        "categories": ["ai-news", "ai-tools", "machine-learning", "llm"]
      },
      "finance": {
        "name": "Finance",
        "limit": 5,
        "categories": ["finance", "equities", "crypto"]
      }
    },
    "default_group": "other",
    "default_group_limit": 3
  }
}
```

- `max_items`: Optional final cap after all group limits are applied
- `profile_order`: Optional final-summary section priority. When non-empty,
  loaded profiles not listed here are appended in profile discovery order.
  When empty or omitted, sections follow their first appearance in the selected
  items. Unknown or duplicate IDs are rejected. The example prioritizes the
  three listed profiles in that order.
- `category_groups`: Optional map of quota groups. Each group requires a positive
  `limit` and a non-empty `categories` list. Items within each group are kept by
  analysis score, highest first.
- `category_groups.*.name`: Optional display name used in run logs
- `group_by`: What `category_groups` match. `"category"` (default) uses the
  source category; `"profile"` uses the resolved processing profile, and the
  `categories` lists then contain profile IDs.
- `default_group`: Group key for items whose category (or profile, with
  `group_by: "profile"`) does not match any configured group. Default is
  `other`. Use a different key, such as `uncategorized`, if `category_groups`
  already defines an `other` quota and you want unmatched items counted
  separately. Reusing a key makes matched and unmatched items share that
  configured group's limit.
- `default_group_limit`: Optional positive limit for unmatched items. It applies
  only when `default_group` is not a key in `category_groups`. In that case, if
  this limit is omitted, unmatched items are unlimited except for `max_items`.

Balanced digest filtering runs after configured profile filtering and topic
deduplication, but before enrichment. This reduces enrichment calls to only the
items that can appear in the final digest.

Group matching uses the source category stored in `ContentItem.metadata.category`.
All source types support a `category` field: `sources.rss[].category`,
`sources.github[].category`, `sources.hackernews.category`,
`sources.reddit.subreddits[].category`, `sources.reddit.users[].category`, `sources.zhihu[].category`,
`sources.telegram.channels[].category`, `sources.twitter.category`,
`sources.bluesky.users[].category`, `sources.bluesky.keywords[].category`,
`sources.mastodon.accounts[].category`, `sources.mastodon.hashtags[].category`,
`sources.openbb.watchlists[].category`,
`sources.gdelt.category`, and `sources.google_news.category`.
Sources without a category set enter the default group.

With `"group_by": "profile"`, group matching uses the final resolved profile in
`item.processing.classification.profile` instead, and each `categories` list
contains profile IDs. This lets quotas follow the content domain rather than the
source, for example with mixed feeds that use automatic or candidate-profile
routing:

```json
{
  "digest": {
    "max_items": 18,
    "group_by": "profile",
    "category_groups": {
      "tech": {
        "name": "Technology",
        "limit": 12,
        "categories": ["tech-news", "tech-blog"]
      },
      "finance": {
        "name": "Finance",
        "limit": 5,
        "categories": ["finance-news"]
      }
    },
    "default_group_limit": 3
  }
}
```

Profiles in the same group share its limit: `tech-news` and `tech-blog` items
together contribute at most 12 items. Profiles not listed in any group, such as
`ai-creator`, enter the default group and its `default_group_limit`. Unknown
profile IDs are rejected at startup and by MCP config validation.

If the same category appears in multiple groups, Horizon logs a warning and uses
the first group in configuration order. Omitting `category_groups`,
`max_items`, and `default_group_limit` disables balanced digest limits;
configured profile thresholds still apply.

## Environment Variable Substitution

Any string value in the active config file supports `${VAR_NAME}` syntax. Variables are expanded at runtime from the environment (including values loaded from `.env`). This lets you keep secrets, tenant-specific endpoints, and private URLs out of the checked-in JSON file.

Example:

```json
{
  "ai": {
    "base_url": "${HORIZON_AI_BASE_URL}"
  },
  "sources": {
    "rss": [
      {
        "name": "LWN.net",
        "url": "https://lwn.net/headlines/full_text?key=${LWN_KEY}",
        "enabled": true
      }
    ]
  },
  "webhook": {
    "url_env": "HORIZON_WEBHOOK_URL",
    "headers": "Authorization: Bearer ${HORIZON_WEBHOOK_TOKEN}"
  }
}
```

- `${NAME}` is replaced only when `NAME` is a valid identifier like `LWN_KEY` or `HORIZON_AI_BASE_URL`.
- Unset variables are left as `${NAME}` instead of becoming an empty string, so configuration mistakes fail loudly downstream.
- Expansion is recursive through dicts, lists, and tuples; non-string values are left unchanged.

## Email Subscription

Email delivery is optional and disabled unless `email.enabled` is `true`. Horizon uses SMTP to send daily summaries and IMAP to check subscribe/unsubscribe requests.

```json
{
  "email": {
    "enabled": true,
    "smtp_server": "smtp.qq.com",
    "smtp_port": 465,
    "smtp_username": null,
    "imap_enabled": true,
    "imap_server": "imap.qq.com",
    "imap_port": 993,
    "email_address": "xxx@qq.com",
    "password_env": "EMAIL_PASSWORD",
    "sender_name": "Horizon Daily",
    "subscribe_keyword": "SUBSCRIBE",
    "unsubscribe_keyword": "UNSUBSCRIBE"
  }
}
```

- `enabled`: Set `"email": {"enabled": false}` to disable email without configuring servers.
- `smtp_server` / `smtp_port`: SMTP server used to send emails.
- `smtp_username`: Optional SMTP login username. If omitted, Horizon uses `email_address`.
- `imap_enabled`: Turns IMAP subscribe/unsubscribe checks on or off. Set it to `false` for send-only SMTP providers.
- `imap_server` / `imap_port`: IMAP server used to scan incoming subscription requests when `imap_enabled` is `true`.
- `email_address`: Sender account and mailbox checked for subscription requests.
- `password_env`: Environment variable containing the email password or app password. Defaults to `EMAIL_PASSWORD`.
- `sender_name`: Display name shown in sent emails.
- `subscribe_keyword` / `unsubscribe_keyword`: Keywords Horizon looks for in incoming email subjects.

If a mail server stops responding for 60 seconds, Horizon logs the error and continues the run without it.

Resend SMTP example:

```json
{
  "email": {
    "enabled": true,
    "smtp_server": "smtp.resend.com",
    "smtp_port": 465,
    "smtp_username": "resend",
    "password_env": "RESEND_API_KEY",
    "imap_enabled": false,
    "email_address": "noreply@example.com",
    "sender_name": "Horizon Daily"
  }
}
```

Set `RESEND_API_KEY` in `.env`. Recipients are loaded from `<data-dir>/subscribers.json` (`data/subscribers.json` by default).

## Webhook Notification

Webhook notification is optional and disabled unless `webhook.enabled` is `true`. Horizon can call Feishu/Lark, DingTalk, Slack, Discord, or any custom webhook endpoint when the pipeline succeeds or fails.

```json
{
  "webhook": {
    "enabled": true,
    "url_env": "HORIZON_WEBHOOK_URL",
    "delivery": "summary",
    "overview_position": "first",
    "platform": "generic",
    "layout": "markdown",
    "fallback_layout": "markdown",
    "languages": null,
    "request_body": {
      "text": "#{message_title}\n#{summary}"
    },
    "headers": ""
  }
}
```

- `enabled`: Turns webhook delivery on or off. The default is `false`.
- `url_env`: Environment variable that contains the webhook URL. For example, set `HORIZON_WEBHOOK_URL=https://...` in `.env`. If it is missing or empty, Horizon prints a warning and skips the webhook.
- `delivery`: Controls how messages are sent. Use `summary` for one full message, or `summary_and_items` for one overview message followed by one message per selected item.
  On HTTP 429, Horizon retries a message up to three times, following `Retry-After` (default: 5 seconds). Each language’s batch has a total wait budget of 60 seconds. If the requested delay exceeds the remaining budget or retries run out, Horizon reports the current message as failed and counts unsent messages toward the delivery total. It does not retry network errors or errors in HTTP 200 response bodies.
- `overview_position`: Controls where the overview is sent in `summary_and_items` mode. Use `first` for the traditional order, or `last` to send item details in reverse and keep the overview as the newest chat message.
- `platform`: Optional webhook platform hint. Use `generic` by default, or `feishu` / `lark` to enable platform-specific card rendering, or `wecom` for WeCom (企业微信) group robot webhooks. With `generic`, a JSON response with a `code` other than `0` or `200`, a non-zero `errcode`, or `"ok": false` counts as a failed delivery, even when the HTTP status is 200.
- `layout`: Controls the message layout. Use `markdown` for templated Markdown delivery, or `collapsible` with `platform: "feishu"` / `"lark"` for a single Feishu Card JSON 2.0 message with each item in a collapsed panel.
- `fallback_layout`: Reserved fallback layout for unsupported platform/layout combinations. The current safe fallback is `markdown`.
- `languages`: Optional webhook-only language filter. Omit it or use `null` or `[]` to send all configured `ai.languages`. Matching ignores case and treats `_` and `-` alike, so `zh_CN` matches `zh-CN` but neither `zh` nor `zh-TW`.
- `published_url`: Optional template for the published digest URL, for platforms that can link to a hosted digest (WeCom). Supports `#{date}`, `#{language}` and the date parts `#{year}`, `#{month}`, `#{day}`, e.g. `https://example.github.io/Horizon/#{year}/#{month}/#{day}/summary-#{language}.html`. Omit it when the digest is not hosted; WeCom then attaches the uploaded Markdown file to its card instead.
- `request_body`: Optional request body. If empty, Horizon sends a `GET` request. If provided, Horizon sends a `POST` request.
- `headers`: Optional custom headers, one `Key: Value` pair per line.

When `request_body` is a JSON object or array, Horizon renders placeholders and serializes it as JSON. For form templates starting with a field name and `=`, such as `title=#{message_title}&message=#{summary}`, Horizon URL-encodes each substituted value so that `&` and `+` in a headline survive form decoding. Write literal form fields and separators as usual. For JSON written as a string, such as `"{\"text\": \"#{summary}\"}"`, Horizon escapes quotes, backslashes and line breaks in the substituted values. For other strings, Horizon renders the template directly and detects JSON if the rendered string is valid JSON.

### Delivery Modes And Layouts

`delivery` controls how many webhook messages Horizon sends:

- `summary`: Sends one message containing the full daily summary. This is simple, but some chat platforms may reject long messages.
- `summary_and_items`: Sends one overview message plus one message per selected item. In each item message, `#{summary}` contains only that item's Markdown body. This is useful for platforms that reject or truncate long messages.

`layout` controls how each message is rendered:

- `markdown`: Uses your `request_body` template for each message. This is the default and works with generic webhooks, DingTalk, Slack, Discord, Feishu, and Lark.
- `collapsible`: Currently supported for `platform: "feishu"` or `"lark"`. Horizon ignores `request_body` and builds one Feishu/Lark Card JSON 2.0 message with each item in a collapsed panel.

For platforms without a platform-specific layout, keep `layout: "markdown"` and choose the message count with `delivery`.

### WeCom Group Robot

Set `platform: "wecom"` for a WeCom (企业微信) group robot webhook. With the default `delivery: "summary"`, Horizon checks the rendered Markdown `content` (including the title) against WeCom's 4096-byte UTF-8 limit:

- A digest that fits within 4096 bytes is sent as one Markdown message.
- A longer digest is sent as **one `template_card`** (`text_notice`) instead of a second message. The card shows the top headlines and a row that opens the full digest:
  - With `published_url`, that row and the whole-card tap open the hosted digest (e.g. GitHub Pages); no attachment is uploaded.
  - Without `published_url`, Horizon uploads the Markdown file (`Horizon-<date>-<lang>.md`) to the robot's `upload_media` endpoint (derived from the webhook URL, `type=file`) and lists it in the card as a `type: 2` attachment before sending the card.
  - WeCom requires `card_action` on every `text_notice` card and rejects an empty URL. Without a hosted digest the card action points at the top headline's URL so the card stays tappable.
- When `request_body` is omitted, Horizon uses its default WeCom markdown body (`{"msgtype": "markdown", "markdown": {"content": "#{message_title}\n\n#{summary}"}}`).
- WeCom responses carry `errcode`/`errmsg`; a non-zero `errcode` is reported as a platform failure.

With `delivery: "summary_and_items"`, Horizon sends the overview and individual items in the configured `overview_position` order instead. Each Markdown message must fit the limit on its own; this mode does not switch to a card.

Custom `headers` apply to both the card and the attachment upload. Horizon sets the appropriate `Content-Type` for each request. Dry runs preview the card and planned attachment without uploading anything.

Example (hosted digest, so the card links out):

```json
{
  "webhook": {
    "enabled": true,
    "url_env": "HORIZON_WEBHOOK_URL",
    "platform": "wecom",
    "delivery": "summary",
    "languages": ["zh"],
    "published_url": "https://example.github.io/Horizon/#{year}/#{month}/#{day}/summary-#{language}.html",
    "request_body": {
      "msgtype": "markdown",
      "markdown": {"content": "#{message_title}\n\n#{summary}"}
    }
  }
}
```

Omit `published_url` when the digest is not hosted; the long-digest card then carries the uploaded Markdown attachment instead.

Example `summary_and_items` Markdown delivery config:

```json
{
  "webhook": {
    "enabled": true,
    "url_env": "HORIZON_WEBHOOK_URL",
    "delivery": "summary_and_items",
    "overview_position": "last",
    "platform": "generic",
    "layout": "markdown",
    "request_body": {
      "text": "#{message_title}\n\n#{summary?limit=3000&split=---}"
    }
  }
}
```

With `summary_and_items`, Horizon sends one overview plus one message per selected item. `overview_position: "last"` sends item messages first and keeps the overview as the newest chat message; omit it or set `"first"` to send the overview first.

### Webhook Templates

Available variables:

| Variable | Description |
|----------|-------------|
| `#{date}` | Report date, for example `2026-04-24` |
| `#{language}` | Language code, such as `en` or `zh` |
| `#{important_items}` | Number of items selected by profile filtering |
| `#{all_items}` | Total number of fetched items |
| `#{result}` | `success` or `failed` |
| `#{timestamp}` | Unix timestamp |
| `#{message_title}` | Message title, such as the daily title, overview title, or item title |
| `#{message_kind}` | Message kind: `summary`, `overview`, `item`, `failure`, or `manual` |
| `#{summary}` | Message Markdown. In `summary_and_items` mode this is the overview or one item body, depending on the message |

When `delivery` is `summary_and_items`, item messages also include:

| Variable | Description |
|----------|-------------|
| `#{item_index}` | 1-based item number |
| `#{item_count}` | Total number of item messages |
| `#{profile_item_index}` | 1-based item number within the current Profile |
| `#{profile_item_count}` | Number of item messages in the current Profile |
| `#{item_profile}` | Current Profile ID |
| `#{item_profile_name}` | Localized current Profile name |
| `#{item_title}` | Current item title |
| `#{item_url}` | Current item URL |
| `#{item_score}` | Current item analysis score |

For webhook delivery, Horizon flattens HTML disclosure blocks such as `<details><summary>...</summary>` in `#{summary}` into plain Markdown link lists. This makes the generated summary easier to render in chat products. Saved Markdown files, GitHub Pages, and email content are unchanged.

Use `#{key?limit=N&split=DELIM}` to truncate long values by splitting on `DELIM` and keeping segments until the total character count reaches `N`.

```text
#{summary?limit=3000&split=---}
```

### DingTalk

In DingTalk, create a custom group robot and use a custom keyword such as `Horizon`. The keyword must appear in the body content.

```json
{
  "msgtype": "markdown",
  "markdown": {
    "title": "Horizon #{date} Daily",
    "text": "Horizon result: #{result}\n\nHorizon important items: #{important_items}/#{all_items}\n\n#{summary}"
  }
}
```

### Feishu / Lark

In Feishu or Lark, create a custom group robot and use a custom keyword such as `Horizon`. The keyword must appear in the body content.

Use Card JSON 2.0 for Markdown rendering. The card must include `"schema": "2.0"` and put rich-text Markdown components under `card.body.elements`.

To keep the group chat compact while still allowing readers to browse the full briefing inside Feishu, use the collapsible layout:

```json
{
  "webhook": {
    "enabled": true,
    "url_env": "HORIZON_WEBHOOK_URL",
    "platform": "feishu",
    "layout": "collapsible",
    "fallback_layout": "markdown",
    "languages": ["zh"]
  }
}
```

With this layout, Horizon sends one interactive card containing the overview and one collapsed panel per selected item. Each panel can be expanded in Feishu to read the full item detail. The regular `request_body` template is ignored for this rendered card. Failure and manual notifications are sent as a plain card with the message title and text, unless you set `request_body`, which is then used for them.

```json
{
  "msg_type": "interactive",
  "card": {
    "schema": "2.0",
    "config": {
      "wide_screen_mode": true
    },
    "header": {
      "title": {
        "tag": "plain_text",
        "content": "#{message_title}"
      },
      "template": "blue"
    },
    "body": {
      "elements": [
        {
          "tag": "markdown",
          "content": "Horizon result: #{result}\nHorizon important items: #{important_items}/#{all_items}"
        },
        {
          "tag": "hr"
        },
        {
          "tag": "markdown",
          "content": "#{summary}"
        }
      ]
    }
  }
}
```

### Testing

Use `horizon-webhook` to preview or send a test notification without running the full pipeline:

Dry-run previews remove URL query strings and redact token-bearing Discord, Slack, and Feishu/Lark webhook paths.

```bash
uv run horizon-webhook --dry-run
```

| Option | Default | Description |
|--------|---------|-------------|
| `--lang LANG` | first configured language | Language to test |
| `--dry-run` | off | Preview rendered content without sending |
| `--delivery {summary,summary_and_items}` | value from config | Override delivery mode for this test |
| `-d`, `--data-dir PATH` | `data` | Path to the data directory |
| `-c`, `--config PATH` | `<data-dir>/config.json` | Path to config file |
| `-l`, `--log-level LEVEL` | `WARNING` | Logging level (DEBUG/INFO/WARNING/ERROR/CRITICAL) |


## WeChat Notification

Horizon sends briefings to your WeChat through the iLink Bot API, following
Tencent's `openclaw-weixin` client protocol. Enable it in your configuration:

```json
{
  "wechat": {
    "enabled": true,
    "languages": ["zh"],
    "chunk_size": 4000
  }
}
```

- `enabled`: Defaults to `false`.
- `languages`: Optional filter. Omit it or use `null` or `[]` to send all `ai.languages`. Matching ignores case and treats `_` and `-` alike, so `zh_CN` matches `zh-CN` but neither `zh` nor `zh-TW`.
- `chunk_size`: Maximum characters per message, from 1 to 4000 (default: 4000).
  Long briefings are split at paragraph or line boundaries where possible.

```bash
uv run horizon-wechat login                     # scan with WeChat, then message the bot
uv run horizon-wechat status                    # connection and estimated replies left
uv run horizon-wechat test --lang zh --dry-run  # preview without connecting or sending
uv run horizon-wechat test --lang zh             # send a test message
```

The normal `horizon` run then delivers its generated briefings and failure
notifications. Login credentials and the
latest conversation context are saved in `<data-dir>/wechat_session.json`.
Keep this file between scheduled runs; on POSIX it is written with mode `0600`.

**WeChat limits:** a user message provides the context required for replies.
Live testing of this integration observed a limit of 10 replies per context;
Horizon tracks an estimate, reminds you when it runs low, and stops on a server
rejection. Send the bot another message to refresh the context. Long or
multilingual briefings may exhaust the budget partway through. A daily budget
reset has not been confirmed; the API response remains authoritative.

If setup timed out waiting for your first message, send one and run
`uv run horizon-wechat status --refresh`. A receive-session timeout (`-14`) does
not necessarily prevent delivery; if it persists, use `login --force`.
Markdown is adapted for WeChat by flattening HTML and removing images and
in-page links.

For custom paths, put `-d` / `-c` before the subcommand, for example
`uv run horizon-wechat -d ./my-data login`. With Docker, reuse the existing data
mount and override the entrypoint:

```bash
docker compose run --rm --entrypoint uv horizon run horizon-wechat login
docker compose run --rm --entrypoint uv horizon run horizon-wechat test --lang zh
```

## Static Site

Horizon writes generated summaries to `data/summaries/` (or `<data-dir>/summaries/` when `--data-dir` is set) and copies publishable Markdown into `docs/` for the GitHub Pages site. The repository includes a disabled daily workflow template at [`.github/workflows/daily-summary.yml.disabled`](../.github/workflows/daily-summary.yml.disabled). Configure it for your deployment and rename it to `daily-summary.yml` to enable scheduled generation.

To use GitHub Pages, enable Pages for the repository and run the scheduled workflow or trigger it manually. The generated site is built from the `docs/` directory.

## MCP Server

Horizon includes an MCP server for AI assistants and MCP-compatible clients.

```bash
uv run horizon-mcp
```

Available tools include `hz_validate_config`, `hz_fetch_items`, `hz_score_items`, `hz_filter_items`, `hz_enrich_items`, `hz_generate_summary`, and `hz_run_pipeline`.

See [`src/mcp/README.md`](../src/mcp/README.md) for the full tool reference and [`src/mcp/integration.md`](../src/mcp/integration.md) for client setup.
