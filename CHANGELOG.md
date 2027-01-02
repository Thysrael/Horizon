# Changelog

Notable changes for Horizon users and contributors.

## 2.2.0 - 2027-01-02

### Breaking Changes

- Docker Compose now requires a `.env` file next to `docker-compose.yml` (#509).
  Keep your existing file. If you supply credentials elsewhere, an empty file is enough.

### Added

- feat(zhihu): fetch hot lists and keyword results with quota checks
- feat(reddit): prefer Redlisten for posts, comments and keyword searches
- feat(filters): apply profile exclusions before merging or immediately after automatic routing
- feat(collection): filter muted sources before merging stories
- feat(cli): run one profile with pre-fetch filtering and local-only output
- feat(github): show starring users in the digest and count them for scoring
- feat(i18n): add Punjabi (Gurmukhi) digest labels and section headings (#545)
- feat(profiles): add a science news profile (#431)
- feat(localization): add Sinhala (si) fixed interface labels
- feat(mastodon): add public REST API source scraper (#420)
- feat(collection): exclude stories by keyword, domain or author before AI scoring

### Fixed

- fix(wechat): preserve Markdown link destinations when stripping CJK italics
- fix(hackernews): resolve relative story URLs and fall back on invalid URLs (#599)
- fix(twitter): normalize handles consistently for profiles, tweets and replies
- fix(twitter): strip leading @ from scweet handles in _parse_item (#598)
- fix(security): pin resolved public IPs in safe_request against DNS rebinding (#595)
- fix(bluesky): keep facet links that are prefixes of longer URLs (#573)
- fix(filters): match internationalized domains in social cards and article links (#596)
- fix(dedup): match arXiv HTML links with the same abstract and PDF version (#597)
- fix(filters): match Twitter handles in exclude_authors (#593)
- fix(dedup): merge feed links that carry publisher tracking parameters (#589)
- fix(mcp): bind server workspace and config at startup and redact expanded settings
- fix(rss): keep distinct stories when the feed homepage uses a relative base
- fix(delivery): keep link parameters intact in webhook, Feishu, and WeChat messages (#591)
- fix(filters): match Bluesky and Mastodon handles in exclude_authors (#588)
- fix(pages): keep the dashes of command-line options on the site (#586)
- fix(enricher): keep a story in the languages that succeeded (#587)
- fix(tools): isolate web_search in killable child processes (#560)
- fix(rss): return <invalid-url> when redacting malformed URLs (#585)
- fix(setup): validate AI source recommendations with a shared source builder (#584)
- fix(scrapers): do not end short post titles at a short first word or an ellipsis (#580)
- fix(setup): skip short preset terms inside unrelated words (#582)
- fix(extractors): keep code blocks that a page wraps in a figure (#583)
- fix(deps): keep unlocked installs on httpx-compatible provider SDKs
- fix(setup): show the command for the saved config location (#581)
- fix(i18n): use localized profile headings for regional tags (#579)
- fix(scrapers): name the author of quoted posts and keep Mastodon quotes (#576)
- fix(history): keep searching when a malformed archive link has a fragment (#575)
- fix(history): match Hebrew words with and without niqqud (#574)
- fix(bluesky): keep image descriptions from gallery posts (#571)
- fix(cli): exit with status 130 on Ctrl+C (#570)
- fix(bluesky): keep the category of users and queries (#565)
- fix(mastodon): honor exclude_replies for boosted replies (#563)
- fix(setup): report failed preset and AI requests in the wizard (#568)
- fix(feeds): separate adjacent terms and values in USGS-style Atom summaries (#566)
- fix(history): keep Devanagari and Bengali vowel signs in search terms (#564)
- fix(rss): keep entries that link to the feed's homepage separate (#557)
- fix(email): keep link parameters intact in the plain-text part (#556)
- fix(pages): resolve contents links in the feeds against the post (#555)
- fix(ai): avoid extracting standalone answers from JSON arrays (#551)
- fix(email): retry unsubscribe requests after subscriber storage failures (#567)
- fix(email): stop waiting for mail servers that do not respond (#558)
- fix(scrapers): apply social post title limits to fallback text (#554)
- fix(i18n): restart RTL digest isolation at single paragraph breaks (#552)
- fix(webhook): escape placeholder values in JSON string bodies (#550)
- fix(reddit): retry the subreddit HTML listing after Retry-After (#494)
- fix(ai): match fallback HTTP statuses as whole tokens (#459)
- fix(rss): fall back to article link for blank GUIDs (#542)
- fix(bluesky): use the author DID for posts with handle.invalid (#498)
- fix(dedup): merge arXiv abstract and PDF links for the same revision (#548)
- fix(datetime): skip timestamps that overflow when converting to UTC (#451)
- fix(scrapers): keep Bluesky and Mastodon posts that only have image descriptions (#442)
- fix(mcp): isolate workspace settings across concurrent pipeline calls
- fix: preserve send-only email and refine feed pagination, links and digest rendering
- fix(twitter): read uppercase proxy variables in Playwright mode (#496)
- fix(reddit): fall back when a listing answers with a non-JSON body (#493)
- fix(pages): style the source line of Bluesky and Mastodon items (#461)
- fix(email): remove the stray backslash before "<" in reference titles (#426)
- fix(history): keep words containing dotted İ intact in digest search (#527)
- fix(wechat): avoid an extra reply when the reminder already fits (#501)
- fix(mcp): report missing Azure endpoint variables during config validation (#465)
- fix(hackernews): keep full URLs for shortened links (#529)
- fix(config): allow disabling email without SMTP/IMAP settings (#539)
- fix(docker): 支持按宿主属主构建并限制容器写权限 (#530)
- fix(digest): keep multiline titles on a single heading line (#519)
- fix(i18n): keep digest language consistent on Back and in notification filters (#510)
- fix(ai): include Bluesky and Mastodon engagement in analysis (#469)
- fix(telegram): fetch older preview pages up to fetch_limit (#468)
- fix(common): strip script and style tags in html_to_text (#546)
- fix(i18n): resolve regional language tags to available digest labels (#512)
- fix(i18n): honor explicit Arabic and Hebrew scripts in digest layout
- fix(scrapers): count returned Bluesky posts and restore RSS retries only on success
- fix(scrapers): read Bluesky pages past 100 and stop repeated RSS rate-limit waits (#531)
- fix(i18n): normalize locale lookups and validate digest translations
- fix(ai): negotiate only explicitly rejected parameters and cache successful retries
- fix(telegram): keep posts with a shared link separate (#499)
- fix(webhook): preserve form fields when substituting placeholder values (#528)
- fix(ai): ignore consecutive reasoning drafts and reject partial JSON objects (#513)
- fix(cli): keep the collection date when a digest runs past midnight UTC (#522)
- fix(mcp): apply pipeline language overrides to enrichment (#520)
- fix(ai): name required fields when requesting a complete JSON response
- fix(ai): omit provider error bodies from fallback diagnostics (#514)
- fix(twitter): send Apify token in Authorization header instead of URL (#541)
- fix(email): avoid expunging unrelated mail during subscription checks (#521)
- fix(config): reject non-positive fetch_limit for Reddit, Twitter and OpenBB sources
- fix(github): keep every starring username when stars of the same repo merge
- fix(logging): omit raw Apify polling exceptions and streamline redaction tests
- fix(twitter): keep the Apify token out of polling error logs (#495)
- fix(webhook): redact Feishu/Lark hook tokens and URL credentials (#458)
- fix(ai): drop temperature only when that parameter is rejected (#457)
- fix(ai): switch token parameters only when the sent name is rejected (#456)
- fix(scrapers): keep Unicode letters when shortening social titles (#455)
- fix(links): require a hostname in display HTTP links (#453)
- fix(github): distinguish empty Trending charts from error pages (#450)
- fix(ai): accept JSON fence tags with different case or spacing (#449)
- fix(pages): keep Norwegian posts in the language menu (#446)
- fix(mastodon): find remote accounts through the selected instance (#444)
- fix(scrapers): do not retry Bluesky and RSS before Retry-After allows it (#443)
- fix(scrapers): preserve original and repost timestamps for Bluesky and Mastodon
- fix(bluesky): use the repost time for the collection window (#440)
- fix(github): 分别保留各张热榜的采集错误 (#439)
- fix(scrapers): 区分采集失败与合法的空订阅 (#438)
- fix(history): match fullwidth and ASCII text in archived headlines (#436)
- fix(localization): reword two Sinhala empty-digest lines per review

### Performance

- perf(scrapers): keep feed parsing off the event loop (#518)
- perf(history): reuse BM25 matches when ranking past digests (#525)
- perf(ai): defer provider SDK imports until first use
- perf(ai): load the Gemini SDK only when Gemini is used (#507)

## 2.1.0 - 2026-12-28

### Added

- feat(bluesky): add public AppView source scraper (#367)
- feat(pages): reach Arabic posts from the site home page and language toggle (#330)
- feat(i18n): add French (fr) fixed interface labels (#343)
- feat(sources): add GitHub Trending scraper (#329)
- feat(webhook): support WeCom group robot delivery (#320)
- feat(cli): summarize pipeline and delivery results after each run
- feat: localize digests in Arabic with right-to-left layout (#309)

### Fixed

- fix(gdelt): retry once after HTTP 429 (#430)
- fix(history): exclude the Google News source line from archived summaries (#432)
- fix(gdelt): show the error message GDELT returns (#428)
- fix(links): keep reference links with square brackets in the path or query (#427)
- fix(history): find words written with Arabic vowel signs (#425)
- fix(bluesky): expand shortened link text to the full facet URI (#409)
- fix(security): use httpx redirect handling in safe_request (#406)
- fix(bluesky): do not cut titles inside version numbers and names (#418)
- fix(ai): use the configured base URL with Gemini (#419)
- fix(scrapers): read HTML content of feed entries without a summary as HTML (#417)
- fix(mcp): clear the published path when a summary is only a preview (#415)
- fix(webhook): omit content argument on GET and verify encoded queries with httpx
- fix(webhook): encode placeholder values in the webhook URL (#390)
- fix(summarizer): list a page once in References (#410)
- fix(reddit): report blocked listings and preserve source-specific scores
- fix(telegram): report landing pages as unavailable previews (#398)
- fix(dedup): preserve zero scores when merging cross-source stories (#396)
- fix(scrapers): preserve trailing ampersands with shared lxml text extraction
- fix(twitter): keep posts that arrive on the last scroll (#394)
- fix(twitter): keep the full text of long posts and reposts (#393)
- fix(webhook): send one Content-Type header whatever its configured case (#392)
- fix(scrapers): skip Reddit and Telegram retries beyond the wait budget
- fix(ai): restrict aiohttp fallback to connection failures and simplify truncation warnings
- fix(ai): limit Gemini requests to 10 minutes and fall back when it is unreachable (#377)
- fix(setup): check the existing config before the first question (#404)
- fix(ai): warn when an answer is cut off by the token limit (#384)
- fix(ai): return an empty text when Gemini sends none (#380)
- fix(digest): remove characters that break the RSS feeds (#381)
- fix(ai): ignore drafts in the reasoning of a model (#378)
- fix(ai): allow long answers with Anthropic (#400)
- fix(reddit): load the comments of at most two posts at once (#401)
- fix(setup): save a complete Azure config (#402)
- fix(setup): align example profile thresholds with wizard defaults
- fix(setup): set a score threshold for every built-in profile (#376)
- fix(reddit): use the discussion link when a post links to an invalid URL (#374)
- fix(webhook): bound batch retry waits and share Retry-After parsing
- fix(webhook): send a message again after a rate limit (#385)
- fix(mcp): date a summary by its run instead of today (#371)
- fix(config): comment out the placeholder GitHub token in .env.example (#372)
- fix(readme): remove underlined whitespace between badges
- fix(history): match canonically equivalent Unicode in digest search (#368)
- fix(bluesky): preserve profile routes and simplify fetching and tests
- fix(reddit): do not fall back when min_score filters every post (#363)
- fix(pages): style source and tag lines of every source and language (#362)
- fix(history): match story links with tracking parameters (#350)
- fix(twitter): link to the post in Apify mode (#349)
- fix(twitter): wait for posts instead of the profile response (#344)
- fix(openbb): retain filings on the cutoff day and include reporting context
- fix(openbb): fetch filings for opted-in watchlists (#361)
- fix(webhook): accept code 200 as success for generic webhooks (#351)
- fix(webhook): skip an empty webhook URL instead of stopping the run (#347)
- fix(reddit): skip moderator comments on old Reddit pages (#345)
- fix(telegram): skip invalid external links without losing channel messages
- fix(config): validate Telegram and Hacker News limits and Twitter mode
- fix(cli): render dynamic diagnostics and notification previews as literal text
- fix(delivery): remove dead table of contents links from digests (#342)
- fix(email): give unsubscribe instructions that work (#341)
- fix(cli): escape source text and errors in console output (#340)
- fix(scrapers): normalize HTML feed fields while preserving plain text and Markdown
- fix(twitter): decode escaped post text in Playwright mode (#338)
- fix(github): stop on stale event pages and retain results on pagination failure
- fix(github): collect paginated user events (#336)
- fix(reddit): decode HTML entities in RSS fallback content (#335)
- fix(extractors): run page decoding and trafilatura extraction off the event loop
- fix(extractors): honor the charset a page declares in its HTML (#334)
- fix(setup): accept GitHub Trending recommendations and distinguish chart filters
- fix(setup): enable merged Reddit, Telegram, and Hacker News sources (#328)
- fix(setup): resolve tag aliases when matching preset sources (#327)
- fix(cli): escape dynamic error text in Rich markup (#326)
- fix(pages): add the required author to the Atom feeds (#331)
- fix(mcp): align enrichment failure and publication behavior with the CLI
- fix(mcp): inherit fetch workspace and config paths across staged runs
- fix(mcp): use configured languages and read the last generated summary by default
- fix(mcp): honor configured collection window (#324)
- fix(history): find Russian, Arabic, Japanese and Korean words (#322)
- fix(tools): return only absolute links from web_search (#307)
- fix: wrap response body in io.BytesIO for feedparser.parse() (#317)
- fix(enricher): let the model correct invalid search arguments (#319)
- fix: preserve source routes, stabilize ordering and surface failures
- fix(mcp): align collection with the CLI and reuse one orchestrator per run
- fix(mcp): clear stale stage statistics on reruns and centralize stage tracking
- fix(history): exclude the current URL when the digest percent-encoded it (#318)
- fix: prevent web-search stalls from blocking daily runs (#316)
- fix(storage): keep ${VAR} references when saving the config (#312)
- fix(ai): log the provider error when analysis retries run out (#313)
- fix(summarizer): show tags literally inside their code spans (#308)
- fix(rss): report a response that is not a feed as a failure (#306)
- fix(security): upgrade brotli and brotlicffi for CVE-2026-111497 (#305)

### Performance

- perf(pages): split digest language indexes by month and skip homepage fetch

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
