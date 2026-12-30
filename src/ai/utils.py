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
            cursor = start + 1
            if text[start] == "[":
                # Allow bracketed prose, but don't scan inside a truncated
                # array for an object that looks like a complete answer.
                if re.match(r'\s*(?:[\[{"-]|\d|true|false|null)', text[cursor:]):
                    if re.match(r"[^\[\]{}]*\]", text[cursor:]) is None:
                        return None
                continue
            # Skip prose placeholders such as {0-10}, but never retry inside
            # a broken JSON object: a nested draft could look like the answer.
            if text[start + 1:].lstrip().startswith('"'):
                return None
        else:
            if isinstance(obj, dict):
                return obj
            # A complete array was consumed. Resume after its closing bracket.

    return None
