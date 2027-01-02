"""Shared AI utility functions."""

import asyncio
import json
import re
from collections import deque
from typing import Optional


async def gather_ai_tasks(items, process, *, concurrency: int):
    """Run a bounded batch in input order, stopping queued work on fatal errors."""
    if concurrency <= 1:
        return [await process(item) for item in items]

    pending = deque(enumerate(items))
    results = [None] * len(pending)

    async def worker():
        try:
            while pending:
                index, item = pending.popleft()
                results[index] = await process(item)
        except BaseException:
            # Stop dispatch immediately, before gather wakes up to cancel siblings.
            pending.clear()
            raise

    tasks = [asyncio.create_task(worker()) for _ in range(min(concurrency, len(pending)))]
    try:
        await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    return results


def parse_json_response(response: str) -> Optional[dict]:
    """Try multiple strategies to extract a JSON object from an AI response.

    Returns the parsed dict, or None if all strategies fail.
    """
    text = re.sub(r"\A.*^[ \t]*</think>", "", response, flags=re.DOTALL | re.MULTILINE)
    text = text.strip()
    while text.startswith("<think>"):
        _, closing, text = text.partition("</think>")
        if not closing:
            return None
        text = text.lstrip()

    def load_object(candidate: str) -> Optional[dict]:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None

    try:
        return load_object(text)
    except ValueError:
        pass

    # Prefer fenced JSON over examples in the surrounding prose.
    json_fence = re.search(r"```[ \t]*json", text, flags=re.IGNORECASE)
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
    opening = re.compile(r"[\[{]")
    cursor = 0
    while match := opening.search(text, cursor):
        start = match.start()
        try:
            obj, cursor = decoder.raw_decode(text, start)
        except ValueError:
            # Only skip simple, closed prose placeholders like [0-10] or
            # {title}. A quote or nested opener makes the boundary ambiguous.
            closing = "]" if text[start] == "[" else "}"
            cursor = start + 1
            while cursor < len(text) and text[cursor] != closing:
                if text[cursor] in '"[{':
                    return None
                cursor += 1
            if cursor == len(text):
                return None
            cursor += 1
            continue

        if isinstance(obj, dict):
            return obj
        # raw_decode advanced past the entire array, including nested values.

    return None
