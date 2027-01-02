"""AI client abstraction supporting multiple providers."""

import asyncio
import logging
import re
import sys
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import httpx
from tenacity import retry, retry_if_exception_type, retry_if_not_exception_type, stop_after_attempt, wait_exponential

from ..common.environment import getenv
from ..models import AIConfig, AIModelList, AIProvider, AI_PROVIDER_DEFAULTS
from .tokens import record_usage
from .errors import AIProviderUnavailableError

if TYPE_CHECKING:
    from openai import AsyncOpenAI

logger = logging.getLogger(__name__)


_GEMINI_TIMEOUT_SECONDS = 600
_ENV_VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SECRET_PREFIXES = (
    "sk-",
    "sk_",
    "AIza",
    "xai-",
    "gsk_",
    "hf_",
)
_DEFAULT_API_KEY_ENVS = {
    AIProvider.ANTHROPIC: "ANTHROPIC_API_KEY",
    AIProvider.OPENAI: "OPENAI_API_KEY",
    AIProvider.AZURE: "AZURE_OPENAI_API_KEY",
    AIProvider.ALI: "DASHSCOPE_API_KEY",
    AIProvider.GEMINI: "GOOGLE_API_KEY",
    AIProvider.DOUBAO: "DOUBAO_API_KEY",
    AIProvider.MINIMAX: "MINIMAX_API_KEY",
    AIProvider.DEEPSEEK: "DEEPSEEK_API_KEY",
    AIProvider.ATLASCLOUD: "ATLASCLOUD_API_KEY",
}


def _resolve_api_key(config: AIConfig, *, fallback: Optional[str] = None) -> str:
    api_key = getenv(config.api_key_env)
    if api_key:
        return api_key
    if fallback is not None:
        return fallback
    raise ValueError(_missing_api_key_message(config))


def _missing_api_key_message(config: AIConfig) -> str:
    expected_env = _DEFAULT_API_KEY_ENVS.get(config.provider)
    if expected_env:
        setup_hint = (
            f"Set {expected_env}=your_api_key in .env or your shell, then set "
            f'ai.api_key_env to "{expected_env}" in data/config.json.'
        )
    else:
        setup_hint = (
            "Set the provider API key in .env or your shell, then set "
            "ai.api_key_env to that environment variable name in data/config.json."
        )

    if _looks_like_api_key_value(config.api_key_env):
        return (
            "Missing API key: ai.api_key_env must be an environment variable "
            f"name, not the API key value. {setup_hint}"
        )

    return (
        "Missing API key environment variable configured by ai.api_key_env. "
        "ai.api_key_env should contain the environment variable name, not the "
        f"key value. {setup_hint}"
    )


def _looks_like_api_key_value(value: str) -> bool:
    if value.startswith(_SECRET_PREFIXES):
        return True
    return not bool(_ENV_VAR_RE.fullmatch(value))


def _normalize_ollama_base_url(base_url: str) -> str:
    normalized = base_url.strip().rstrip("/")
    if "://" not in normalized:
        normalized = f"http://{normalized}"
    if normalized.endswith("/v1"):
        return normalized
    return f"{normalized}/v1"


_PARAMETER = r"\b(temperature|max_tokens|max_completion_tokens)\b"
# Match the rejected name, not a suggested replacement or a value in another clause.
_REJECTION_PATTERNS = (
    rf"\b(?:unsupported|unknown parameter|not support)\b(?: parameter)?[:\s]+{_PARAMETER}",
    rf"{_PARAMETER}(?: parameter)?[:\s]+(?:is\s+)?(?:unsupported|not supported|deprecated)\b",
    (r"\b(temperature)[:\s]+(?:may only be set to 1\b|only 1 is allowed|"
     r"only the default|extra inputs are not permitted)"),
    r"\b(temperature) does not support [\d.]+(?: with this model)?\.\s*only the default\b",
)


def _rejected_parameter(exc: Exception) -> str | None:
    """Prefer SDK error fields. A mention elsewhere in the message isn't a rejection."""
    body = getattr(exc, "body", None)
    detail = body.get("error", body) if isinstance(body, dict) else {}
    if not isinstance(detail, dict):
        detail = {}
    param = detail.get("param") or getattr(exc, "param", None)
    code = detail.get("code") or getattr(exc, "code", None)
    if param and code in ("unsupported_parameter", "unknown_parameter"):
        return param if isinstance(param, str) else None
    # An invalid value alone does not justify switching parameter names or
    # permanently omitting temperature. Allow explicit default-only diagnostics.
    if code == "unsupported_value" and param != "temperature":
        return None

    message = detail.get("message") or str(exc)
    if not isinstance(message, str):
        return None
    message = re.sub(r"""['"`]""", "", message.lower())
    names = {name for pattern in _REJECTION_PATTERNS for name in re.findall(pattern, message)}
    if len(names) != 1:
        return None
    name = names.pop()
    return name if not param or param == name else None


def _chat_extra_body(extra_body: dict, include_temperature: bool, use_max_completion_tokens: bool) -> dict:
    """Preserve overrides without reintroducing rejected request parameters."""
    body = dict(extra_body)
    if not include_temperature:
        body.pop("temperature", None)
    token_param = "max_completion_tokens" if use_max_completion_tokens else "max_tokens"
    other_token_param = "max_tokens" if use_max_completion_tokens else "max_completion_tokens"
    if other_token_param in body:
        body.setdefault(token_param, body.pop(other_token_param))
    return body


def _warn_if_cut_off(stop_reason: Any, model: str, max_tokens: int) -> None:
    # OpenAI, Anthropic and Gemini each use their own name for this.
    if stop_reason in ("length", "max_tokens", "MAX_TOKENS"):
        logger.warning(
            "Response from %s was truncated at %d tokens. Consider increasing ai.max_tokens.",
            model, max_tokens,
        )


def _chat_response_text(response: Any, model: str, max_tokens: int) -> str:
    if not response.choices:
        return ""
    choice = response.choices[0]
    _warn_if_cut_off(getattr(choice, "finish_reason", None), model, max_tokens)
    return choice.message.content or ""


class AIClient(ABC):
    """Abstract base class for AI clients."""

    @abstractmethod
    async def complete(
        self,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Generate completion from AI model.

        Args:
            system: System prompt
            user: User prompt
            temperature: Optional sampling temperature override
            max_tokens: Optional maximum tokens override

        Returns:
            str: Generated completion text
        """
        pass


@retry(
    retry=retry_if_exception_type(Exception) & retry_if_not_exception_type(AIProviderUnavailableError),
    stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10), reraise=True,
)
async def complete_with_retry(client: AIClient, **kwargs: Any) -> str:
    """Retry only this completion, not classification, tool calls or earlier prompts."""
    return await client.complete(**kwargs)


class AnthropicClient(AIClient):
    """Client for Anthropic-compatible models."""

    def __init__(self, config: AIConfig):
        """Initialize Anthropic client.

        Args:
            config: AI configuration
        """
        self.config = config

        api_key = _resolve_api_key(config)

        kwargs = {"api_key": api_key, "timeout": httpx.Timeout(600.0, connect=10.0)}
        if config.base_url:
            kwargs["base_url"] = config.base_url

        from anthropic import AsyncAnthropic

        self.client = AsyncAnthropic(**kwargs)
        self.model = config.model
        self.temperature = config.temperature
        self.max_tokens = config.max_tokens
        self._supports_temperature = True

    async def complete(
        self,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Generate completion using Claude.

        Args:
            system: System prompt
            user: User prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate

        Returns:
            str: Generated text
        """
        temperature = self.temperature if temperature is None else temperature
        max_tokens = self.max_tokens if max_tokens is None else max_tokens

        from anthropic import BadRequestError

        # SDK 1.x removed the temperature keyword; extra_body also works with
        # older SDKs and Anthropic-compatible endpoints that still support it.
        extra_body = {"temperature": temperature, **(self.config.extra_body or {})}
        if not self._supports_temperature:
            extra_body.pop("temperature", None)
        request_kwargs = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "extra_body": extra_body,
        }
        try:
            message = await self.client.messages.create(**request_kwargs)
        except BadRequestError as exc:
            if "temperature" not in extra_body or _rejected_parameter(exc) != "temperature":
                raise
            extra_body.pop("temperature")
            message = await self.client.messages.create(**request_kwargs)
            self._supports_temperature = False
        _warn_if_cut_off(getattr(message, "stop_reason", None), self.model, max_tokens)
        usage = getattr(message, "usage", None)
        if usage is not None:
            record_usage(
                self.config.provider.value,
                input_tokens=getattr(usage, "input_tokens", 0),
                output_tokens=getattr(usage, "output_tokens", 0),
            )
        # Thinking blocks (e.g. enabled via ai.extra_body) precede the answer text.
        return "".join(block.text for block in message.content if block.type == "text")


class _OpenAIChatClient(AIClient):
    """Shared chat protocol; each adapter supplies its own SDK connection."""

    # Providers that don't support response_format
    _NO_RESPONSE_FORMAT = {"minimax"}

    # Providers that need temperature clamped to (0, 1]
    _TEMP_CLAMP = {"minimax"}

    # Newer reasoning-series / GPT-5 family models reject legacy `max_tokens`
    # and require `max_completion_tokens` instead.
    _MODELS_REQUIRING_MAX_COMPLETION_TOKENS = ("o1", "o3", "o4", "gpt-5")

    def __init__(self, config: AIConfig, client: "AsyncOpenAI"):
        self.config = config
        self.client = client
        self.model = config.model
        self.temperature = config.temperature
        self.max_tokens = config.max_tokens
        self.provider = config.provider.value
        # Some newer models (e.g. Claude Opus 4.7 on Bedrock Converse) reject
        # `temperature`. We learn this on first 400 and stop sending it.
        self._supports_temperature = True
        self._use_max_completion_tokens = config.model.startswith(
            self._MODELS_REQUIRING_MAX_COMPLETION_TOKENS
        )

    async def complete(
        self,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Generate completion using OpenAI-compatible API.

        Args:
            system: System prompt
            user: User prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate

        Returns:
            str: Generated text
        """
        temperature = self.temperature if temperature is None else temperature
        max_tokens = self.max_tokens if max_tokens is None else max_tokens

        from openai import APIStatusError

        # Clamp temperature for providers that require it
        if self.provider in self._TEMP_CLAMP and temperature <= 0:
            temperature = 0.01

        # Deployment aliases can hide both requirements; learn each at most once.
        include_temperature = self._supports_temperature
        use_max_completion_tokens = self._use_max_completion_tokens
        retried_tokens = False
        while True:
            try:
                response = await self._do_request(
                    system=system,
                    user=user,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    include_temperature=include_temperature,
                    use_max_completion_tokens=use_max_completion_tokens,
                )
                break
            except APIStatusError as exc:
                if exc.status_code not in (400, 422):
                    raise
                rejected = _rejected_parameter(exc)
                if include_temperature and rejected == "temperature":
                    include_temperature = False
                    continue
                sent = "max_completion_tokens" if use_max_completion_tokens else "max_tokens"
                if retried_tokens or rejected != sent:
                    raise
                use_max_completion_tokens = not use_max_completion_tokens
                retried_tokens = True
        # Only cache adjustments confirmed by a successful request.
        if not include_temperature:
            self._supports_temperature = False
        if retried_tokens:
            self._use_max_completion_tokens = use_max_completion_tokens
        usage = getattr(response, "usage", None)
        if usage is not None:
            record_usage(
                "openai" if self.config.provider == AIProvider.AZURE else self.provider,
                input_tokens=getattr(usage, "prompt_tokens", 0),
                output_tokens=getattr(usage, "completion_tokens", 0),
            )
        return _chat_response_text(response, self.model, max_tokens)

    async def _do_request(
        self,
        *,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
        include_temperature: bool,
        use_max_completion_tokens: bool,
    ):
        request_kwargs = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        token_param = "max_completion_tokens" if use_max_completion_tokens else "max_tokens"
        request_kwargs[token_param] = max_tokens
        if include_temperature:
            request_kwargs["temperature"] = temperature
        if self.provider not in self._NO_RESPONSE_FORMAT:
            request_kwargs["response_format"] = {"type": "json_object"}
        if self.config.extra_body:
            request_kwargs["extra_body"] = _chat_extra_body(
                self.config.extra_body, include_temperature, use_max_completion_tokens,
            )
        return await self.client.chat.completions.create(**request_kwargs)


class OpenAIClient(_OpenAIChatClient):
    """Client for OpenAI-compatible APIs."""

    _BASE_URL_ENVS = {
        "ollama": (
            "HORIZON_OLLAMA_BASE_URL",
            "OLLAMA_BASE_URL",
            "OLLAMA_HOST",
        ),
    }

    def __init__(self, config: AIConfig):
        from openai import AsyncOpenAI

        fallback = "no_key" if config.provider == AIProvider.OLLAMA else None
        kwargs = {"api_key": _resolve_api_key(config, fallback=fallback)}
        base_url = self._resolve_base_url(config)
        if base_url:
            kwargs["base_url"] = base_url
        super().__init__(config, AsyncOpenAI(**kwargs))

    @classmethod
    def _resolve_base_url(cls, config: AIConfig) -> Optional[str]:
        base_url = (config.base_url or "").strip()
        if not base_url:
            for env_name in cls._BASE_URL_ENVS.get(config.provider.value, ()):
                base_url = getenv(env_name, "").strip()
                if base_url:
                    break
        if not base_url:
            base_url = AI_PROVIDER_DEFAULTS.get(config.provider, {}).get("base_url") or ""

        if config.provider == AIProvider.OLLAMA and base_url:
            return _normalize_ollama_base_url(base_url)
        return base_url or None


class AzureOpenAIClient(_OpenAIChatClient):
    """Client for Azure OpenAI deployments.

    Uses the native AsyncAzureOpenAI client, which requires the deployment
    name (passed as `model`), azure_endpoint (resource base URL), and
    api_version. The deployment path is assembled internally by the SDK.
    """

    def __init__(self, config: AIConfig):
        api_key = _resolve_api_key(config)
        if not config.azure_endpoint_env:
            raise ValueError("azure_endpoint_env is required for azure provider")
        azure_endpoint = getenv(config.azure_endpoint_env)
        if not azure_endpoint:
            raise ValueError(f"Missing Azure endpoint: {config.azure_endpoint_env}")
        if not config.api_version:
            raise ValueError("api_version is required for azure provider")

        from openai import AsyncAzureOpenAI

        client = AsyncAzureOpenAI(
            api_key=api_key,
            azure_endpoint=azure_endpoint,
            api_version=config.api_version,
        )
        super().__init__(config, client)


class GeminiClient(AIClient):
    """Client for Google Gemini models."""

    def __init__(self, config: AIConfig):
        """Initialize Gemini client.

        Args:
            config: AI configuration
        """
        # Load the Gemini SDK only when it is used: it is slow to import and needs much memory.
        from google import genai
        from google.genai import types

        self.config = config
        if config.extra_body:
            raise ValueError("ai.extra_body is not supported for the gemini provider")

        api_key = _resolve_api_key(config)

        base_url = (config.base_url or "").strip() or None
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(base_url=base_url))
        self.model = config.model
        self.temperature = config.temperature
        self.max_tokens = config.max_tokens

    async def complete(
        self,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Generate completion using Gemini.

        Args:
            system: System prompt
            user: User prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate

        Returns:
            str: Generated text
        """
        temperature = self.temperature if temperature is None else temperature
        max_tokens = self.max_tokens if max_tokens is None else max_tokens

        from google.genai import types

        request = self.client.aio.models.generate_content(
            model=self.model,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=temperature,
                max_output_tokens=max_tokens,
                response_mime_type="application/json"
            )
        )
        try:
            response = await asyncio.wait_for(request, _GEMINI_TIMEOUT_SECONDS)
        except TimeoutError:
            raise httpx.ReadTimeout(f"Gemini did not answer within {_GEMINI_TIMEOUT_SECONDS} seconds") from None
        usage = getattr(response, "usage_metadata", None)
        candidates = getattr(response, "candidates", None)
        if candidates:
            _warn_if_cut_off(candidates[0].finish_reason, self.model, max_tokens)
        if usage is not None:
            total = getattr(usage, "total_token_count", 0) or 0
            prompt = getattr(usage, "prompt_token_count", 0) or 0
            completion = max(0, total - prompt)
            record_usage("gemini", input_tokens=prompt, output_tokens=completion)
        return response.text or ""


class LiteLLMClient(AIClient):
    """Client for any model LiteLLM can reach.

    The model string picks the upstream: ``anthropic/claude-sonnet-4-5``,
    ``bedrock/<model id>``, ``vertex_ai/gemini-2.5-flash``,
    ``ollama/llama3.1`` and so on, each in that provider's native API. With
    ``base_url`` set, requests go through a LiteLLM proxy instead and ``model``
    is one of the proxy's model names.
    """

    _PROXY_PREFIX = "litellm_proxy/"

    def __init__(self, config: AIConfig):
        """Initialize LiteLLM client.

        Args:
            config: AI configuration
        """
        try:
            import litellm
        except ImportError as exc:
            raise ValueError(
                "The litellm provider needs the litellm package: "
                "uv sync --extra litellm (or pip install 'litellm>=1.97.0,<1.106.0')"
            ) from exc

        self._litellm = litellm
        self.config = config
        # The key is optional: without one LiteLLM reads the upstream's own
        # environment variables (ANTHROPIC_API_KEY, AWS_*, GOOGLE_APPLICATION_CREDENTIALS, ...).
        self.api_key = getenv(config.api_key_env) if config.api_key_env else None
        self.api_base = (config.base_url or "").strip().rstrip("/") or None
        model = config.model
        # Behind a proxy the model is the proxy's own name; an unprefixed name
        # such as "gemini-2.5-flash" would otherwise be sent in that vendor's
        # format instead of the proxy's OpenAI-compatible one.
        if self.api_base and not model.startswith(self._PROXY_PREFIX):
            model = self._PROXY_PREFIX + model
        self.model = model
        self.temperature = config.temperature
        self.max_tokens = config.max_tokens
        self._supports_temperature = True

    async def complete(
        self,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Generate completion through LiteLLM.

        Args:
            system: System prompt
            user: User prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate

        Returns:
            str: Generated text
        """
        temperature = self.temperature if temperature is None else temperature
        max_tokens = self.max_tokens if max_tokens is None else max_tokens

        try:
            response = await self._do_request(system, user, temperature, max_tokens)
        except self._litellm.BadRequestError as exc:
            # drop_params covers models LiteLLM knows; a proxy alias can still
            # hide a model that rejects temperature, so learn it once.
            if not self._supports_temperature or _rejected_parameter(exc) != "temperature":
                raise
            response = await self._do_request(system, user, temperature, max_tokens, include_temperature=False)
            self._supports_temperature = False

        usage = getattr(response, "usage", None)
        if usage is not None:
            record_usage(
                self.config.provider.value,
                input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                output_tokens=getattr(usage, "completion_tokens", 0) or 0,
            )
        return _chat_response_text(response, self.model, max_tokens)

    async def _do_request(
        self, system: str, user: str, temperature: float, max_tokens: int, *, include_temperature: bool = True
    ):
        include_temperature = include_temperature and self._supports_temperature
        request_kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            # LiteLLM maps this to each provider's token limit parameter
            # (max_completion_tokens for reasoning models, max_output_tokens, ...).
            "max_tokens": max_tokens,
            # Translated per provider (e.g. a JSON tool call on Anthropic), and
            # dropped with drop_params where a model has no JSON mode.
            "response_format": {"type": "json_object"},
            # Upstreams reject OpenAI params they don't support (temperature on
            # reasoning models, response_format on some); drop them instead.
            "drop_params": True,
        }
        if include_temperature:
            request_kwargs["temperature"] = temperature
        if self.api_key:
            request_kwargs["api_key"] = self.api_key
        if self.api_base:
            request_kwargs["api_base"] = self.api_base
        if self.config.extra_body:
            request_kwargs.update(
                _chat_extra_body(self.config.extra_body, include_temperature, False)
            )
        return await self._litellm.acompletion(**request_kwargs)


def _uses_anthropic_compatible_api(config: AIConfig) -> bool:
    """Return whether MiniMax is configured for its Anthropic-compatible API."""
    base_url = (config.base_url or "").rstrip("/")
    return config.provider == AIProvider.MINIMAX and base_url.endswith("/anthropic")


def _create_single_client(config: AIConfig) -> AIClient:
    """Create a single AI client instance."""
    if config.provider == AIProvider.OPENAI_CHATGPT:
        from .chatgpt import ChatGPTClient
        return ChatGPTClient(config)
    if (
        config.provider == AIProvider.ANTHROPIC
        or _uses_anthropic_compatible_api(config)
    ):
        return AnthropicClient(config)
    elif config.provider == AIProvider.AZURE:
        return AzureOpenAIClient(config)
    elif config.provider == AIProvider.GEMINI:
        return GeminiClient(config)
    elif config.provider == AIProvider.LITELLM:
        return LiteLLMClient(config)
    elif config.provider in {
        AIProvider.OPENAI,
        AIProvider.ALI,
        AIProvider.DOUBAO,
        AIProvider.MINIMAX,
        AIProvider.DEEPSEEK,
        AIProvider.ATLASCLOUD,
        AIProvider.OLLAMA,
    }:
        return OpenAIClient(config)
    else:
        raise ValueError(f"Unsupported AI provider: {config.provider}")


class ChainedAIClient(AIClient):
    """Chain multiple AI clients with automatic fallback.

    When a provider fails with a retryable error (rate limit, auth, billing
    or quota, server error, or empty response), automatically falls back to
    the next provider in the chain.

    Clients are created lazily so that missing API keys for downstream
    providers do not block startup when the primary provider works.
    """

    def __init__(
        self,
        configs: List[AIConfig],
        clients: Optional[List[AIClient]] = None,
        client_factory: Optional[Any] = None,
    ):
        self.configs = configs
        self._client_factory = client_factory or _create_single_client
        self._client_cache: Dict[int, AIClient] = {}
        # Allow tests to inject pre-built clients directly
        if clients is not None:
            for idx, client in enumerate(clients):
                self._client_cache[idx] = client

    def _get_client(self, index: int) -> AIClient:
        if index not in self._client_cache:
            self._client_cache[index] = self._client_factory(self.configs[index])
        return self._client_cache[index]

    async def complete(
        self,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        last_error: Optional[Exception] = None
        for i in range(len(self.configs)):
            try:
                client = self._get_client(i)
                result = await client.complete(system, user, temperature, max_tokens)
                if not result or not result.strip():
                    raise ValueError("Empty response from provider")
                return result
            except Exception as exc:
                if not self._should_fallback(exc):
                    raise
                last_error = exc
                if i < len(self.configs) - 1:
                    logger.warning(
                        "Provider %s failed (%s), falling back to %s...",
                        self.configs[i].provider.value,
                        safe_error_detail(exc),
                        self.configs[i + 1].provider.value,
                    )
        raise RuntimeError(
            f"All providers failed. Last error: {safe_error_detail(last_error)}"
        )

    @staticmethod
    def _should_fallback(exc: Exception) -> bool:
        """Determine if an error warrants fallback to the next provider."""
        if isinstance(exc, AIProviderUnavailableError):
            return False
        # Check only loaded SDKs: handling one provider's error must not load the others.
        aiohttp = sys.modules.get("aiohttp")
        if isinstance(exc, getattr(aiohttp, "ClientError", ())):
            return isinstance(exc, getattr(aiohttp, "ClientConnectionError", ()))
        if isinstance(exc, httpx.RequestError):
            return True
        if any(
            isinstance(exc, getattr(sys.modules.get(sdk), "APIConnectionError", ()))
            for sdk in ("openai", "anthropic")
        ):
            return True
        # OpenAI, Anthropic and LiteLLM errors have status_code; google-genai has code.
        status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        if isinstance(status, int) and 100 <= status <= 599:
            return status in {401, 402, 403, 429} or status >= 500
        # No HTTP status, so go by the error text.
        msg = str(exc).lower()
        if re.search(r"\b429\b", msg) or "rate limit" in msg:
            return True
        if re.search(r"\b401\b", msg) or re.search(r"\b403\b", msg) or "quota" in msg or "exceeded" in msg:
            return True
        if re.search(r"\b502\b", msg) or re.search(r"\b503\b", msg) or "service unavailable" in msg:
            return True
        if "empty response" in msg:
            return True
        return False


def safe_error_detail(exc: Optional[Exception]) -> str:
    """Keep provider diagnostics without copying raw exception text."""
    if exc is None:
        return "unknown error"
    status = getattr(exc, "status_code", None)
    if not (isinstance(status, int) and 100 <= status <= 599):
        code = getattr(exc, "code", None)
        status = code if isinstance(code, int) and 100 <= code <= 599 else None
    detail = type(exc).__name__
    if status is not None:
        return f"{detail} HTTP {status}"
    if str(exc) == "Empty response from provider":
        return "Empty response from provider"
    return detail


def _create_chained_client(config: AIConfig) -> ChainedAIClient:
    """Build a ChainedAIClient from a comma-separated provider chain."""
    provider_chain = config.provider_chain or ""
    provider_names = [p.strip() for p in provider_chain.split(",") if p.strip()]
    if not provider_names:
        raise ValueError("provider_chain is empty")

    chain_configs: List[AIConfig] = []
    for name in provider_names:
        try:
            provider = AIProvider(name)
        except ValueError:
            raise ValueError(f"Unsupported AI provider in chain: {name}")

        defaults = AI_PROVIDER_DEFAULTS.get(provider, {})
        base_url = config.base_url if provider == config.provider else defaults.get("base_url")
        cfg = AIConfig(
            provider=provider,
            model=(
                config.model
                if provider == config.provider and provider in {AIProvider.MINIMAX, AIProvider.OPENAI_CHATGPT}
                else defaults.get("model", config.model)
            ),
            api_key_env=defaults.get("api_key_env", config.api_key_env),
            chatgpt_account=config.chatgpt_account if provider == AIProvider.OPENAI_CHATGPT else None,
            base_url=base_url,
            extra_body=config.extra_body if provider == config.provider else None,
            temperature=config.temperature,
            max_tokens=config.max_tokens,
            throttle_sec=config.throttle_sec,
            analysis_concurrency=config.analysis_concurrency,
            enrichment_concurrency=config.enrichment_concurrency,
            languages=config.languages,
            azure_endpoint_env=(
                config.azure_endpoint_env or defaults.get("azure_endpoint_env")
                if provider == AIProvider.AZURE
                else None
            ),
            api_version=(
                config.api_version or defaults.get("api_version")
                if provider == AIProvider.AZURE
                else None
            ),
        )
        chain_configs.append(cfg)

    return ChainedAIClient(chain_configs)


def create_ai_client(config: AIConfig | AIModelList) -> AIClient:
    """Factory function to create appropriate AI client.

    Args:
        config: AI configuration

    Returns:
        AIClient: Initialized AI client

    Raises:
        ValueError: If provider is not supported
    """
    if isinstance(config, AIModelList):
        configs = config.client_configs()
        if len(configs) > 1:
            return ChainedAIClient(configs)
        return _create_single_client(configs[0])
    if config.provider_chain:
        return _create_chained_client(config)
    return _create_single_client(config)
