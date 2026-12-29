"""Adapter that runs headless Claude Code (`claude -p`) on the signed-in Claude plan."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

from .client import AIClient
from .errors import AIProviderUnavailableError
from .tokens import record_usage
from ..models import AIConfig

# The ANTHROPIC_* ones would bill an API account or send the plan login elsewhere;
# the effort one would override --effort.
_DROPPED_ENV = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_EFFORT_LEVEL",
)
_EFFORT = "high"
# Login, billing, permission, model and allowance failures: other items would fail too.
_BLOCKING_STATUSES = {401, 402, 403, 404, 429}
_TIMEOUT_SEC = 600


class ClaudeCodeClient(AIClient):
    def __init__(self, config: AIConfig):
        self.config = config
        self.executable = shutil.which("claude")
        if not self.executable:
            raise AIProviderUnavailableError(
                "Claude Code CLI not found. Install it, then run `claude auth login`."
            )

    async def complete(
        self, system: str, user: str,
        temperature: float | None = None, max_tokens: int | None = None,
    ) -> str:
        # The CLI has no temperature or max_tokens option.
        env = {key: value for key, value in os.environ.items() if key not in _DROPPED_ENV}
        # Prompts carry scraped text: without this, an "@path" in it attaches a local file.
        env["CLAUDE_CODE_DISABLE_ATTACHMENTS"] = "1"

        # An empty cwd keeps project files out; a prompt file avoids argv length limits.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as cwd:
            system_file = Path(cwd, "system.txt")
            system_file.write_text(system, encoding="utf-8")
            process = await asyncio.create_subprocess_exec(
                self.executable, "-p",
                "--model", self.config.model,
                "--effort", _EFFORT,
                "--system-prompt-file", str(system_file),
                "--tools", "", "--strict-mcp-config", "--safe-mode", "--setting-sources", "",
                "--no-session-persistence", "--output-format", "json",
                cwd=cwd, env=env,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                # The fixed first line stops input starting with "/" from running as a command.
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(f"Input:\n{user}".encode("utf-8", "replace")),
                    _TIMEOUT_SEC,
                )
            except asyncio.TimeoutError:
                error = RuntimeError(f"Claude Code did not answer within {_TIMEOUT_SEC} seconds.")
                error.status_code = 504  # lets a provider chain fall back
                raise error from None
            finally:
                # shortcut: kills the direct process only; an npm claude.cmd shim on
                # Windows would leave node running, so kill the tree if that shows up.
                if process.returncode is None:
                    process.kill()
                    await process.wait()

        try:
            data = json.loads(stdout)
            if isinstance(data, list):  # verbose mode returns every event
                data = data[-1]
            failed = data["is_error"]
        except (ValueError, LookupError, TypeError):
            raise AIProviderUnavailableError(
                "Claude Code CLI returned no result: "
                f"{stderr.decode('utf-8', 'replace').strip()[-500:]}"
            ) from None

        text = data.get("result") or ""
        if failed:
            status = data.get("api_error_status")
            message = f"Claude Code request failed: {text or data.get('subtype')}"
            if status in _BLOCKING_STATUSES or "/login" in text:
                raise AIProviderUnavailableError(message)
            error = RuntimeError(message)
            error.status_code = status or 503  # no status means the API was not reached
            raise error

        usage = data.get("usage") or {}
        record_usage(
            "claude-code",
            input_tokens=sum(
                usage.get(key) or 0
                for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
            ),
            output_tokens=usage.get("output_tokens") or 0,
        )
        return text
