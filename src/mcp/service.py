"""Application service for staged Horizon pipeline execution."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path
from time import monotonic
from typing import Any, AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from rich.console import Console

from ..common.environment import getenv, workspace_environment
from ..ai.summarizer import DailySummarizer
from ..ai.tokens import generation_info, reset_usage
from ..ai.errors import AIProviderUnavailableError
from ..models import AIProvider, AISettings, Config, ContentItem, configured_models
from ..orchestrator import HorizonOrchestrator
from ..processing import ProfileRegistry
from ..processing.collection_window import collection_hours
from ..services.publisher import localized_items
from ..storage.manager import StorageManager
from .errors import HorizonMcpError
from .horizon_adapter import (
    ServerWorkspace,
    apply_source_filter,
    dicts_to_items,
    get_enabled_sources,
    get_source_counts,
    items_to_dicts,
    load_config,
    load_config_with_template,
    load_environment,
    make_storage,
    resolve_config_path,
    resolve_horizon_path,
)
from .run_store import InvalidStageError, RunStore
from ..services.webhook import WebhookNotifier


_REDACTED = "<redacted>"
_SENSITIVE_NAME = re.compile(
    r"(?:^|[-_])(authorization|cookie|credential|key|password|secret|signature|token|api[-_]?key)(?:$|[-_])",
    re.IGNORECASE,
)


def _redact_config(value: Any, key: str = "", template: Any = None) -> Any:
    """Redact secrets from expanded config while preserving its structure."""
    if isinstance(template, str) and "${" in template:
        return _REDACTED
    if key.lower().endswith("_env"):
        return value
    if _SENSITIVE_NAME.search(key):
        return _REDACTED
    if isinstance(value, dict):
        raw = template if isinstance(template, dict) else {}
        return {k: _redact_config(v, str(k), raw.get(k)) for k, v in value.items()}
    if isinstance(value, list):
        entries = template if isinstance(template, list) else []
        return [
            _redact_config(item, template=entries[i] if i < len(entries) else None)
            for i, item in enumerate(value)
        ]
    if not isinstance(value, str):
        return value

    lines = value.splitlines()
    if any(":" in line for line in lines):
        redacted_lines = []
        for line in lines:
            name, separator, header_value = line.partition(":")
            if separator and _SENSITIVE_NAME.search(name.strip()):
                line = f"{name}:{' ' if header_value.startswith(' ') else ''}{_REDACTED}"
            redacted_lines.append(line)
        value = "\n".join(redacted_lines)

    try:
        parts = urlsplit(value)
        if parts.scheme in {"http", "https"} and parts.netloc:
            netloc = parts.netloc
            if parts.username is not None or parts.password is not None:
                netloc = f"{_REDACTED}@{parts.hostname or ''}"
                if parts.port is not None:
                    netloc += f":{parts.port}"
            query = [
                (name, _REDACTED if _SENSITIVE_NAME.search(name) else item_value)
                for name, item_value in parse_qsl(parts.query, keep_blank_values=True)
            ]
            value = urlunsplit(parts._replace(netloc=netloc, query=urlencode(query)))
    except ValueError:
        pass
    return value


def _validated_collection_hours(hours: int) -> int:
    try:
        return collection_hours(hours)
    except ValueError as exc:
        raise HorizonMcpError(code="HZ_INVALID_INPUT", message=f"{exc}.") from exc


def _summary_language(config: Config, override: str | None) -> str:
    if override is not None:
        return override
    return config.ai.languages[0] if config.ai.languages else "en"


def _default_runs_root() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "mcp-runs"


@dataclass
class PipelineContext:
    """Resolved execution context per call."""

    horizon_path: Path
    config_path: Path
    config: Config
    environment: dict[str, str] = field(repr=False)
    template: dict[str, Any] | None = field(default=None, repr=False)


class HorizonPipelineService:
    """High-level staged pipeline service."""

    def __init__(
        self,
        runs_root: Path | None = None,
        console: Console | None = None,
        *,
        server_workspace: ServerWorkspace | None = None,
    ):
        self.server_workspace = server_workspace
        if server_workspace is not None and runs_root is None:
            runs_root = server_workspace.root / "data" / "mcp-runs"
        self.runs_root = Path(runs_root).resolve() if runs_root else _default_runs_root().resolve()
        self.console = console or Console(stderr=True)

    @cached_property
    def run_store(self) -> RunStore:
        return RunStore(self.runs_root)

    def list_runs(self, limit: int = 20) -> dict[str, Any]:
        """List recent runs and stage availability."""

        items = self.run_store.list_runs(limit=limit)
        return {"count": len(items), "items": items}

    def get_run_meta(self, run_id: str) -> dict[str, Any]:
        """Read run metadata."""

        try:
            meta = self.run_store.load_meta(run_id)
        except FileNotFoundError as exc:
            raise HorizonMcpError(
                code="HZ_RUN_NOT_FOUND",
                message=f"run_id={run_id} does not exist.",
                details={"run_id": run_id},
            ) from exc
        return {"run_id": run_id, "meta": meta}

    def get_run_stage(
        self,
        run_id: str,
        stage: str,
        max_items: int = 200,
    ) -> dict[str, Any]:
        """Read staged item payload (JSON)."""

        if max_items <= 0:
            raise HorizonMcpError(code="HZ_INVALID_INPUT", message="max_items must be greater than 0.")
        items = self._read_stage_payload(run_id, stage)
        return {
            "run_id": run_id,
            "stage": stage,
            "count": len(items),
            "items": items[:max_items],
            "truncated": len(items) > max_items,
        }

    def _read_stage_payload(self, run_id: str, stage: str) -> list[dict[str, Any]]:
        try:
            return self.run_store.load_items(run_id, stage)
        except InvalidStageError as exc:
            raise HorizonMcpError(
                code="HZ_INVALID_STAGE",
                message=str(exc),
                details={"stage": stage},
            ) from exc
        except FileNotFoundError as exc:
            raise HorizonMcpError(
                code="HZ_STAGE_NOT_FOUND",
                message=f"run_id={run_id} is missing stage artifact: {stage}",
                details={"run_id": run_id, "stage": stage},
            ) from exc

    def get_run_summary(self, run_id: str, language: str | None = None) -> dict[str, Any]:
        """Read a run summary, defaulting to the most recently generated language."""

        try:
            if language is None:
                # Older runs without summary metadata used the Chinese default.
                language = self.run_store.load_meta(run_id).get("summary_language") or "zh"
            markdown = self.run_store.load_summary(run_id, language)
        except FileNotFoundError as exc:
            raise HorizonMcpError(
                code="HZ_SUMMARY_NOT_FOUND",
                message=f"run_id={run_id} is missing summary for language={language}.",
                details={"run_id": run_id, "language": language},
            ) from exc
        return {
            "run_id": run_id,
            "language": language,
            "summary": markdown,
        }

    def get_effective_config(
        self,
        horizon_path: str | None = None,
        config_path: str | None = None,
        sources: list[str] | None = None,
    ) -> dict[str, Any]:
        """Return effective config after optional source filtering."""

        ctx, selected_sources, unknown_sources = self._build_context(
            horizon_path=horizon_path,
            config_path=config_path,
            sources=sources,
        )
        return {
            "horizon_path": str(ctx.horizon_path),
            "config_path": str(ctx.config_path),
            "selected_sources": selected_sources,
            "unknown_sources": unknown_sources,
            "config": _redact_config(ctx.config.model_dump(mode="json"), template=ctx.template),
        }

    async def validate_config(
        self,
        horizon_path: str | None = None,
        config_path: str | None = None,
        sources: list[str] | None = None,
        check_env: bool = True,
    ) -> dict[str, Any]:
        ctx, selected_sources, unknown_sources = self._build_context(
            horizon_path=horizon_path,
            config_path=config_path,
            sources=sources,
        )

        with workspace_environment(ctx.environment):
            result = self._validate_context(ctx, selected_sources, unknown_sources, check_env)
        if ctx.template is not None:
            # The validation summary flattens the primary model in a model chain.
            template = ctx.template
            ai = template["ai"]
            if "models" in ai:
                template = {**template, "ai": {**ai, **ai["models"][0]}}
            return _redact_config(result, template=template)
        return result

    def _validate_context(
        self, ctx: PipelineContext, selected_sources: list[str], unknown_sources: list[str], check_env: bool
    ) -> dict[str, Any]:
        self._profiles(ctx)
        warnings: list[str] = []
        missing_env: list[str] = []
        auth_status: dict | None = None
        enabled_sources = get_enabled_sources(ctx.config)
        models = configured_models(ctx.config.ai)
        primary = models[0]

        if check_env:
            if primary.provider == AIProvider.OPENAI_CHATGPT:
                from ..ai.chatgpt_auth import ChatGPTAuth
                try:
                    auth_status = ChatGPTAuth().status(primary.chatgpt_account)
                except (AIProviderUnavailableError, OSError) as exc:
                    auth_status = {"connected": False, "plan_usage": False}
                    warnings.append(str(exc))
                if not auth_status["plan_usage"]:
                    warnings.append("ChatGPT plan usage is not connected; run horizon-chatgpt login.")
            for model in models:
                if model.provider in {AIProvider.OLLAMA, AIProvider.OPENAI_CHATGPT}:
                    continue
                if model.provider == AIProvider.LITELLM and not model.api_key_env:
                    continue
                required = [model.api_key_env]
                if model.provider == AIProvider.AZURE and model.azure_endpoint_env:
                    required.append(model.azure_endpoint_env)
                for key in required:
                    if key not in missing_env and not getenv(key):
                        missing_env.append(key)

            if "github" in enabled_sources and not getenv("GITHUB_TOKEN"):
                warnings.append("GITHUB_TOKEN is not set; GitHub fetching may hit strict rate limits.")

            if "zhihu" in enabled_sources and not getenv("ZHIHU_ACCESS_SECRET", "").strip():
                missing_env.append("ZHIHU_ACCESS_SECRET")

            if ctx.config.email and ctx.config.email.enabled:
                pwd_key = ctx.config.email.password_env
                if not getenv(pwd_key):
                    missing_env.append(pwd_key)

            if ctx.config.webhook and ctx.config.webhook.enabled:
                if ctx.config.webhook.url_env and not getenv(ctx.config.webhook.url_env):
                    missing_env.append(ctx.config.webhook.url_env)

        return {
            "horizon_path": str(ctx.horizon_path),
            "config_path": str(ctx.config_path),
            "ai": {
                "provider": primary.provider.value,
                "model": primary.model,
                "languages": list(ctx.config.ai.languages),
                "api_key_env": primary.api_key_env,
                **({"auth": auth_status} if auth_status is not None else {}),
            },
            "collection": {
                "time_window_hours": ctx.config.collection.time_window_hours,
            },
            "digest": {
                "max_items": ctx.config.digest.max_items,
                "profile_order": list(ctx.config.digest.profile_order),
                "category_groups": {
                    key: group.model_dump(mode="json")
                    for key, group in ctx.config.digest.category_groups.items()
                },
                "group_by": ctx.config.digest.group_by,
                "default_group": ctx.config.digest.default_group,
                "default_group_limit": ctx.config.digest.default_group_limit,
            },
            "enabled_sources": enabled_sources,
            "processing": {
                "profiles_dir": ctx.config.processing.profiles_dir,
                "default_profile": ctx.config.processing.default_profile,
            },
            "selected_sources": selected_sources,
            "unknown_sources": unknown_sources,
            "missing_env": missing_env,
            "warnings": warnings,
        }

    async def fetch_items(
        self,
        hours: int | None = None,
        run_id: str | None = None,
        horizon_path: str | None = None,
        config_path: str | None = None,
        sources: list[str] | None = None,
    ) -> dict[str, Any]:
        async with self._fetch(hours, run_id, horizon_path, config_path, sources) as result:
            return result[0]

    @asynccontextmanager
    async def _fetch(
        self,
        hours: int | None,
        run_id: str | None,
        horizon_path: str | None,
        config_path: str | None,
        sources: list[str] | None,
        *,
        languages: list[str] | None = None,
    ) -> AsyncIterator[tuple[dict[str, Any], list[ContentItem], HorizonOrchestrator]]:
        # Reject an explicit invalid override before loading the workspace config.
        if hours is not None:
            hours = _validated_collection_hours(hours)

        ctx, selected_sources, unknown_sources = self._build_context(
            horizon_path=horizon_path,
            config_path=config_path,
            sources=sources,
        )
        if hours is None:
            hours = _validated_collection_hours(ctx.config.collection.time_window_hours)
        if languages:
            # Apply the override before constructing the enricher and publisher.
            # The loaded config is local to this call; do not update the file.
            try:
                ctx.config.ai.languages = AISettings(languages=languages).languages
            except ValueError as exc:
                raise HorizonMcpError(code="HZ_INVALID_INPUT", message=str(exc)) from exc

        # A full pipeline continues using this same environment after collection.
        with workspace_environment(ctx.environment):
            orchestrator = self._orchestrator(ctx)
            yield await self._collect(orchestrator, ctx, hours, run_id, selected_sources, unknown_sources)

    async def _collect(
        self, orchestrator: HorizonOrchestrator, ctx: PipelineContext, hours: int,
        run_id: str | None, selected_sources: list[str], unknown_sources: list[str],
    ) -> tuple[dict[str, Any], list[ContentItem], HorizonOrchestrator]:
        try:
            run_id = self.run_store.create_run(run_id)
        except FileExistsError as exc:
            raise HorizonMcpError(
                code="HZ_RUN_ID_EXISTS",
                message=(
                    "The requested run_id already exists; provide a new run_id "
                    "to start a fetch."
                ),
                details=(
                    {"run_id": run_id} if run_id is not None else None
                ),
            ) from exc
        since = datetime.now(timezone.utc) - timedelta(hours=hours)

        report, merged_items = await orchestrator.collect_for_digest(since)
        fetch_report = report.to_dict()

        artifact = self.run_store.save_items(run_id, "raw", items_to_dicts(merged_items))
        meta_updates = {
            "horizon_path": str(ctx.horizon_path),
            "config_path": str(ctx.config_path),
            "hours": hours,
            "since": since.isoformat(),
            "source_selection": selected_sources,
            "unknown_sources": unknown_sources,
            "raw_count_before_merge": fetch_report["item_count"],
            "raw_count": len(merged_items),
            "fetch_status": fetch_report["status"],
            "fetch_report": fetch_report,
        }
        meta = self.run_store.update_meta(run_id, meta_updates)

        response = {
            "run_id": run_id,
            "fetched": meta["raw_count"],
            "raw_before_merge": meta["raw_count_before_merge"],
            "fetch_status": fetch_report["status"],
            "fetch_report": fetch_report,
            "source_counts": get_source_counts(merged_items),
            "artifact": str(artifact),
            "meta": meta,
        }
        return response, merged_items, orchestrator

    async def score_items(
        self,
        run_id: str,
        source_stage: str = "raw",
        horizon_path: str | None = None,
        config_path: str | None = None,
    ) -> dict[str, Any]:
        items, ctx = self._load_stage_items(
            run_id=run_id, stage=source_stage, horizon_path=horizon_path, config_path=config_path,
        )

        if not items:
            raise HorizonMcpError(code="HZ_EMPTY_INPUT", message="No items available for scoring.")

        with workspace_environment(ctx.environment):
            self._bind_chatgpt_account(ctx.config, run_id)
            response, _ = await self._score(run_id, items, self._orchestrator(ctx))
            return response

    async def _score(
        self, run_id: str, items: list[ContentItem], orchestrator: HorizonOrchestrator,
    ) -> tuple[dict[str, Any], list[ContentItem]]:
        scored_items = await orchestrator.analyze_items(items)

        artifact = self.run_store.save_items(run_id, "scored", items_to_dicts(scored_items))
        selected_count = sum(orchestrator.passes_profile_filter(item) for item in scored_items)

        meta = self.run_store.update_meta(
            run_id,
            {
                "scored_count": len(scored_items),
                "selected_count": selected_count,
            },
        )

        response = {
            "run_id": run_id,
            "scored": len(scored_items),
            "selected": selected_count,
            "score_distribution": self._score_distribution(scored_items),
            "artifact": str(artifact),
            "meta": meta,
        }
        return response, scored_items

    async def filter_items(
        self,
        run_id: str,
        threshold: float | None = None,
        source_stage: str = "scored",
        topic_dedup: bool = True,
        horizon_path: str | None = None,
        config_path: str | None = None,
    ) -> dict[str, Any]:
        items, ctx = self._load_stage_items(
            run_id=run_id, stage=source_stage, horizon_path=horizon_path, config_path=config_path,
        )

        with workspace_environment(ctx.environment):
            if topic_dedup and len(items) > 1:
                self._bind_chatgpt_account(ctx.config, run_id)
            response, _ = await self._filter(run_id, items, self._orchestrator(ctx), threshold, topic_dedup)
            return response

    async def _filter(
        self,
        run_id: str,
        items: list[ContentItem],
        orchestrator: HorizonOrchestrator,
        threshold: float | None,
        topic_dedup: bool,
    ) -> tuple[dict[str, Any], list[ContentItem]]:
        selection = await orchestrator.select_digest_items(
            items,
            threshold=threshold,
            topic_dedup=topic_dedup,
            log=False,
        )
        balanced = selection.balanced_digest

        artifact = self.run_store.save_items(run_id, "filtered", items_to_dicts(selection.items))
        meta = self.run_store.update_meta(
            run_id,
            {
                "filtered_count": len(selection.items),
                "filter_threshold_override": threshold,
                "topic_dedup_enabled": topic_dedup,
                "topic_dedup_removed": selection.topic_dedup_removed,
                "reanalysis_filtered_count": selection.reanalysis_removed,
                "balanced_digest_enabled": balanced.enabled,
                "balanced_digest_group_counts": balanced.group_counts,
                "balanced_digest_removed": selection.balanced_digest_removed,
            },
        )

        response = {
            "run_id": run_id,
            "kept": len(selection.items),
            "threshold_override": threshold,
            "removed_by_topic_dedup": selection.topic_dedup_removed,
            "removed_after_reanalysis": selection.reanalysis_removed,
            "removed_by_balanced_digest": selection.balanced_digest_removed,
            "balanced_digest_enabled": balanced.enabled,
            "group_counts": balanced.group_counts,
            "source_counts": get_source_counts(selection.items),
            "artifact": str(artifact),
            "meta": meta,
        }
        return response, selection.items

    async def enrich_items(
        self,
        run_id: str,
        source_stage: str = "filtered",
        horizon_path: str | None = None,
        config_path: str | None = None,
    ) -> dict[str, Any]:
        items, ctx = self._load_stage_items(
            run_id=run_id, stage=source_stage, horizon_path=horizon_path, config_path=config_path,
        )

        if not items:
            raise HorizonMcpError(code="HZ_EMPTY_INPUT", message="No items available for enrichment.")

        with workspace_environment(ctx.environment):
            self._bind_chatgpt_account(ctx.config, run_id)
            return await self._enrich(run_id, items, self._orchestrator(ctx))

    async def _enrich(
        self, run_id: str, items: list[ContentItem], orchestrator: HorizonOrchestrator,
    ) -> dict[str, Any]:
        enrichment_result = await orchestrator.enrich_items(items)

        artifact_path = None
        if enrichment_result.status == "failure":
            self.run_store.invalidate_from(run_id, "enriched")
        else:
            artifact_path = self.run_store.save_items(
                run_id, "enriched", items_to_dicts(items)
            )

        citation_count = 0
        for item in items:
            if item.processing:
                citation_count += sum(
                    len(artifact.sources)
                    for artifact in item.processing.artifacts.values()
                )

        meta = self.run_store.update_meta(
            run_id,
            {
                "enrichment_status": enrichment_result.status,
                "enriched_count": enrichment_result.succeeded_count,
                "enrichment_partial_count": enrichment_result.partial_count,
                "enrichment_failed_count": enrichment_result.failed_count,
                "enrichment_failed_ids": enrichment_result.failed_ids,
                "citation_count": citation_count,
            },
        )
        self._check_enrichment(run_id, meta)

        return {
            "run_id": run_id,
            "status": enrichment_result.status,
            "enriched": enrichment_result.succeeded_count,
            "partial": enrichment_result.partial_count,
            "failed": enrichment_result.failed_count,
            "failed_ids": enrichment_result.failed_ids,
            "citation_count": citation_count,
            "artifact": str(artifact_path) if artifact_path else None,
            "meta": meta,
        }

    @staticmethod
    def _check_enrichment(run_id: str, meta: dict[str, Any]) -> None:
        if meta.get("enrichment_status") == "failure":
            raise HorizonMcpError(
                code="HZ_ENRICHMENT_FAILED",
                message=f"Enrichment failed for all selected items in run_id={run_id}. Retry enrichment before generating a summary.",
                details={"run_id": run_id, "failed_ids": meta.get("enrichment_failed_ids", [])},
            )

    async def generate_summary(
        self,
        run_id: str,
        language: str | None = None,
        source_stage: str | None = None,
        horizon_path: str | None = None,
        config_path: str | None = None,
        save_to_horizon_data: bool = False,
    ) -> dict[str, Any]:
        # A failed batch removes the enriched stage; don't silently render filtered items.
        self._check_enrichment(run_id, self.get_run_meta(run_id)["meta"])
        stage = self.run_store.latest_stage(run_id) if source_stage is None else source_stage
        if stage is None:
            raise HorizonMcpError(
                code="HZ_STAGE_NOT_FOUND",
                message=f"run_id={run_id} has no usable stage for summary generation.",
                details={"run_id": run_id},
            )
        items, ctx = self._load_stage_items(
            run_id=run_id,
            stage=stage,
            horizon_path=horizon_path,
            config_path=config_path,
        )

        profiles = self._profiles(ctx)
        summarizer = DailySummarizer(
            profile_names=profiles.names, profile_order=profiles.digest_order(ctx.config.digest)
        )
        return await self._render_summary(
            run_id, stage, items, _summary_language(ctx.config, language),
            total_fetched=self._total_fetched(run_id, fallback=len(items)),
            summarizer=summarizer,
            storage=make_storage(ctx.config_path) if save_to_horizon_data else None,
        )

    async def _render_summary(
        self,
        run_id: str,
        stage: str,
        items: list[ContentItem],
        language: str,
        *,
        total_fetched: int,
        summarizer: DailySummarizer,
        storage: StorageManager | None,
        run_info: str = "",
    ) -> dict[str, Any]:
        if stage == "enriched":
            items = localized_items(items, language)
        date_str = self._run_date(run_id)
        summary = await summarizer.generate_summary(
            items,
            date_str,
            total_fetched,
            language=language,
            generation_info=run_info,
        )

        run_summary_path = self.run_store.save_summary(run_id, language, summary)
        published_path = None
        if storage is not None:
            published_path = str(
                Path(storage.save_daily_summary(date_str, summary, language=language)).resolve()
            )

        summary_meta = {
            "summary_stage": stage,
            "summary_language": language,
            "summary_generated_at": datetime.now(timezone.utc).isoformat(),
            "summary_artifact": str(run_summary_path.resolve()),
            "summary_published_path": published_path,
        }
        meta = self.run_store.update_meta(run_id, summary_meta)

        return {
            "run_id": run_id,
            "language": language,
            "source_stage": stage,
            "total_fetched": total_fetched,
            "items_used": len(items),
            "summary_path": str(run_summary_path.resolve()),
            "published_path": published_path,
            "preview": summary[:1200],
            "meta": meta,
        }

    async def run_pipeline(
        self,
        hours: int | None = None,
        languages: list[str] | None = None,
        threshold: float | None = None,
        horizon_path: str | None = None,
        config_path: str | None = None,
        sources: list[str] | None = None,
        enrich: bool = True,
        topic_dedup: bool = True,
        save_to_horizon_data: bool = False,
    ) -> dict[str, Any]:
        """Use one orchestrator per call, saving checkpoints for later standalone stages."""
        reset_usage()
        started = monotonic()
        async with self._fetch(
            hours, None, horizon_path, config_path, sources, languages=languages
        ) as result:
            return await self._finish_pipeline(*result, threshold, enrich, topic_dedup, save_to_horizon_data, started)

    async def _finish_pipeline(
        self, fetch_result: dict[str, Any], items: list[ContentItem], orchestrator: HorizonOrchestrator,
        threshold: float | None, enrich: bool, topic_dedup: bool, save_to_horizon_data: bool, started: float,
    ) -> dict[str, Any]:
        run_id = fetch_result["run_id"]
        if fetch_result["fetch_status"] == "failure":
            raise HorizonMcpError(
                code="HZ_FETCH_FAILED",
                message=f"All attempted sources failed. See the fetch report for run_id={run_id}.",
                details={"run_id": run_id, "fetch_report": fetch_result["fetch_report"]},
            )

        result: dict[str, Any] = {
            "run_id": run_id,
            "fetch": fetch_result,
            "score": None,
            "filter": None,
            "enrich": None,
            "summaries": [],
            "meta": fetch_result["meta"],
        }
        if not items:
            return result

        self._bind_chatgpt_account(orchestrator.config, run_id)
        result["score"], items = await self._score(run_id, items, orchestrator)
        result["filter"], items = await self._filter(
            run_id, items, orchestrator, threshold, topic_dedup,
        )

        stage = "filtered"
        if enrich and items:
            result["enrich"] = await self._enrich(run_id, items, orchestrator)
            stage = "enriched"

        run_info = generation_info(started)
        result["summaries"] = [
            await self._render_summary(
                run_id, stage, items, lang,
                total_fetched=fetch_result["raw_before_merge"],
                summarizer=orchestrator.publisher.summarizer,
                storage=orchestrator.storage if save_to_horizon_data else None,
                run_info=run_info,
            )
            for lang in orchestrator.config.ai.languages
            if stage != "enriched" or localized_items(items, lang)
        ]
        result["meta"] = self.run_store.load_meta(run_id)
        return result

    def _build_context(
        self,
        horizon_path: str | None,
        config_path: str | None,
        sources: list[str] | None,
    ) -> tuple[PipelineContext, list[str], list[str]]:
        if self.server_workspace is not None:
            self.server_workspace.check(horizon_path, config_path)
            resolved_horizon = self.server_workspace.root
            resolved_config = self.server_workspace.config
            if not resolved_config.is_file():
                raise HorizonMcpError(code="HZ_CONFIG_NOT_FOUND", message="Server config file does not exist.")
        else:
            # Local Python callers explicitly control the workspaces they load.
            resolved_horizon = resolve_horizon_path(horizon_path)
            resolved_config = resolve_config_path(resolved_horizon, config_path)
        environment = load_environment(resolved_horizon)
        template = None
        with workspace_environment(environment):
            if self.server_workspace is not None:
                config, template = load_config_with_template(resolved_config)
            else:
                config = load_config(resolved_config)
        effective_config, selected_sources, unknown_sources = apply_source_filter(config, sources)

        return (
            PipelineContext(
                horizon_path=resolved_horizon,
                config_path=resolved_config,
                config=effective_config,
                environment=environment,
                template=template,
            ),
            selected_sources,
            unknown_sources,
        )

    def _load_stage_items(
        self,
        run_id: str,
        stage: str,
        horizon_path: str | None,
        config_path: str | None,
    ) -> tuple[list[ContentItem], PipelineContext]:
        payload = self._read_stage_payload(run_id, stage)
        if self.server_workspace is not None:
            meta = self.run_store.load_meta(run_id)
            self.server_workspace.check(meta.get("horizon_path"), meta.get("config_path"))
        elif horizon_path is None or config_path is None:
            meta = self.run_store.load_meta(run_id)
            workspace = meta.get("horizon_path")
            # A different workspace must not inherit the old workspace's config.
            if config_path is None and (
                horizon_path is None or not workspace
                or Path(horizon_path).expanduser().resolve() == Path(workspace)
            ):
                config_path = meta.get("config_path")
            if horizon_path is None:
                horizon_path = workspace
        ctx, _, _ = self._build_context(horizon_path=horizon_path, config_path=config_path, sources=None)
        return dicts_to_items(payload), ctx

    def _bind_chatgpt_account(self, config: Config, run_id: str) -> None:
        """Persist only the selected registration ID across separate MCP stages."""
        primary = configured_models(config.ai)[0]
        if primary.provider != AIProvider.OPENAI_CHATGPT:
            return
        from ..ai.chatgpt_auth import ChatGPTAuth
        meta = self.run_store.load_meta(run_id)
        account = meta.get("chatgpt_account") or primary.chatgpt_account
        session = ChatGPTAuth().status(account)
        if not session["plan_usage"]:
            raise AIProviderUnavailableError("ChatGPT plan usage is not connected. Run horizon-chatgpt login.")
        primary.chatgpt_account = session["client_id"]
        if not meta.get("chatgpt_account"):
            self.run_store.update_meta(run_id, {"chatgpt_account": session["client_id"]})

    def _orchestrator(self, ctx: PipelineContext) -> HorizonOrchestrator:
        storage = make_storage(ctx.config_path)
        return HorizonOrchestrator(
            ctx.config,
            storage,
            console=self.console,
            base_dir=ctx.horizon_path,
        )

    def _run_date(self, run_id: str) -> str:
        try:
            created = datetime.fromisoformat(self.run_store.load_meta(run_id)["created_at"])
        except (KeyError, TypeError, ValueError):
            created = datetime.now(timezone.utc)
        return created.date().isoformat()

    def _total_fetched(self, run_id: str, fallback: int) -> int:
        meta = self.run_store.load_meta(run_id)
        if "raw_count_before_merge" in meta:
            return meta["raw_count_before_merge"]
        # Older or manually staged runs may not have collection metadata.
        try:
            return len(self.run_store.load_items(run_id, "raw"))
        except FileNotFoundError:
            return fallback

    @staticmethod
    def _profiles(ctx: PipelineContext) -> ProfileRegistry:
        try:
            return ProfileRegistry.from_config(ctx.config, base_dir=ctx.horizon_path)
        except ValueError as exc:
            raise HorizonMcpError(
                code="HZ_CONFIG_INVALID",
                message="Invalid processing profile configuration.",
                details={"config_path": str(ctx.config_path), "error": str(exc)},
            ) from exc

    @staticmethod
    def _score_distribution(items: list[ContentItem]) -> dict[str, int]:
        buckets = {"unscored": 0, "0-2": 0, "3-4": 0, "5-6": 0, "7-8": 0, "9-10": 0}
        for item in items:
            analysis = item.processing.analysis if item.processing else None
            if not analysis or analysis.score is None:
                buckets["unscored"] += 1
                continue
            score = float(analysis.score)
            if score < 3:
                buckets["0-2"] += 1
            elif score < 5:
                buckets["3-4"] += 1
            elif score < 7:
                buckets["5-6"] += 1
            elif score < 9:
                buckets["7-8"] += 1
            else:
                buckets["9-10"] += 1
        return buckets

    async def send_webhook(
        self,
        date: str,
        language: str | None = None,
        important_items: int = 0,
        all_items: int = 0,
        result: str = "success",
        summary: str = "",
        horizon_path: str | None = None,
        config_path: str | None = None,
    ) -> dict[str, Any]:
        """Send a webhook notification using the configured webhook settings."""

        ctx, _, _ = self._build_context(
            horizon_path=horizon_path,
            config_path=config_path,
            sources=None,
        )

        webhook_config = ctx.config.webhook
        if not webhook_config:
            return {
                "sent": False,
                "status": "disabled",
                "reason": "Webhook is not configured.",
            }

        variables = {
            "date": date,
            "language": _summary_language(ctx.config, language),
            "important_items": important_items,
            "all_items": all_items,
            "result": result,
            "timestamp": str(int(datetime.now(timezone.utc).timestamp())),
            "message_title": f"Horizon {date} webhook",
            "message_kind": "manual",
            "summary": summary,
        }

        with workspace_environment(ctx.environment):
            notifier = WebhookNotifier(webhook_config, console=self.console)
            delivery = await notifier.notify(variables)

        return {
            **delivery.to_dict(),
            "variables": {k: (v if k != "summary" else f"<{len(v)} chars>") for k, v in variables.items()},
        }
