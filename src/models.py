"""Core data models for Horizon."""

from datetime import datetime, timezone
from enum import Enum
import re
from typing import Annotated, Literal, Optional, List, Dict, Any, NamedTuple, Union
from pydantic import BaseModel, ConfigDict, HttpUrl, Field, StringConstraints, field_validator, model_validator

from .common.links import filter_domain


class SourceType(str, Enum):
    """Supported information source types."""

    GITHUB = "github"
    HACKERNEWS = "hackernews"
    RSS = "rss"
    REDDIT = "reddit"
    ZHIHU = "zhihu"
    TELEGRAM = "telegram"
    TWITTER = "twitter"
    BLUESKY = "bluesky"
    MASTODON = "mastodon"
    OPENBB = "openbb"
    # Retired: OSS Insight shut down on 2026-12-04. Kept so previously stored
    # items with source_type="ossinsight" still deserialize.
    OSSINSIGHT = "ossinsight"
    GDELT = "gdelt"
    GOOGLE_NEWS = "google_news"


class SourceDefinition(NamedTuple):
    """How a top-level source is represented in SourcesConfig."""

    config_field: str
    config_is_list: bool = False
    item_fields: tuple[str, ...] = ()


SOURCE_REGISTRY = {
    SourceType.GITHUB.value: SourceDefinition("github", config_is_list=True),
    SourceType.HACKERNEWS.value: SourceDefinition("hackernews"),
    SourceType.RSS.value: SourceDefinition("rss", config_is_list=True),
    SourceType.REDDIT.value: SourceDefinition("reddit", item_fields=("subreddits", "users", "keywords")),
    SourceType.ZHIHU.value: SourceDefinition("zhihu", config_is_list=True),
    SourceType.TELEGRAM.value: SourceDefinition("telegram", item_fields=("channels",)),
    SourceType.TWITTER.value: SourceDefinition("twitter", item_fields=("users", "keywords")),
    SourceType.BLUESKY.value: SourceDefinition("bluesky", item_fields=("users", "keywords")),
    SourceType.MASTODON.value: SourceDefinition("mastodon", item_fields=("accounts", "hashtags")),
    SourceType.OPENBB.value: SourceDefinition("openbb", item_fields=("watchlists",)),
    SourceType.GDELT.value: SourceDefinition("gdelt"),
    SourceType.GOOGLE_NEWS.value: SourceDefinition("google_news"),
}

# Source types that no longer have a working scraper and are excluded from
# SOURCE_REGISTRY. Their config sections are still accepted but ignored.
RETIRED_SOURCE_TYPES = frozenset({SourceType.OSSINSIGHT.value})

ProfileRoute = Optional[Union[str, List[str]]]


def profile_route_key(profile: ProfileRoute) -> str | tuple[str, ...]:
    """Keep distinct editorial routes separate when deduplicating items."""
    if isinstance(profile, list):
        return tuple(name.strip() for name in profile)
    return (profile or "auto").strip() or "auto"


class ClassificationResult(BaseModel):
    """Resolved processing profile for a content item."""

    profile: str
    method: Literal["source_override", "ai_match"]
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    reason: Optional[str] = None


class ContentAnalysis(BaseModel):
    """Profile-driven first-pass analysis."""

    score: Optional[float] = Field(default=None, ge=0, le=10, allow_inf_nan=False)
    reason: str
    summary: str
    tags: List[str] = Field(default_factory=list)


class ArtifactSource(BaseModel):
    """External source used while producing an artifact."""

    id: str
    title: str
    url: str


class ContentBlock(BaseModel):
    """A renderable section produced by an enrichment profile."""

    id: str
    type: Literal["section"] = "section"
    title: str
    content: str
    source_refs: List[str] = Field(default_factory=list)
    primary: bool = False


class ContentArtifact(BaseModel):
    """Localized, profile-defined enriched content."""

    language: str
    title: str
    blocks: List[ContentBlock] = Field(default_factory=list)
    sources: List[ArtifactSource] = Field(default_factory=list)


class ProcessingResult(BaseModel):
    """All AI processing state for a content item."""

    classification: ClassificationResult
    analysis: Optional[ContentAnalysis] = None
    artifacts: Dict[str, ContentArtifact] = Field(default_factory=dict)


class Comment(BaseModel):
    """A community comment attached to a content item."""

    model_config = ConfigDict(extra="forbid")

    text: str
    author: Optional[str] = None
    score: Optional[int] = None
    replies: Optional[int] = None
    source_type: Optional[SourceType] = None


class ContentItem(BaseModel):
    """Unified content item model from any source."""

    model_config = ConfigDict(extra="forbid")

    id: str  # Format: {source}:{subtype}:{native_id}
    source_type: SourceType
    title: str
    url: HttpUrl
    content: Optional[str] = None
    comments: List[Comment] = Field(default_factory=list)
    author: Optional[str] = None
    published_at: datetime
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = Field(default_factory=dict)
    profile: ProfileRoute = None
    processing: Optional[ProcessingResult] = None


class AIProvider(str, Enum):
    """Supported AI providers."""

    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    OPENAI_CHATGPT = "openai-chatgpt"
    AZURE = "azure"
    ALI = "ali"
    GEMINI = "gemini"
    DOUBAO = "doubao"
    MINIMAX = "minimax"
    DEEPSEEK = "deepseek"
    ATLASCLOUD = "atlascloud"
    OLLAMA = "ollama"
    LITELLM = "litellm"


# Provider-specific defaults used by setup and provider-chain expansion.
AI_PROVIDER_DEFAULTS = {
    AIProvider.ANTHROPIC: {
        "model": "claude-sonnet-5-5",
        "api_key_env": "ANTHROPIC_API_KEY",
        "base_url": None,
    },
    AIProvider.OPENAI: {
        "model": "gpt-5.6-sol",
        "api_key_env": "OPENAI_API_KEY",
        "base_url": None,
    },
    AIProvider.OPENAI_CHATGPT: {
        "model": "",  # Selected from the signed-in account's model catalog.
        "api_key_env": "",
        "base_url": None,
    },
    AIProvider.AZURE: {
        "model": "gpt-4",
        "api_key_env": "AZURE_OPENAI_API_KEY",
        "base_url": None,
        "azure_endpoint_env": "AZURE_OPENAI_ENDPOINT",
        "api_version": "2024-10-21",
    },
    AIProvider.ALI: {
        "model": "qwen-plus",
        "api_key_env": "DASHSCOPE_API_KEY",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    },
    AIProvider.GEMINI: {
        "model": "gemini-3.6-flash",
        "api_key_env": "GOOGLE_API_KEY",
        "base_url": None,
    },
    AIProvider.DOUBAO: {
        "model": "doubao-pro-32k",
        "api_key_env": "DOUBAO_API_KEY",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
    },
    AIProvider.MINIMAX: {
        "model": "MiniMax-M3.1-Flash",
        "api_key_env": "MINIMAX_API_KEY",
        "base_url": "https://api.minimax.io/v1",
    },
    AIProvider.DEEPSEEK: {
        "model": "deepseek-chat",
        "api_key_env": "DEEPSEEK_API_KEY",
        "base_url": "https://api.deepseek.com",
    },
    AIProvider.ATLASCLOUD: {
        "model": "deepseek-ai/deepseek-v4-flash",
        "api_key_env": "ATLASCLOUD_API_KEY",
        "base_url": "https://api.atlascloud.ai/v1",
    },
    AIProvider.OLLAMA: {
        "model": "llama3.1",
        "api_key_env": "",
        "base_url": "http://localhost:11434/v1",
    },
    # The model string picks the upstream (anthropic/..., bedrock/..., vertex_ai/...).
    # Without a base_url LiteLLM calls the provider directly with its own env
    # vars; with one, requests go through a LiteLLM proxy.
    AIProvider.LITELLM: {
        "model": "openai/gpt-4.1-mini",
        "api_key_env": "LITELLM_API_KEY",
        "base_url": None,
    },
}


class AIModelConfig(BaseModel):
    """Connection and request options for one model."""

    model_config = ConfigDict(extra="forbid")

    provider: AIProvider
    model: str
    base_url: Optional[str] = None
    api_key_env: str
    chatgpt_account: Optional[str] = None
    extra_body: Optional[Dict[str, Any]] = None
    # Azure OpenAI specific; required when provider == AZURE
    azure_endpoint_env: Optional[str] = None
    api_version: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def default_chatgpt_credentials(cls, value: Any) -> Any:
        if isinstance(value, dict) and value.get("provider") == AIProvider.OPENAI_CHATGPT:
            value = dict(value)
            value.setdefault("api_key_env", "")
        return value

    @model_validator(mode="after")
    def validate_chatgpt_settings(self) -> "AIConfig":
        if self.provider == AIProvider.OPENAI_CHATGPT:
            if not self.model.strip():
                raise ValueError("Choose a ChatGPT model using horizon-chatgpt models")
            if self.base_url and self.base_url.rstrip("/") != "https://api.openai.com/v1":
                raise ValueError("openai-chatgpt uses https://api.openai.com/v1; custom base_url is not supported")
            if self.extra_body:
                raise ValueError("ai.extra_body is not supported for openai-chatgpt preview requests")
            if self.api_key_env:
                raise ValueError("openai-chatgpt uses OAuth; leave api_key_env empty")
        return self


def locale_key(language: str) -> str:
    """Normalize lookup keys without changing configured output filenames."""
    return language.replace("_", "-").casefold()


def language_allowed(language: str, languages: Optional[List[str]]) -> bool:
    """Match whole output tags without changing the configured spelling."""
    if not languages:
        return True
    key = locale_key(language)
    return any(locale_key(tag) == key for tag in languages)


class AISettings(BaseModel):
    temperature: float = 0.3
    max_tokens: int = 4096
    throttle_sec: float = 0.0
    analysis_concurrency: int = 1
    enrichment_concurrency: int = 1
    languages: List[str] = Field(default_factory=lambda: ["en"])

    @field_validator("languages")
    @classmethod
    def validate_languages(cls, languages: List[str]) -> List[str]:
        """Allow conventional language tags while excluding path syntax."""
        language_tag = re.compile(r"^[A-Za-z]{2,8}(?:[-_][A-Za-z0-9]{1,8})*$")
        invalid = [language for language in languages if not language_tag.fullmatch(language)]
        if invalid:
            raise ValueError(f"invalid language code: {invalid[0]!r}")
        language_keys = [locale_key(language) for language in languages]
        if len(language_keys) != len(set(language_keys)):
            raise ValueError("output languages must be unique")
        return languages


class AIConfig(AISettings, AIModelConfig):
    """Single model, optionally with the legacy provider chain."""

    model_config = ConfigDict(extra="ignore")
    provider_chain: Optional[str] = None

    @model_validator(mode="after")
    def validate_chatgpt_chain(self):
        chain = [name.strip() for name in (self.provider_chain or "").split(",")]
        if "openai-chatgpt" in chain and self.provider != AIProvider.OPENAI_CHATGPT:
            raise ValueError("ChatGPT in provider_chain requires ai.provider=openai-chatgpt and its account-specific model")
        return self


class AIModelList(AISettings):
    """Ordered alternatives sharing the same generation settings."""

    model_config = ConfigDict(extra="forbid")
    models: List[AIModelConfig] = Field(min_length=1)

    @field_validator("models")
    @classmethod
    def validate_models(cls, models: List[AIModelConfig]) -> List[AIModelConfig]:
        if any(not entry.model.strip() for entry in models):
            raise ValueError("Each ai.models entry needs a non-empty model name")
        return models

    def client_configs(self) -> List[AIConfig]:
        shared = self.model_dump(exclude={"models"})
        return [AIConfig(**shared, **entry.model_dump()) for entry in self.models]


def configured_models(ai: AIConfig | AIModelList) -> List[AIModelConfig]:
    return ai.models if isinstance(ai, AIModelList) else [ai]


class GitHubSourceConfig(BaseModel):
    """GitHub source configuration."""

    type: str  # "user_events", "repo_releases", "trending", etc.
    username: Optional[str] = None
    owner: Optional[str] = None
    repo: Optional[str] = None
    since: Optional[str] = None  # trending chart: "daily" (default), "weekly", "monthly"
    language: Optional[str] = None  # trending: programming language filter
    spoken_language: Optional[str] = None  # trending: mapped to spoken_language_code
    enabled: bool = True
    category: Optional[str] = None
    profile: ProfileRoute = None

    def trending_filters(self) -> tuple[str, str, str]:
        """Return the effective chart filters for both fetching and deduplication."""
        period = (self.since or "").strip().lower()
        if period not in {"daily", "weekly", "monthly"}:
            period = "daily"
        language = (self.language or "").strip().lower().replace(" ", "-")
        spoken = (self.spoken_language or "").strip().lower()
        return period, language, spoken


class HackerNewsConfig(BaseModel):
    """Hacker News configuration."""

    enabled: bool = True
    fetch_top_stories: int = Field(default=30, ge=0)
    min_score: int = 100
    category: Optional[str] = None
    profile: ProfileRoute = None


class ExtractorType(str, Enum):
    TRAFILATURA = "trafilatura"
    FIRECRAWL = "firecrawl"
    OUTCRAWL = "outcrawl"
    SPECSTREAM = "specstream"


class TrafilaturaExtractorConfig(BaseModel):
    type: Literal[ExtractorType.TRAFILATURA] = ExtractorType.TRAFILATURA
    favor_precision: bool = False
    favor_recall: bool = False


class FirecrawlExtractorConfig(BaseModel):
    type: Literal[ExtractorType.FIRECRAWL] = ExtractorType.FIRECRAWL
    api_key_env: str = "FIRECRAWL_API_KEY"
    only_main_content: bool = True


class OutcrawlExtractorConfig(BaseModel):
    type: Literal[ExtractorType.OUTCRAWL] = ExtractorType.OUTCRAWL
    api_key_env: str = "OUTCRAWL_API_KEY"
    only_main_content: bool = True


class SpecStreamExtractorConfig(BaseModel):
    type: Literal[ExtractorType.SPECSTREAM] = ExtractorType.SPECSTREAM
    api_key_env: str = "SPECSTREAM_API_KEY"


ExtractorConfig = Annotated[
    Union[
        TrafilaturaExtractorConfig,
        FirecrawlExtractorConfig,
        OutcrawlExtractorConfig,
        SpecStreamExtractorConfig,
    ],
    Field(discriminator="type"),
]


class RSSSourceConfig(BaseModel):
    """RSS feed source configuration."""

    name: str
    url: HttpUrl
    enabled: bool = True
    category: Optional[str] = None
    content_extractor: Optional[str] = None
    profile: ProfileRoute = None


class RedditSubredditConfig(BaseModel):
    """Configuration for monitoring a specific subreddit."""

    subreddit: str
    enabled: bool = True
    sort: str = "hot"  # hot, new, top, rising
    time_filter: str = (
        "day"  # hour, day, week, month, year, all (only for top/controversial)
    )
    fetch_limit: int = Field(default=25, gt=0)
    min_score: int = 10
    category: Optional[str] = None
    profile: ProfileRoute = None


class RedditUserConfig(BaseModel):
    """Configuration for monitoring a specific Reddit user."""

    username: str  # without u/ prefix
    enabled: bool = True
    sort: str = "new"
    fetch_limit: int = Field(default=10, gt=0)
    category: Optional[str] = None
    profile: ProfileRoute = None


class RedditKeywordConfig(BaseModel):
    """Redlisten post search, newest first."""

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    enabled: bool = True
    fetch_limit: int = Field(default=10, gt=0)
    min_score: int = 0
    category: Optional[str] = None
    profile: ProfileRoute = None


class RedditConfig(BaseModel):
    """Reddit source configuration."""

    enabled: bool = True
    provider: Literal["auto", "redlisten", "anonymous"] = "auto"
    subreddits: List[RedditSubredditConfig] = Field(default_factory=list)
    users: List[RedditUserConfig] = Field(default_factory=list)
    keywords: List[RedditKeywordConfig] = Field(default_factory=list)
    fetch_comments: int = Field(default=5, ge=0)  # top comments per post, 0 to disable


class ZhihuHotListConfig(BaseModel):
    """A snapshot of the current Zhihu hot list."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["hot_list"] = "hot_list"
    enabled: bool = True
    fetch_limit: int = Field(default=10, ge=1, le=30)
    category: Optional[str] = None
    profile: ProfileRoute = None


class ZhihuSearchConfig(BaseModel):
    """One Zhihu keyword search for articles and answers."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["search"] = "search"
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    enabled: bool = True
    fetch_limit: int = Field(default=10, ge=1, le=10)
    min_votes: int = Field(default=0, ge=0)
    fetch_comments: int = Field(default=3, ge=0)
    category: Optional[str] = None
    profile: ProfileRoute = None


ZhihuSourceConfig = Annotated[ZhihuHotListConfig | ZhihuSearchConfig, Field(discriminator="type")]


class TelegramChannelConfig(BaseModel):
    """Configuration for monitoring a specific Telegram channel."""

    channel: str  # channel username, e.g. "zaihuapd"
    enabled: bool = True
    fetch_limit: int = Field(default=20, gt=0)
    category: Optional[str] = None
    profile: ProfileRoute = None


class TelegramConfig(BaseModel):
    """Telegram source configuration."""

    enabled: bool = True
    channels: List[TelegramChannelConfig] = Field(default_factory=list)


class BlueskyUserConfig(BaseModel):
    """Configuration for monitoring a Bluesky account's public posts."""

    handle: str
    enabled: bool = True
    fetch_limit: int = 30
    min_likes: int = 0
    exclude_replies: bool = True
    exclude_reposts: bool = True
    category: Optional[str] = None
    profile: ProfileRoute = None

    @field_validator("handle")
    @classmethod
    def normalize_handle(cls, value: str) -> str:
        return value.strip().lstrip("@")


class BlueskyKeywordConfig(BaseModel):
    """Configuration for a Bluesky public post search query."""

    query: str
    enabled: bool = True
    fetch_limit: int = 30
    min_likes: int = 0
    lang: Optional[str] = None
    sort: Literal["latest", "top"] = "latest"
    category: Optional[str] = None
    profile: ProfileRoute = None


class BlueskyConfig(BaseModel):
    """Bluesky public AppView source configuration.

    Uses the unauthenticated ATProto AppView HTTP API, so no session or
    app password is required. Author feeds and keyword searches are
    independent targets, deduplicated by AT URI within each profile route.
    """

    enabled: bool = False
    api_base: str = "https://public.api.bsky.app"
    users: List[BlueskyUserConfig] = Field(default_factory=list)
    keywords: List[BlueskyKeywordConfig] = Field(default_factory=list)
    profile: ProfileRoute = None


_MASTODON_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_MASTODON_HOST = re.compile(rf"^{_MASTODON_LABEL}(?:\.{_MASTODON_LABEL})*$")


def normalize_mastodon_instance(value: str) -> str:
    """Strip a URL scheme and slashes; keep a hostname, optionally with a port."""
    host = re.sub(r"^https?://", "", value.strip(), flags=re.IGNORECASE).strip().strip("/")
    if not host or any(char in host for char in "/?#@ "):
        raise ValueError("invalid Mastodon instance hostname")
    hostname, separator, port = host.rstrip(".").partition(":")
    hostname = hostname.rstrip(".").lower()
    if not hostname or len(hostname) > 253 or not _MASTODON_HOST.fullmatch(hostname):
        raise ValueError("invalid Mastodon instance hostname")
    if not separator:
        return hostname
    if not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError("invalid Mastodon instance hostname")
    return f"{hostname}:{int(port)}"


class MastodonTargetConfig(BaseModel):
    """Filters shared by Mastodon accounts and hashtags."""

    instance: Optional[str] = None
    fetch_limit: int = Field(default=40, ge=1, le=40)
    min_favourites: int = Field(default=0, ge=0)
    exclude_replies: bool = True
    language: Optional[str] = None
    category: Optional[str] = None
    profile: ProfileRoute = None
    enabled: bool = True

    @field_validator("instance")
    @classmethod
    def normalize_instance(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_mastodon_instance(value)


class MastodonAccountConfig(MastodonTargetConfig):
    """Configuration for monitoring a public Mastodon account."""

    acct: str
    exclude_reblogs: bool = True

    @field_validator("acct")
    @classmethod
    def normalize_acct(cls, value: str) -> str:
        return value.strip().lstrip("@")

    @model_validator(mode="after")
    def split_embedded_instance(self) -> "MastodonAccountConfig":
        if "@" not in self.acct:
            return self
        username, embedded = self.acct.rsplit("@", 1)
        self.acct = username.replace("@", "").strip()
        if not self.acct or not embedded.strip():
            return self
        host = normalize_mastodon_instance(embedded)
        if self.instance is None:
            self.instance = host
        elif self.instance != host:
            # The selected instance knows this remote account only by its full address.
            self.acct = f"{self.acct}@{host}"
        return self

    def resolve(self, default_instance: str) -> tuple[str, str]:
        return self.acct, self.instance or default_instance


class MastodonHashtagConfig(MastodonTargetConfig):
    """Configuration for monitoring a public Mastodon hashtag timeline."""

    tag: str
    local: bool = False

    @field_validator("tag")
    @classmethod
    def normalize_tag(cls, value: str) -> str:
        return value.strip().lstrip("#")


class MastodonConfig(BaseModel):
    """Mastodon public API source configuration.

    Uses the unauthenticated Mastodon REST API, so no login or app token is
    required. Account feeds and hashtag timelines are independent targets,
    deduplicated by status ID within each profile route.
    """

    enabled: bool = False
    default_instance: str = "mastodon.social"
    accounts: List[MastodonAccountConfig] = Field(default_factory=list)
    hashtags: List[MastodonHashtagConfig] = Field(default_factory=list)

    @field_validator("default_instance")
    @classmethod
    def normalize_default_instance(cls, value: str) -> str:
        return normalize_mastodon_instance(value)


class TwitterConfig(BaseModel):
    """Twitter source configuration.

    Two modes are supported:
    - "apify": Use Apify scweet actor (requires APIFY_TOKEN, more reliable)
    - "playwright": Use Playwright + browser cookies (free, no token needed)

    `keywords` uses Apify search mode. Playwright logs a warning and skips them.
    """

    enabled: bool = True
    mode: Literal["apify", "playwright"] = "apify"
    users: List[str] = Field(default_factory=list)
    keywords: List[str] = Field(default_factory=list)
    fetch_limit: int = Field(default=10, gt=0)
    category: Optional[str] = None
    profile: ProfileRoute = None
    fetch_reply_text: bool = False
    max_replies_per_tweet: int = 3
    max_tweets_to_expand: int = 10
    reply_min_likes: int = 0
    # Apify settings (used when mode == "apify")
    apify_token_env: str = "APIFY_TOKEN"
    actor_id: str = "altimis~scweet"
    # Playwright settings (used when mode == "playwright")
    cookie_dir: str = "data"
    cookie_file_pattern: str = "x_cookies_*.json"


class OpenBBWatchlist(BaseModel):
    """A named watchlist of tickers fetched from one OpenBB provider.

    Each watchlist produces one news.company() call per run, so group
    symbols by provider rather than creating one watchlist per symbol.
    """

    name: str
    symbols: List[str] = Field(default_factory=list)
    enabled: bool = True
    provider: str = "yfinance"
    fetch_limit: int = Field(default=20, gt=0)
    category: Optional[str] = None
    profile: ProfileRoute = None


class OpenBBConfig(BaseModel):
    """OpenBB Platform source configuration.

    Uses the installed `openbb` SDK to fetch news and filings for a set of
    tickers. The SDK is an optional dependency; if it is not installed the
    scraper reports a source failure while other sources can still run.

    Provider credentials (FMP, Benzinga, Polygon, Intrinio, Tiingo, etc.)
    are resolved by openbb from environment variables / its own user
    settings file, so Horizon does not need to pass them explicitly.
    """

    enabled: bool = True
    watchlists: List[OpenBBWatchlist] = Field(default_factory=list)
    fetch_filings: bool = False
    filings_provider: str = "sec"


class OSSInsightConfig(BaseModel):
    """Deprecated OSS Insight source configuration.

    OSS Insight shut down on 2026-12-04 and api.ossinsight.io now returns
    410 Gone. This model is kept only so existing configs containing a
    `sources.ossinsight` section still load; the section is ignored and a
    warning is printed when `enabled` is true.
    """

    enabled: bool = False
    period: str = "past_24_hours"  # past_24_hours, past_28_days
    languages: List[str] = Field(
        default_factory=lambda: ["All", "Python", "TypeScript"]
    )
    keywords: List[str] = Field(default_factory=list)
    min_stars: int = 5
    max_items: int = 30
    category: Optional[str] = None
    profile: ProfileRoute = None


class GDELTConfig(BaseModel):
    """GDELT 2.0 DOC API source configuration.

    Queries the key-less GDELT DOC API
    (https://api.gdeltproject.org/api/v2/doc/doc) for recent news articles
    matching a search query and emits them as ContentItems. No API key is
    required. The DOC API caps results at 250 records per request, so keep
    `max_records` modest.
    """

    enabled: bool = False
    query: str = "artificial intelligence"
    mode: str = "ArtList"
    max_records: int = 75  # GDELT DOC API caps at 250; keep modest
    timespan: Optional[str] = None  # e.g. "24h"; overrides since-derived window
    language: Optional[str] = None  # sourcelang filter, e.g. "english"; None = no filter
    country: Optional[str] = None  # sourcecountry filter; None = no filter
    category: Optional[str] = None  # Horizon category label for downstream grouping
    profile: ProfileRoute = None


class GoogleNewsConfig(BaseModel):
    """Google News RSS search source configuration.

    Builds Google News RSS search URLs
    (https://news.google.com/rss/search) for a query and parses the
    resulting feed via feedparser. No API key is required.
    """

    enabled: bool = False
    query: str = "artificial intelligence"
    language: str = "en"  # hl
    country: str = "US"  # gl
    ceid: Optional[str] = None  # when None scraper derives it as "{country}:{language}"
    max_results: int = 100  # cap ~100
    category: Optional[str] = None
    profile: ProfileRoute = None


class SourcesConfig(BaseModel):
    """All sources configuration."""

    github: List[GitHubSourceConfig] = Field(default_factory=list)
    hackernews: HackerNewsConfig = Field(default_factory=HackerNewsConfig)
    rss: List[RSSSourceConfig] = Field(default_factory=list)
    reddit: RedditConfig = Field(default_factory=RedditConfig)
    zhihu: List[ZhihuSourceConfig] = Field(default_factory=list)
    telegram: TelegramConfig = Field(default_factory=TelegramConfig)
    twitter: Optional[TwitterConfig] = None
    bluesky: BlueskyConfig = Field(default_factory=BlueskyConfig)
    mastodon: MastodonConfig = Field(default_factory=MastodonConfig)
    openbb: Optional[OpenBBConfig] = None
    ossinsight: OSSInsightConfig = Field(default_factory=OSSInsightConfig)
    gdelt: Optional[GDELTConfig] = None
    google_news: Optional[GoogleNewsConfig] = None

    def for_profile(self, profile: str, *, include_unrouted: bool = False) -> "SourcesConfig":
        """Restrict collection targets, keeping candidate lists intact for classification."""
        def matches(route: ProfileRoute) -> bool:
            key = profile_route_key(route)
            if isinstance(key, tuple):
                return profile in key
            return key == profile or (include_unrouted and key == "auto")

        selected = self.model_copy(deep=True)
        for definition in SOURCE_REGISTRY.values():
            source = getattr(selected, definition.config_field)
            if definition.config_is_list:
                source[:] = [target for target in source if matches(target.profile)]
            elif source is None or not source.enabled:
                continue
            elif not definition.item_fields or isinstance(source, TwitterConfig):
                # Twitter users and keywords are strings, routed by the whole section.
                source.enabled = matches(source.profile)
            else:
                # Bluesky allows individual targets to override the section's route.
                default = getattr(source, "profile", None)
                for field in definition.item_fields:
                    targets = getattr(source, field)
                    targets[:] = [
                        target for target in targets
                        if matches(target.profile if target.profile is not None else default)
                    ]
        return selected

    def enabled_target_counts(self) -> dict[str, int]:
        """Count configured targets, not empty source sections or fetched stories."""
        counts = {}
        for name, definition in SOURCE_REGISTRY.items():
            source = getattr(self, definition.config_field)
            if definition.config_is_list:
                count = sum(item.enabled for item in source)
            elif source is None or not source.enabled:
                continue
            elif isinstance(source, TwitterConfig):
                count = sum(bool(value.strip()) for value in (*source.users, *source.keywords))
            elif isinstance(source, OpenBBConfig):
                count = sum(w.enabled and bool(w.symbols) for w in source.watchlists)
            elif isinstance(source, (GDELTConfig, GoogleNewsConfig)):
                count = int(bool(source.query.strip()))
            elif definition.item_fields:
                count = sum(
                    item.enabled for field in definition.item_fields for item in getattr(source, field)
                )
            else:
                count = 1
            if count:
                counts[name] = count
        return counts


class WebhookConfig(BaseModel):
    """Webhook notification configuration."""

    url_env: Optional[str] = (
        None  # Environment variable name containing the webhook URL
    )
    request_body: Optional[Union[str, dict, list]] = (
        None  # POST body: real JSON object or string with #{key} placeholders; if empty, will use GET
    )
    headers: Optional[str] = None  # Custom headers, "Key: Value" per line
    delivery: Literal["summary", "summary_and_items"] = "summary"
    overview_position: Literal["first", "last"] = "first"
    platform: Literal["generic", "feishu", "lark", "dingtalk", "slack", "discord", "wecom"] = "generic"
    layout: Literal["markdown", "collapsible"] = "markdown"
    fallback_layout: Literal["markdown", "collapsible"] = (
        "markdown"  # Layout to use when the requested layout is unsupported
    )
    languages: Optional[List[str]] = (
        None  # Optional language filter for webhook delivery; defaults to all AI languages
    )
    published_url: Optional[str] = (
        None  # Optional published digest URL template; #{date}, #{language} placeholders
    )
    enabled: bool = False


class WeChatConfig(BaseModel):
    """Optional iLink delivery; credentials live in the data directory's session file."""

    enabled: bool = False
    languages: Optional[List[str]] = None
    chunk_size: int = Field(default=4000, gt=0, le=4000)


class EmailConfig(BaseModel):
    """Email configuration for updates/subscriptions."""

    imap_server: str = ""
    imap_port: int = 993
    imap_enabled: bool = True
    smtp_server: str = ""
    smtp_port: int = 465
    smtp_username: Optional[str] = None
    email_address: str = ""
    password_env: str = "EMAIL_PASSWORD"
    sender_name: str = "Horizon Daily"
    subscribe_keyword: str = "SUBSCRIBE"
    unsubscribe_keyword: str = "UNSUBSCRIBE"
    enabled: bool = False

    @model_validator(mode="after")
    def validate_enabled_settings(self) -> "EmailConfig":
        if not self.enabled:
            return self

        required = ["smtp_server", "email_address"]
        if self.imap_enabled:
            required.append("imap_server")
        missing = [field for field in required if not getattr(self, field).strip()]
        if missing:
            raise ValueError(f"Required when email is enabled: {', '.join(missing)}")
        return self


class CategoryGroupConfig(BaseModel):
    """A quota group containing one or more source categories."""

    name: Optional[str] = None
    limit: int = Field(gt=0)
    categories: List[str] = Field(min_length=1)


_FILTER_DOMAIN_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_FilterTerm = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ContentFilterConfig(BaseModel):
    """Deterministic exclusions applied before scoring."""

    model_config = ConfigDict(extra="forbid")

    exclude_keywords: list[_FilterTerm] = Field(default_factory=list)
    exclude_domains: list[_FilterTerm] = Field(default_factory=list)
    exclude_authors: list[_FilterTerm] = Field(default_factory=list)

    @field_validator("exclude_domains")
    @classmethod
    def normalize_domains(cls, values: list[str]) -> list[str]:
        domains = []
        for value in values:
            host = filter_domain(value)
            if not host or len(host) > 253 or not all(
                _FILTER_DOMAIN_LABEL.fullmatch(part) for part in host.split(".")
            ):
                raise ValueError(f"invalid domain: {value!r}")
            domains.append(host)
        return domains


class ProfileSettingsConfig(BaseModel):
    """User preferences applied to a processing profile at runtime."""

    model_config = ConfigDict(extra="forbid")

    threshold: Optional[float] = Field(default=None, ge=0, le=10)
    topic_dedup: bool = True
    filters: ContentFilterConfig | None = None


class ProcessingConfig(BaseModel):
    """Profile discovery and fallback settings."""

    model_config = ConfigDict(extra="forbid")

    profiles_dir: str = "profiles"
    default_profile: str = "tech-news"
    profile_settings: Dict[str, ProfileSettingsConfig] = Field(default_factory=dict)


class DisplayConfig(BaseModel):
    """Controls terminal output presentation."""

    model_config = ConfigDict(extra="forbid")

    icon_style: Literal["emoji", "nerd", "ascii"] = "emoji"


class CollectionConfig(BaseModel):
    """Controls which source items are fetched and muted before scoring."""

    model_config = ConfigDict(extra="forbid")

    # Positivity is collection_hours(), applied once before a run. This field
    # stores the configured number and does not check it again.
    time_window_hours: int = 24
    filters: ContentFilterConfig = Field(default_factory=ContentFilterConfig)

    @field_validator("time_window_hours", mode="before")
    @classmethod
    def reject_boolean_time_window(cls, value: Any) -> Any:
        # Pydantic's lax int conversion accepts bool as 0/1, so reject it before
        # collection_hours() can only see the coerced integer.
        if isinstance(value, bool):
            raise ValueError("time_window_hours must be an integer, not a boolean")
        return value


class DigestConfig(BaseModel):
    """Controls grouping and limits in the final digest."""

    model_config = ConfigDict(extra="forbid")

    max_items: Optional[int] = Field(default=None, gt=0)
    category_groups: Dict[str, CategoryGroupConfig] = Field(default_factory=dict)
    group_by: Literal["category", "profile"] = "category"
    default_group: str = "other"
    default_group_limit: Optional[int] = Field(default=None, gt=0)
    profile_order: List[str] = Field(default_factory=list)

    @field_validator("profile_order")
    @classmethod
    def validate_profile_order(cls, value: List[str]) -> List[str]:
        if any(not profile_id.strip() for profile_id in value):
            raise ValueError("digest.profile_order entries must be non-empty strings")
        if len(value) != len(set(value)):
            raise ValueError("digest.profile_order entries must be unique")
        return value


class Config(BaseModel):
    """Main configuration model."""

    model_config = ConfigDict(extra="forbid")

    ai: AIConfig | AIModelList

    sources: SourcesConfig
    collection: CollectionConfig = Field(default_factory=CollectionConfig)
    digest: DigestConfig = Field(default_factory=DigestConfig)
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    display: DisplayConfig = Field(default_factory=DisplayConfig)
    extractors: Dict[str, ExtractorConfig] = Field(default_factory=dict)
    email: Optional[EmailConfig] = None
    webhook: Optional[WebhookConfig] = None
    wechat: Optional[WeChatConfig] = None

    @field_validator("ai", mode="before")
    @classmethod
    def parse_ai(cls, value: Any) -> Any:
        # Do not let the permissive legacy parser silently discard a model list.
        if isinstance(value, dict):
            schema = AIModelList if "models" in value else AIConfig
            return schema.model_validate(value)
        return value
