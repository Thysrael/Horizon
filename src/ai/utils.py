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
    text = re.sub(r"\A.*^[ \t]*</think>", "", response, flags=re.DOTALL | re.MULTILINE)
    text = re.sub(r"\A\s*<think>.*?(?:</think>|\Z)", "", text, flags=re.DOTALL).strip()

    def load_object(candidate: str) -> Optional[dict]:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None

    try:
        return load_object(text)
    except ValueError:
        pass

    # Prefer fenced JSON over examples in the surrounding prose.
    json_fence = re.search(r"```[ \t]*json\b", text, flags=re.IGNORECASE)
    if json_fence:
        try:
            return load_object(text[json_fence.end():].partition("```")[0].strip())
        except ValueError:
            pass

    _, found, body = text.partition("```")
    if found:
        try:
            return load_object(body.partition("```")[0].strip())
        except ValueError:
            pass

    # raw_decode understands braces in strings and lets us skip non-JSON
    # brace groups in prose (e.g. "{0-10}").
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

    return None
