"""Content analysis using AI."""

import asyncio
import logging
from typing import List, Optional
from pydantic import ValidationError
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, MofNCompleteColumn
from tenacity import retry, retry_if_exception_type, retry_if_not_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

from .client import AIClient
from .classifier import ContentClassifier
from .prompting.analysis import analysis_system_prompt, analysis_user_prompt
from .utils import gather_ai_tasks, parse_json_response
from .errors import AIProviderUnavailableError
from ..models import ContentAnalysis, ContentItem
from ..processing.content import github_stargazers, render_comments, select_content
from ..processing.content_filters import Exclusions, pinned_profile
from ..processing.profiles import ProfileRegistry


def _engagement(meta: dict) -> str:
    """Translate platform counters into prompt text without changing stored metadata."""
    parts = []
    if meta.get("score"):
        parts.append(f"score: {meta['score']}")
    for key, label in (
        ("descendants", "comments"),
        ("favorite_count", "likes"),
        ("retweet_count", "retweets"),
        ("reply_count", "replies"),
        ("view_count", "views"),
        ("likes", "likes"),
        ("reposts", "reposts"),
        ("favourites", "favourites"),
        ("reblogs", "boosts"),
        ("replies", "replies"),
    ):
        if count := meta.get(key):
            parts.append(f"{count} {label}")
    if meta.get("upvote_ratio"):
        parts.append(f"upvote ratio: {meta['upvote_ratio']:.0%}")
    return ", ".join(parts)


class ContentAnalyzer:
    """Analyzes content items using AI to determine importance."""

    def __init__(
        self,
        ai_client: AIClient,
        profiles: ProfileRegistry,
        console: Optional[Console] = None,
        *,
        concurrency: int = 1,
        throttle_sec: float = 0.0,
        only_profile: str | None = None,
        profile_filters: dict[str, Exclusions] | None = None,
    ):
        self.client = ai_client
        self.profiles = profiles
        self.classifier = ContentClassifier(ai_client, profiles)
        self.console = console or Console(stderr=True)
        self.concurrency = max(concurrency, 1)
        self.throttle_sec = max(throttle_sec, 0.0)
        self.only_profile = only_profile
        self.profile_filters = profile_filters or {}

    @staticmethod
    def _parse_json_response(response: str) -> Optional[dict]:
        """Try multiple strategies to extract a JSON object from an AI response.

        Returns the parsed dict, or None if all strategies fail.
        """
        return parse_json_response(response)

    async def analyze_batch(self, items: List[ContentItem]) -> List[ContentItem]:
        semaphore = asyncio.Semaphore(self.concurrency)

        async def _process(item: ContentItem, index: int, progress_task) -> ContentItem | None:
            skip_reason = None
            async with semaphore:
                try:
                    skip_reason = await self._analyze_item(item)
                except AIProviderUnavailableError:
                    raise
                except Exception as e:
                    logger.error("Error analyzing item %s: %s", item.id, e)
                    if item.processing:
                        item.processing.analysis = ContentAnalysis(
                            score=None,
                            reason="Analysis failed",
                            summary=item.title,
                        )
                if self.throttle_sec > 0 and index < len(items) - 1:
                    await asyncio.sleep(self.throttle_sec)
            progress.advance(progress_task)
            if skip_reason:
                logger.debug("Skipping %s before scoring: %s", item.id, skip_reason)
                return None
            return item

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            transient=True,
            console=self.console,
        ) as progress:
            task = progress.add_task("Analyzing", total=len(items))
            coros = [
                _process(item, i, task) for i, item in enumerate(items)
            ]
            analyzed_items = await gather_ai_tasks(coros)

        # A failed analysis is still an item. Only explicit exclusions leave the batch.
        return [item for item in analyzed_items if item is not None]

    @retry(
        retry=retry_if_exception_type(Exception) & retry_if_not_exception_type(AIProviderUnavailableError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=2, max=10),
        reraise=True,
    )
    async def _analyze_item(self, item: ContentItem) -> str | None:
        """Analyze in place, returning a reason only when deliberately skipping scoring."""
        profile = await self.classifier.resolve(item)
        assert item.processing is not None, "ContentClassifier.resolve must initialize processing"
        if self.only_profile and profile.id != self.only_profile:
            return "outside selected profile"
        # Fixed routes were already checked against each original source, before merging.
        rules = self.profile_filters.get(profile.id)
        if rules and not pinned_profile(item) and (reason := rules.reason(item)):
            return f"{profile.id}: {reason}"
        item.processing.artifacts.clear()

        selected_content = select_content(
            item.content or "",
            profile.definition.content.analysis_max_chars,
            profile.definition.content.sampling,
        )
        content_section = f"Content: {selected_content}" if selected_content else ""

        # Prepare discussion section (comments, engagement)
        discussion_parts = []
        rendered_comments = render_comments(
            item.comments, primary_source_type=item.source_type
        )
        if rendered_comments:
            discussion_parts.append(
                f"Community Comments:\n{rendered_comments[:1500]}"
            )

        meta = item.metadata
        if engagement := _engagement(meta):
            discussion_parts.append(f"Engagement: {engagement}")
        if meta.get("discussion_url"):
            discussion_parts.append(f"Discussion: {meta['discussion_url']}")
        if meta.get("community_note"):
            discussion_parts.append(f"Community Note: {meta['community_note']}")
        tracked = len(github_stargazers(item))
        if tracked > 1:
            discussion_parts.append(f"Tracked users who starred this repo: {tracked}")

        discussion_section = "\n".join(discussion_parts) if discussion_parts else ""

        # Generate user prompt
        user_prompt = analysis_user_prompt(item, content_section, discussion_section)

        # Get AI completion
        response = await self.client.complete(
            system=analysis_system_prompt(profile),
            user=user_prompt,
        )

        result, failure = self._validate_analysis_response(response)
        if result is None:
            repair_response = await self.client.complete(
                system=analysis_system_prompt(profile),
                user=(
                    user_prompt
                    + "\n\nYour previous response did not satisfy the output contract "
                    f"({failure}). Analyze the item again and return only the required JSON object."
                ),
                temperature=0,
            )
            result, failure = self._validate_analysis_response(repair_response)

        if result is None:
            logger.warning(
                "Could not parse analysis response for %s after one repair attempt (%s), using defaults",
                item.id,
                failure,
            )
            result = ContentAnalysis(
                score=None,
                reason="Analysis response parse failed",
                summary=item.title,
            )

        item.processing.analysis = result
        return None

    @classmethod
    def _validate_analysis_response(
        cls,
        response: str,
    ) -> tuple[Optional[ContentAnalysis], str]:
        parsed = cls._parse_json_response(response)
        if not isinstance(parsed, dict):
            return None, "response was not a JSON object"
        try:
            result = ContentAnalysis.model_validate(parsed)
        except ValidationError as exc:
            first_error = exc.errors(include_url=False)[0]
            location = ".".join(str(part) for part in first_error["loc"])
            return None, f"invalid field {location or '<root>'}: {first_error['type']}"
        if result.score is None:
            return None, "score is required by the analysis contract"
        return result, ""
