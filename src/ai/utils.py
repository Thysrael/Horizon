"""Shared AI utility functions."""

import asyncio
import json
import re
from typing import Optional


async def gather_ai_tasks(coros):
    """Drain cancelled siblings when a batch cannot continue."""
    tasks = [asyncio.create_task(coro) for coro in coros]
    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


def parse_json_response(response: str) -> Optional[dict]:
    """Try multiple strategies to extract a JSON object from an AI response.

    Returns the parsed dict, or None if all strategies fail.
    """
    text = response.strip()

    def load_object(candidate: str) -> Optional[dict]:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None

    # Strategy 1: direct parse
    try:
        return load_object(text)
    except (json.JSONDecodeError, ValueError):
        pass

    # Strategy 2: extract from ```json ... ``` code block
    if "```json" in text:
        try:
            json_str = text.split("```json")[1].split("```")[0].strip()
            return load_object(json_str)
        except (json.JSONDecodeError, ValueError, IndexError):
            pass

    # Strategy 3: extract from ``` ... ``` code block
    if "```" in text:
        try:
            json_str = text.split("```")[1].split("```")[0].strip()
            return load_object(json_str)
        except (json.JSONDecodeError, ValueError, IndexError):
            pass

    # Strategy 4: decode an object starting at each "{". raw_decode understands
    # JSON strings, so braces inside values don't end the object early, and a
    # brace group in surrounding prose (e.g. "{0-10}") is skipped instead of
    # ending the search.
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            obj, _ = decoder.raw_decode(text, start)
        except ValueError:
            pass
        else:
            if isinstance(obj, dict):
                return obj
        start = text.find("{", start + 1)

    # Strategy 5: regex extraction as last resort
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            return load_object(match.group())
        except (json.JSONDecodeError, ValueError):
            pass

    return None
