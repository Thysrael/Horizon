---
layout: default
title: Source Scrapers
---

# Source Scrapers

Horizon fetches content from multiple source types. Scrapers inherit from `BaseScraper` and implement `fetch(since) -> FetchResult`. HTTP scrapers share an async client; sources are fetched concurrently via `asyncio.gather`.

`FetchResult` contains `items`, named `failures`, and a `successful` request count.
Its status distinguishes `success`, `empty`, `partial_failure`, and `failure`.
A successful request with no new items still counts as successful. Missing
credentials/dependencies and exhausted request failures must be reported rather
than returned as an empty success.

Both the CLI and MCP call `SourceCollector.fetch(since)` in `src/scrapers/collector.py`.
It returns a `FetchReport` with per-source `outcomes` and the combined `items`
in `SOURCE_REGISTRY` order. If a source fails, the report keeps items from
the other sources. `HorizonOrchestrator.fetch_all_sources(since)` still returns
just the list of items.

For independent feeds, users, or queries, use
`await result.collect(label, fetch_items())`; the inner coroutine returns a list
of `ContentItem` objects and raises on failure. Keep retries and alternate
endpoints inside that coroutine, so a recovered request counts as successful.
Consumers that previously used the scraper's return value as a list should now
read `result.items` and inspect `result.status` / `result.failures`.

Each scraper returns `ContentItem` objects. `content` holds only the item's own
source text (or `None` when there is none); community comments are stored
separately in `comments` as `Comment` objects with `text`, optional `author`,
`score`, `replies`, and `source_type`. Comments are rendered into text only
when an AI stage builds its prompt. `--- Top Comments ---` and
`--- From <source> ---` are display headings in rendered prompt text, not part
of the stored fields.

## Hacker News

**File**: `src/scrapers/hackernews.py`

Uses the [Firebase HN API](https://hacker-news.firebaseio.com/v0):

- `GET /topstories.json` — fetches top story IDs
- `GET /item/{id}.json` — fetches story/comment details

Stories and their comments are fetched concurrently. Story text is stored in
`content`. For each story, the top 5 comments are stored as `Comment` entries
in `comments` (deleted/dead comments excluded, HTML stripped, truncated at
500 chars, `source_type` set to `hackernews`).

**Config** (`sources.hackernews`):

```json
{
  "enabled": true,
  "fetch_top_stories": 30,
  "min_score": 100,
  "category": "tech"
}
```

- `fetch_top_stories` — number of top story IDs to fetch
- `min_score` — minimum HN points to include a story
- `category` — optional tag for balanced digest grouping

**Extracted data**: title, URL (falls back to HN discussion URL), author, score, comment count, top comment text, and category.

## GitHub

**File**: `src/scrapers/github.py`

Uses the [GitHub REST API](https://api.github.com):

- `GET /users/{username}/events/public` — user activity events
- `GET /repos/{owner}/{repo}/releases` — repository releases

Two source types are supported:

- **`user_events`** — tracks push, create, release, public, and watch events for a user within the configured collection window (up to the 300 recent events available from GitHub's Events API)
- **`repo_releases`** — tracks new releases for a specific repository

**Config** (`sources.github`, list of entries):

```json
{
  "type": "user_events",
  "username": "torvalds",
  "enabled": true,
  "category": "oss"
}
```

```json
{
  "type": "repo_releases",
  "owner": "golang",
  "repo": "go",
  "enabled": true,
  "category": "oss"
}
```

- `category` — optional tag for balanced digest grouping; set per source entry

**Authentication**: Set `GITHUB_TOKEN` in your environment for higher rate limits (5000 req/hr vs 60 without).

## RSS

**File**: `src/scrapers/rss.py`

Fetches any Atom/RSS feed using the `feedparser` library. Tries multiple date fields (`published`, `updated`, `created`) with fallback parsing.

Up to three feeds are processed concurrently. Feeds with the same configured hostname are processed serially, including rate-limit waits, so queued feeds from one host do not occupy the other concurrency slots. A feed waiting to retry keeps its slot while other active feeds continue; if all three are waiting, queued feeds wait too. Results retain configuration order, and a failed feed does not discard successful feeds.

Feed requests identify Horizon through a `User-Agent` header because some publishers
reject the HTTP client default. This header is scoped to feed requests and does
not change the shared client or full-article extractor requests. HTTP errors such
as 403 and 410 remain source failures; retired feed URLs must be updated in the
source configuration.

**Config** (`sources.rss`, list of entries):

```json
{
  "name": "Simon Willison",
  "url": "https://simonwillison.net/atom/everything/",
  "enabled": true,
  "category": "ai-tools",
  "content_extractor": "trafilatura"
}
```

- `category` — optional tag for grouping (e.g., `"programming"`, `"microblog"`)
- `content_extractor` — optional name of an extractor defined in `extractors` config; when set, the full article text replaces the feed-provided excerpt (see [Extractors](extractors.md))

**Extracted data**: title, URL, author, content (from `summary`/`description`/`content` fields, or full article text if an extractor is configured), feed name, category, and entry tags.

## Reddit

**File**: `src/scrapers/reddit.py`

Anonymous access is best-effort. Subreddit listings try HTML, then JSON, then RSS if JSON is blocked. User listings try JSON, then HTML if blocked. A redirect to `/login` is not an empty listing, even if the login page returns HTTP 200. If the last fallback fails, the error includes the earlier attempts. Posts filtered out by age or score still count as a successful empty result.

- `GET https://old.reddit.com/r/{subreddit}/{sort}/` — subreddit posts
- `GET https://old.reddit.com/r/{subreddit}/comments/{post_id}/` — post comments
- `GET /r/{subreddit}/{sort}.json` — subreddit posts fallback
- `GET /user/{username}/submitted.json` — user submissions
- `GET https://old.reddit.com/user/{username}/submitted/` — user submissions fallback when JSON is blocked
- `GET /r/{subreddit}/comments/{post_id}.json` — post comments fallback
- `GET /r/{subreddit}/{sort}/.rss` — subreddit posts fallback when JSON is blocked

Subreddits and users are fetched sequentially. Comments are sorted by score, limited to the configured count, and exclude moderator-distinguished comments. Self-text is stored in `content` and truncated at 1500 chars. Each selected comment is stored in `comments` as a `Comment` with author, text, score and `source_type=reddit`, and is truncated at 500 chars. Comments fetched through the RSS fallback use the same structure.

**Config** (`sources.reddit`):

```json
{
  "enabled": true,
  "fetch_comments": 5,
  "subreddits": [
    {
      "subreddit": "MachineLearning",
      "sort": "hot",
      "fetch_limit": 25,
      "min_score": 10,
      "category": "ai-ml"
    }
  ],
  "users": [
    {
      "username": "spez",
      "sort": "new",
      "fetch_limit": 10,
      "category": "social"
    }
  ]
}
```

- `sort` — `hot`, `new`, `top`, `rising`, or `controversial` (subreddits); `hot` or `new` (users)
- `time_filter` — for `top` and `controversial` sorts: `hour`, `day`, `week`, `month`, `year`, `all`
- `min_score` — minimum post score (subreddits only)
- `category` — optional tag for balanced digest grouping; set per subreddit or per user entry

**Rate limiting**: Reddit JSON and RSS requests, Telegram channel requests, and GDELT requests retry once on HTTP 429. Horizon honors `Retry-After` up to 60 seconds per request (default: 5 seconds). If the server asks for a longer delay, Horizon skips that retry rather than sending it early. Telegram can still try its next endpoint.

**Extracted data**: title, URL, author, score, upvote ratio, comment count, subreddit, flair, self-text in `content`, typed top comments in `comments`, and category.

## OpenBB

**File**: `src/scrapers/openbb.py`

Uses the [OpenBB Platform](https://www.openbb.co/platform) Python SDK to fetch company news and optional filings for one or more ticker watchlists.

The scraper imports `openbb` lazily. If the optional dependency is not installed, it reports a source failure. Other healthy sources can still produce a digest; the CLI fails when every attempted source fails.

**Config** (`sources.openbb`):

```json
{
  "enabled": true,
  "fetch_filings": false,
  "filings_provider": "sec",
  "watchlists": [
    {
      "name": "megacaps",
      "symbols": ["AAPL", "MSFT", "NVDA"],
      "enabled": true,
      "provider": "yfinance",
      "fetch_limit": 20,
      "category": "equities"
    }
  ]
}
```

- `watchlists` — each enabled watchlist triggers one `news.company()` call per run
- `provider` — OpenBB provider name for that watchlist
- `symbols` — tickers fetched together for the same provider
- `fetch_limit` — maximum news rows per watchlist and filing rows per symbol
- `fetch_filings` — when enabled, also call `obb.equity.fundamental.filings()` once per distinct symbol in each enabled watchlist. Off by default.
- `filings_provider` — provider for filing requests, independent of the news provider. Defaults to `sec`.
- `category` — optional metadata tag stored on each item

Behavior:

- Wraps the synchronous OpenBB SDK in `asyncio.to_thread` so the event loop stays responsive
- Deduplicates news and filings by URL within each processing profile
- Includes date-only filings when their UTC day overlaps the collection window. They can recur in adjacent runs with the same ID. Exact timestamps use the normal cutoff.
- Includes the document description, reporting period end and item numbers when available, without downloading the full filing. A failed filing request leaves news and other symbols available.
- Skips malformed rows, rows without URL/title/date, and items older than the current time window
- Keeps fetching other watchlists if one provider call fails

**Credentials**: provider-specific secrets are resolved by the OpenBB SDK from its own environment variables or settings file. Horizon does not pass those values directly.

**Extracted data**: title, URL, author, published time, article body/excerpt, watchlist name, provider, category, and symbol list.

## Twitter

**File**: `src/scrapers/twitter.py`

Both modes fetch user timelines. Only Apify supports keyword searches and fetching reply text.

- **Apify** (default): set `APIFY_TOKEN` in your `.env`. Get a token at [console.apify.com](https://console.apify.com/account/integrations).
- **Playwright**: requires a logged-in X account, but no Apify account or fees. See the [Twitter / X Cookie Guide](twitter-cookies.md).

In Apify mode, Horizon calls the `altimis~scweet` actor via the Apify REST API.

Flow:
1. POST to `/v2/acts/{actor_id}/runs` to trigger a run
2. Poll `/v2/actor-runs/{run_id}` until status is `SUCCEEDED` or a terminal failure
3. GET `/v2/datasets/{dataset_id}/items` to retrieve results

Profile timelines use `source_mode: "profiles"`. Keyword discovery and reply expansion reuse `source_mode: "search"` with `search_query`.

When users are configured, a single profile run fetches their timelines together. Each non-empty keyword query starts a separate search run, independently of the configured users. Either path can be used on its own. Results are filtered to the current time window and merged with deduplication by tweet ID across all runs.

**Config** (`sources.twitter`):

```json
{
  "enabled": true,
  "users": ["karpathy", "ylecun"],
  "keywords": ["LLM", "open source"],
  "fetch_limit": 10,
  "fetch_reply_text": false,
  "max_replies_per_tweet": 3,
  "max_tweets_to_expand": 10,
  "reply_min_likes": 5,
  "actor_id": "altimis~scweet",
  "apify_token_env": "APIFY_TOKEN"
}
```

- `users` — Twitter screen names to monitor, without the `@` prefix
- `keywords` — independent Apify search queries (`source_mode: "search"`), not filters on the configured users' timelines. Not supported in Playwright mode.
- `fetch_limit` — in Apify mode, each profile or keyword-search actor run requests up to `max(100, fetch_limit)` tweets. This is not a combined limit: the example above starts three discovery runs with a limit of 100 tweets each, before time filtering and deduplication. Each keyword adds an actor run and associated Apify usage.
- `category` — optional tag for balanced digest grouping (applies to all tweets from this source)
- `fetch_reply_text` — when `true`, a second Apify run fetches reply bodies for each important tweet and adds them to that tweet's `comments` as `Comment` entries (`author`, `text`, likes as `score`, reply count as `replies`, `source_type=twitter`). AI prompts render them under `--- Top Comments ---`.
- `max_replies_per_tweet` — maximum reply comments stored per tweet (sorted by engagement score)
- `max_tweets_to_expand` — cap on reply expansion runs per pipeline cycle, to control Apify credit usage
- `reply_min_likes` — minimum likes required for a reply to be included
- `actor_id` — Apify actor ID (default: `altimis~scweet`)
- `apify_token_env` — environment variable name containing the Apify API token
- `mode` — `"apify"` (default) or `"playwright"`
- `cookie_dir` — directory holding exported cookie JSON files (Playwright mode; default: `data`)
- `cookie_file_pattern` — glob matched inside `cookie_dir` for cookie files (default: `x_cookies_*.json`)

**Extracted data**: tweet text in `content`, URL, author, publish time, likes, retweets, replies, views, category, and (optionally) typed reply comments in `comments`.

## Bluesky

**File**: `src/scrapers/bluesky.py`

Uses the unauthenticated ATProto AppView HTTP API:

- `GET {api_base}/xrpc/app.bsky.feed.getAuthorFeed` — public posts for a handle (`actor`, `limit`, `filter`). Default `api_base` is `https://public.api.bsky.app`.
- `GET https://api.bsky.app/xrpc/app.bsky.feed.searchPosts` — public keyword search (`q`, `limit`, `sort`, optional `lang` and `since`) when `api_base` is the default. `public.api.bsky.app` rejects unauthenticated `searchPosts` (HTTP 403), so search is sent to `https://api.bsky.app` unless a custom `api_base` is configured, in which case that origin is used for both methods.

Author feeds use `filter=posts_no_replies` when `exclude_replies` is true, otherwise `posts_with_replies`. Reposts in an author feed are dropped when `exclude_reposts` is true. Keyword searches pass `since` as an ATProto timestamp so the AppView can bound the result set; items are still filtered to the collection window locally.

Users and keyword queries are fetched independently, so one failing handle or query does not fail the rest of the Bluesky source. Within each profile route, duplicate AT URIs keep the first configured match (users before keywords), regardless of response order. HTTP 429 responses wait for `Retry-After` (capped at 60 seconds) and retry once.

**Config** (`sources.bluesky`):

```json
{
  "enabled": true,
  "api_base": "https://public.api.bsky.app",
  "users": [
    {
      "handle": "bsky.app",
      "fetch_limit": 30,
      "min_likes": 0,
      "exclude_replies": true,
      "exclude_reposts": true
    }
  ],
  "keywords": [
    {
      "query": "open source LLM",
      "fetch_limit": 30,
      "min_likes": 0,
      "lang": "en",
      "sort": "latest"
    }
  ]
}
```

- `enabled` — Bluesky is off until this is `true` (default: `false`)
- `api_base` — AppView origin for author feeds (default: `https://public.api.bsky.app`). Keyword search uses `https://api.bsky.app` at that default because `public.api.bsky.app` rejects unauthenticated `searchPosts`; a custom origin is used for both feeds and searches.
- `users[].handle` — account handle; a leading `@` is stripped
- `keywords[].query` — search text
- `fetch_limit` — posts requested per user or query (default: `30`, AppView cap `100`)
- `min_likes` — minimum like count
- `exclude_replies` / `exclude_reposts` — author-feed filters (defaults: `true`)
- `lang` / `sort` — keyword-search language and `"latest"` / `"top"` ordering

**Extracted data**: canonical `https://bsky.app/profile/{handle}/post/{rkey}` URL, a concise title from the first line or sentence (or an external embed title), post text plus external embed title/description/URI and quoted post text in `content`, and metadata for `handle`, `display_name`, `likes`, `reposts`, `replies`, `external_url`, and `query` when the item came from keyword search.

## Mastodon

**File**: `src/scrapers/mastodon.py`

Uses the unauthenticated Mastodon REST API:

- `GET https://{instance}/api/v1/accounts/lookup?acct={username}` — resolve a public account
- `GET https://{instance}/api/v1/accounts/{id}/statuses` — that account's statuses (`limit`, `exclude_replies`, `exclude_reblogs`)
- `GET https://{instance}/api/v1/timelines/tag/{tag}` — a hashtag timeline (`limit`, and `local` when enabled)

HTML `content` is converted to plain text. A boost uses the reblogged status for text, URL, id, account, language, and engagement counts; the boost's `created_at` is used for the collection window. A `spoiler_text` content warning is prepended when present; link preview `card` title/description/url and `poll` option titles are appended. Canonical URL is `status.url`, falling back to `status.uri`.

Accounts and hashtags are fetched independently, so one failing target does not fail the rest of the Mastodon source. Within each profile route, duplicate status IDs keep the first configured match (accounts before hashtags), regardless of response order. HTTP 429 responses wait for `Retry-After` (delta-seconds or HTTP-date) up to 60 seconds and retry once. If the server asks for a longer delay, Horizon skips that retry rather than sending it early.

**Config** (`sources.mastodon`):

```json
{
  "enabled": true,
  "default_instance": "mastodon.social",
  "accounts": [
    {
      "acct": "@Gargron@mastodon.social",
      "fetch_limit": 40,
      "min_favourites": 0,
      "exclude_replies": true,
      "exclude_reblogs": true
    }
  ],
  "hashtags": [
    {
      "tag": "opensource",
      "local": false,
      "fetch_limit": 40,
      "min_favourites": 0,
      "exclude_replies": true,
      "language": "en"
    }
  ]
}
```

- `enabled` — Mastodon is off until this is `true` (default: `false`)
- `default_instance` — hostname used when an account or hashtag omits `instance` (default: `mastodon.social`)
- `accounts[].acct` — account address; a leading `@` is stripped. `user@instance` selects that instance unless `instance` is set
- `hashtags[].tag` — hashtag name; a leading `#` is stripped
- `instance` — optional hostname (scheme and trailing slashes are stripped)
- `local` — hashtag-only; limit results to the selected instance
- `fetch_limit` — statuses requested per account or hashtag (default: `40`, API cap `40`)
- `min_favourites` — minimum favourite count
- `exclude_replies` / `exclude_reblogs` — skip replies and, on account feeds, boosts (defaults: `true`)
- `language` — optional case-insensitive `status.language` filter

**Extracted data**: canonical status URL, a concise title from the first line or sentence (or a content warning, link card, or poll option), plain-text content plus card and poll text, and metadata for `instance`, `acct`, `display_name`, `favourites`, `reblogs`, `replies`, `language`, `card_url`, `hashtag` when the item came from a hashtag fetch, and `category`. `instance` identifies the server queried; `acct` retains the home domain of remote authors, e.g. `bob@fosstodon.org`.

## Ashby job boards

**File**: `src/scrapers/ashby.py`

Uses the [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api),
`GET https://api.ashbyhq.com/posting-api/job-board/{board}`, without credentials.
Only explicitly configured boards and postings with `isListed: true` are collected.
The API returns current listings, not a historical archive; `publishedAt` is
the last publication timestamp, not an application deadline or the original posting date.

**Config** (`sources.ashby`, a list of entries):

```json
{
  "board": "rivianvw.tech",
  "name": "Rivian and Volkswagen Group Technologies",
  "employment_types": ["Intern"],
  "fetch_limit": 50,
  "profile": "early-career-opportunities"
}
```

Each board uses the slug in its public `jobs.ashbyhq.com/<board>` URL. An empty
`employment_types` list includes all employment types. Optional `location_keywords`
and `title_keywords` narrow candidates using case-insensitive substring matches.
Some internship postings have an employment type of FullTime; omit the type
filter and use title keywords when that matters. Newest valid postings
inside the collection window are selected up to `fetch_limit`. Postings are
deduplicated by canonical job URL and profile route. Failed boards are
reported independently; HTTP 429 is retried once only if the requested delay
is at most 60 seconds.

**Extracted data**: title, public job URL, employer label, last publication
time, job description, location, employment and workplace types, department,
team, and public application URL when available. No application is submitted.


## Greenhouse job boards

**File**: `src/scrapers/greenhouse.py`

Uses the [public Greenhouse Job Board API](https://docs.greenhouse.io/job-board.html):
- `GET /v1/boards/{board}/jobs` — currently published posts, filtered by
  `updated_at`, optional location/title keywords, and a per-board limit.
- `GET /v1/boards/{board}/jobs/{id}` — details only for selected posts,
  including first publication date and application deadline when available.

No credentials are required for these reads. Only configured boards are fetched;
prospect posts without a valid internal job ID are excluded. Each selected
posting must have a valid original publication and update timestamp. The collection
window applies to the latter; the digest retains the original publication time.
A listing's update time is not proof of a new vacancy or application deadline.
Requests are sequential; rate-limited requests can retry once when the delay is
within 60 seconds. Detail failures are reported without dropping other jobs.

See [Configuration](configuration.md#greenhouse-job-boards) for settings and
[the early-career audience recipe](early-career.md) for an optional custom profile.
