"""AI-powered source recommendation for the setup wizard."""

import asyncio
from typing import List, Dict

from ..ai.client import create_ai_client
from ..ai.utils import parse_json_response
from ..models import AIConfig
from .prompts import RECOMMEND_SYSTEM, RECOMMEND_USER
from .sources import SETUP_SOURCE_TYPES, build_source_config, source_key


# The wizard accepts user feeds from presets, but the AI prompt only asks for communities.
_SUPPORTED_SOURCE_TYPES = SETUP_SOURCE_TYPES - {"reddit_user"}


async def get_ai_recommendations(
    ai_config: AIConfig,
    interests: str,
    existing_sources: List[Dict],
) -> List[Dict]:
    """Ask AI to recommend additional sources beyond presets.

    Args:
        ai_config: AI configuration for creating the client.
        interests: User's interest description.
        existing_sources: Already-selected sources (for dedup context).

    Returns:
        List of recommended source dicts with origin="ai".

    Raises:
        Exception: If the AI client cannot be created or the request fails.
    """
    client = create_ai_client(ai_config)

    # Format existing sources for the prompt
    existing_lines = []
    for src in existing_sources:
        desc = src.get("description", src.get("type", "unknown"))
        existing_lines.append(f"  - [{src.get('type', '?')}] {desc}")
    existing_str = "\n".join(existing_lines) if existing_lines else "  (none)"

    user_prompt = RECOMMEND_USER.format(
        interests=interests,
        existing_sources=existing_str,
    )

    response = await client.complete(
        system=RECOMMEND_SYSTEM,
        user=user_prompt,
    )

    result = parse_json_response(response)
    if not isinstance(result, dict):
        return []

    sources = result.get("sources")
    if not isinstance(sources, list):
        return []

    # Keep malformed model output from breaking the optional setup step.
    recommendations = []
    seen = {source_key(src) for src in existing_sources}
    for src in sources:
        if not isinstance(src, dict):
            continue
        source_type = src.get("type")
        if not isinstance(source_type, str) or source_type not in _SUPPORTED_SOURCE_TYPES:
            continue
        config = src.get("config")
        if not isinstance(config, dict):
            continue
        if not isinstance(src.get("description", ""), str):
            continue
        try:
            model = build_source_config(source_type, config)
        except ValueError:
            continue
        key = source_key(model)
        if key in seen:
            continue
        seen.add(key)
        recommendations.append({**src, "origin": "ai"})

    return recommendations


def get_ai_recommendations_sync(
    ai_config: AIConfig,
    interests: str,
    existing_sources: List[Dict],
) -> List[Dict]:
    """Synchronous wrapper for get_ai_recommendations."""
    return asyncio.run(get_ai_recommendations(ai_config, interests, existing_sources))
