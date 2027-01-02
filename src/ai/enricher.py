"""Profile-driven content enrichment."""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, TypeVar

from pydantic import BaseModel, ValidationError, field_validator
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TextColumn,
)
from tenacity import retry, retry_if_exception_type, retry_if_not_exception_type, stop_after_attempt, wait_exponential

from .client import AIClient
from .errors import AIProviderUnavailableError
from .localization import normalize_language
from .prompting.enrichment import (
    MAX_TOOL_REQUESTS,
    artifact_language_suffix,
    artifact_prompt,
    item_context,
    tool_planning_prompt,
    tool_results_text,
)
from .utils import gather_ai_tasks, parse_json_response
from ..models import ArtifactSource, ContentArtifact, ContentBlock, ContentItem
from ..processing.profiles import LoadedProfile, ProfileBlock, ProfileRegistry
from ..processing.tools import ToolRegistry, ToolResult

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

class ToolRequest(BaseModel):
    block_id: str
    tool: str
    arguments: dict[str, Any]
    purpose: str


class ToolPlan(BaseModel):
    tool_requests: list[ToolRequest]


class GeneratedArtifact(BaseModel):
    title: str
    blocks: list[ContentBlock]

    @field_validator("title")
    @classmethod
    def validate_non_empty_title(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value.strip()


@dataclass
class EnrichmentBatchResult:
    succeeded_ids: list[str] = field(default_factory=list)
    # One entry per input, even when several profiles share a source ID.
    failures: list[tuple[str, str]] = field(default_factory=list)
    partial: list[tuple[str, str]] = field(default_factory=list)

    @property
    def succeeded_count(self) -> int:
        return len(self.succeeded_ids)

    @property
    def failed_count(self) -> int:
        return len(self.failures)

    @property
    def partial_count(self) -> int:
        return len(self.partial)

    @property
    def failed_ids(self) -> list[str]:
        return [item_id for item_id, _ in self.failures]

    @property
    def status(self) -> str:
        if self.partial or (self.succeeded_ids and self.failures):
            return "partial_failure"
        return "failure" if self.failures else "success"


class ContentEnricher:
    """Generate localized block artifacts with profile-scoped tools."""

    def __init__(
        self,
        ai_client: AIClient,
        profiles: ProfileRegistry,
        languages: list[str],
        console: Optional[Console] = None,
        tools: Optional[ToolRegistry] = None,
        *,
        concurrency: int = 1,
    ):
        self.client = ai_client
        self.profiles = profiles
        self.languages = languages
        self.console = console or Console(stderr=True)
        self.tools = tools or ToolRegistry()
        self.concurrency = max(concurrency, 1)
        self._validate_profile_tools()

    def _validate_profile_tools(self) -> None:
        for profile_id in self.profiles.ids:
            profile = self.profiles.get(profile_id)
            for block in profile.definition.enrichment.blocks:
                unknown = set(block.tools) - self.tools.names
                if unknown:
                    raise ValueError(
                        f"Profile {profile_id} block {block.id} uses unknown tools: "
                        f"{', '.join(sorted(unknown))}"
                    )

    @retry(
        retry=retry_if_exception_type(Exception) & retry_if_not_exception_type(AIProviderUnavailableError),
        stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10), reraise=True,
    )
    async def _complete(self, **kwargs: Any) -> str:
        return await self.client.complete(**kwargs)

    async def _complete_model(
        self,
        model: type[ModelT],
        *,
        system: str,
        user: str,
        error_message: str,
        validator: Optional[Callable[[ModelT], None]] = None,
    ) -> ModelT:
        validation_error: Optional[Exception] = None
        for attempt in range(2):
            request: dict[str, Any] = {
                "system": system,
                "user": user,
                "temperature": 0,
            }
            response = await self._complete(**request)
            parsed = parse_json_response(response)
            try:
                if parsed is None:
                    required = ", ".join(name for name, field in model.model_fields.items() if field.is_required())
                    raise ValueError(f"Expected a complete JSON object with required fields: {required}")
                result = model.model_validate(parsed)
                if validator:
                    validator(result)
                return result
            except (ValidationError, ValueError) as exc:
                validation_error = exc
                user += (
                    "\n\nYour previous response did not satisfy the output contract. "
                    f"Validation error: {exc}. Return only a corrected JSON object."
                )
        raise ValueError(error_message) from validation_error

    async def enrich_batch(self, items: list[ContentItem]) -> EnrichmentBatchResult:
        semaphore = asyncio.Semaphore(self.concurrency)

        async def process(item: ContentItem, task_id: TaskID) -> str | None:
            async with semaphore:
                try:
                    await self._enrich_item(item)
                except AIProviderUnavailableError:
                    raise
                except Exception as exc:
                    logger.error("Error enriching item %s: %s", item.id, exc)
                    return f"{type(exc).__name__}: {exc}"
                finally:
                    progress.advance(task_id)
            return None

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            transient=True,
            console=self.console,
        ) as progress:
            task_id = progress.add_task("Enriching", total=len(items))
            outcomes = await gather_ai_tasks([process(item, task_id) for item in items])

        result = EnrichmentBatchResult()
        for item, error in zip(items, outcomes, strict=True):
            if error is None:
                result.succeeded_ids.append(item.id)
            elif item.processing and any(lang in item.processing.artifacts for lang in self.languages):
                result.partial.append((item.id, error))
            else:
                result.failures.append((item.id, error))
        return result

    async def _enrich_item(self, item: ContentItem) -> None:
        if item.processing:
            for language in self.languages:
                item.processing.artifacts.pop(language, None)
        if not item.processing or not item.processing.analysis:
            raise ValueError("Item must be analyzed before enrichment")
        profile = self.profiles.get(item.processing.classification.profile)
        context = item_context(item, profile, include_content=True)
        tool_results = await self._plan_and_execute_tools(item, profile, context)
        sources = self._sources_from_tool_results(tool_results)

        # Keep the article and evidence in the user message. Only the suffix
        # changes across languages, so providers can reuse the entire prefix.
        system = artifact_prompt(profile)
        prefix = context + "\n\n# Tool results\n\n" + tool_results_text(tool_results)

        def validate(generated: GeneratedArtifact) -> None:
            self._expand_request_source_refs(generated.blocks, tool_results)
            self._validate_blocks(generated.blocks, profile, tool_results)

        errors = {}
        for language in self.languages:
            try:
                generated = await self._complete_model(
                    GeneratedArtifact,
                    system=system,
                    user=prefix + artifact_language_suffix(language),
                    error_message="Invalid enrichment artifact",
                    validator=validate,
                )
                item.processing.artifacts[language] = self._localized_artifact(
                    generated, profile, language, sources
                )
            except AIProviderUnavailableError:
                raise
            except Exception as exc:
                # The story can still appear in the digests of the other languages.
                errors[language] = exc
        if errors:
            details = "; ".join(f"{language}: {exc}" for language, exc in errors.items())
            raise ValueError(details) from next(iter(errors.values()))

    @staticmethod
    def _localized_artifact(
        generated: GeneratedArtifact,
        profile: LoadedProfile,
        language: str,
        sources: dict[str, ArtifactSource],
    ) -> ContentArtifact:
        by_id = {block.id: block for block in generated.blocks}
        blocks = []
        referenced = set()
        for configured in profile.definition.enrichment.blocks:
            if configured.id not in by_id:
                continue
            block = by_id[configured.id]
            block.primary = configured.primary
            block.title = normalize_language(block.title, language)
            block.content = normalize_language(block.content, language)
            referenced.update(block.source_refs)
            blocks.append(block)
        return ContentArtifact(
            language=language,
            title=normalize_language(generated.title, language),
            blocks=blocks,
            sources=[source for source in sources.values() if source.id in referenced],
        )

    @staticmethod
    def _expand_request_source_refs(
        blocks: list[ContentBlock],
        tool_results: list[ToolResult],
    ) -> None:
        """Accept a request ID only as an alias for its single result."""
        aliases = {
            (result.block_id, result.request_id): f"{result.request_id}-1"
            for result in tool_results
            if len(result.results) == 1
        }
        for block in blocks:
            refs = (aliases.get((block.id, ref), ref) for ref in block.source_refs)
            block.source_refs = list(dict.fromkeys(refs))

    async def _plan_and_execute_tools(
        self, item: ContentItem, profile: LoadedProfile, context: str
    ) -> list[ToolResult]:
        allowed = {
            block.id: set(block.tools)
            for block in profile.definition.enrichment.blocks
        }
        if not any(allowed.values()):
            return []

        def validate_tool_plan(plan: ToolPlan) -> None:
            for request in plan.tool_requests[:MAX_TOOL_REQUESTS]:
                if request.block_id not in allowed:
                    raise ValueError(f"Tool request targets unknown block: {request.block_id}")
                if request.tool not in allowed[request.block_id]:
                    raise ValueError(
                        f"Tool {request.tool} is not allowed for block {request.block_id}"
                    )
            for request in self._requests_to_run(plan):
                self.tools.validate_arguments(request.tool, request.arguments)

        plan = await self._complete_model(
            ToolPlan,
            system=tool_planning_prompt(profile.definition.enrichment.blocks),
            user=context,
            error_message="Invalid enrichment tool plan",
            validator=validate_tool_plan,
        )

        results = []
        for request in self._requests_to_run(plan):
            results.append(
                await self.tools.execute(
                    request_id=f"tool-{len(results) + 1}",
                    block_id=request.block_id,
                    tool=request.tool,
                    arguments=request.arguments,
                    current_item=item,
                )
            )
        return results

    @staticmethod
    def _requests_to_run(plan: ToolPlan) -> list[ToolRequest]:
        """Drop repeated requests and every history search after the first."""
        requests = []
        seen = set()
        history_requested = False
        for request in plan.tool_requests[:MAX_TOOL_REQUESTS]:
            if request.tool == "history_search":
                if history_requested:
                    continue
                history_requested = True
            key = (request.block_id, request.tool, json.dumps(request.arguments, sort_keys=True))
            if key in seen:
                continue
            seen.add(key)
            requests.append(request)
        return requests

    @staticmethod
    def _sources_from_tool_results(
        results: list[ToolResult],
    ) -> dict[str, ArtifactSource]:
        sources = {}
        for result in results:
            for index, entry in enumerate(result.results, start=1):
                source_id = f"{result.request_id}-{index}"
                sources[source_id] = ArtifactSource(
                    id=source_id,
                    title=entry["title"],
                    url=entry["url"],
                )
        return sources

    @staticmethod
    def _validate_blocks(
        blocks: list[ContentBlock],
        profile: LoadedProfile,
        tool_results: list[ToolResult],
    ) -> None:
        configured: dict[str, ProfileBlock] = {
            block.id: block for block in profile.definition.enrichment.blocks
        }
        seen = set()
        for block in blocks:
            if block.id not in configured:
                raise ValueError(f"unknown blocks: {block.id}")
            if block.id in seen:
                raise ValueError(f"Artifact contains duplicate block: {block.id}")
            seen.add(block.id)
            if not block.title.strip() or not block.content.strip():
                raise ValueError(f"Artifact block {block.id} cannot be empty")
            block_source_ids = {
                f"{result.request_id}-{index}"
                for result in tool_results
                if result.block_id == block.id
                for index, _ in enumerate(result.results, start=1)
            }
            unknown_refs = set(block.source_refs) - block_source_ids
            if unknown_refs:
                raise ValueError(
                    f"Block {block.id} contains unknown source refs: "
                    f"{', '.join(sorted(unknown_refs))}"
                )
        required = {block.id for block in configured.values() if not block.optional}
        missing = required - seen
        if missing:
            raise ValueError(
                f"Artifact is missing required blocks: {', '.join(sorted(missing))}"
            )
