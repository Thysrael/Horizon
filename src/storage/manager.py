"""Storage manager for configuration and state persistence."""

import json
import re
import shutil
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ..common.environment import getenv
from ..common.files import atomic_write_text
from ..models import RETIRED_SOURCE_TYPES, Config


# Matches ${VAR_NAME} in string config values. Names follow env-var rules
# (ASCII letters, digits, underscore; must not start with a digit).
_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def safe_output_path(root: Path, filename: str) -> Path:
    """Return an output path only when it resolves below root."""
    resolved_root = root.resolve()
    candidate = (resolved_root / filename).resolve()
    if candidate.parent != resolved_root:
        raise ValueError(f"Output path escapes intended root: {candidate}")
    return candidate


def _expand_env_vars(value: Any) -> Any:
    """Recursively expand ``${VAR}`` references inside any string leaves.

    Containers (dicts, lists, tuples) are walked; non-string leaves are
    returned unchanged. Strings with no ``${...}`` tokens are returned
    unchanged. References to unset variables are **left as-is**, so
    ``${MISSING}`` round-trips to ``${MISSING}`` and surfaces as a clear
    downstream error rather than a silent empty string.

    This is intentionally identical to the behaviour ``RSSScraper`` uses
    for RSS feed URLs, so a single ``${VAR}`` convention works everywhere
    in the config (AI ``base_url``, feed URLs, webhook URLs, ...).
    """
    if isinstance(value, str):
        return _ENV_VAR_PATTERN.sub(
            lambda m: getenv(m.group(1), m.group(0)),
            value,
        )
    if isinstance(value, dict):
        return {k: _expand_env_vars(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env_vars(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_expand_env_vars(v) for v in value)
    return value


def _restore_env_refs(new: Any, loaded: Any, raw: Any) -> Any:
    """Put the file's ``${VAR}`` references back where the value did not change.

    ``loaded`` is what the file's ``raw`` values expanded to.
    """
    if isinstance(new, dict) and isinstance(loaded, dict) and isinstance(raw, dict):
        return {k: _restore_env_refs(v, loaded.get(k), raw.get(k)) for k, v in new.items()}
    if isinstance(new, list) and isinstance(loaded, list) and isinstance(raw, list):
        return [_restore_list_item(v, loaded, raw) for v in new]
    if new == loaded and isinstance(raw, str) and _ENV_VAR_PATTERN.search(raw):
        return raw
    return new


def _restore_list_item(item: Any, loaded: list, raw: list) -> Any:
    """Restore references in a list item, which may have moved or been edited."""
    for old, old_raw in zip(loaded, raw):
        if old == item:
            return _restore_env_refs(item, old, old_raw)
    # An edited item equals no old one, so compare its fields with each of them.
    for old, old_raw in zip(loaded, raw):
        item = _restore_env_refs(item, old, old_raw)
    return item


class ConfigError(ValueError):
    """Raised when configuration is missing or invalid."""

    pass


class StorageManager:
    """Manages file-based storage for configuration and state."""

    def __init__(self, data_dir: str = "data", config_path: str | None = None):
        self.data_dir = Path(data_dir)
        self.config_path = Path(config_path) if config_path is not None else self.data_dir / "config.json"
        self.summaries_dir = self.data_dir / "summaries"

        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.summaries_dir.mkdir(parents=True, exist_ok=True)

    def load_config(self) -> Config:
        if not self.config_path.exists():
            raise FileNotFoundError(
                f"Configuration file not found: {self.config_path}\n"
                f"Please create it based on the template in README.md"
            )

        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            raise ConfigError(
                f"Invalid JSON in configuration file: {self.config_path}\n" f"Error: {e}"
            ) from e

        # Expand ${VAR} references in every string value before pydantic
        # validation. Keeps credentials / private endpoints / tenant IDs
        # out of the JSON file so it is safe to commit to a public repo.
        data = _expand_env_vars(data)

        try:
            return Config.model_validate(data)
        except ValidationError as e:
            raise ConfigError(
                f"Configuration validation failed for {self.config_path}\n"
                f"Details: {e}"
            ) from e

    def save_config(self, config: Config, backup: bool = True) -> Path:
        """Save configuration to config.json, optionally backing up the existing file.

        ``${VAR}`` references in the existing file are kept, so that saving a
        loaded config does not write the expanded secrets into it.

        Args:
            config: The Config object to save.
            backup: If True and config.json exists, copy it to config.json.bak first.

        Returns:
            Path to the saved config file.

        Raises:
            ConfigError: If the existing file is not a valid config. It is left
                as it is, because its references could not be kept.
        """
        self.config_path.parent.mkdir(parents=True, exist_ok=True)

        data = config.model_dump(mode="json")
        # Keep explicitly configured legacy sections, but don't add retired
        # sources to new configurations or reintroduce ones the user removed.
        for name in RETIRED_SOURCE_TYPES:
            if name in data.get("sources", {}) and name not in config.sources.model_fields_set:
                del data["sources"][name]
        if self.config_path.exists():
            loaded = self.load_config().model_dump(mode="json")
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            data = _restore_env_refs(data, loaded, raw)

        if backup and self.config_path.exists():
            shutil.copy2(self.config_path, self.config_path.with_suffix(".json.bak"))

        content = json.dumps(data, indent=2, ensure_ascii=False)
        atomic_write_text(self.config_path, f"{content}\n")

        return self.config_path

    def save_daily_summary(
        self, date: str, markdown: str, language: str = "en", *, profile: str | None = None,
    ) -> Path:
        suffix = f"{profile}-{language}" if profile else language
        filename = f"horizon-{date}-{suffix}.md"
        filepath = safe_output_path(self.summaries_dir, filename)

        atomic_write_text(filepath, markdown)

        return filepath

    def load_subscribers(self) -> list:
        """Loads the list of email subscribers."""
        subscribers_path = self.data_dir / "subscribers.json"
        if not subscribers_path.exists():
            return []

        try:
            with open(subscribers_path, "r", encoding="utf-8") as f:
                subscribers = json.load(f)
        except (json.JSONDecodeError, UnicodeError) as exc:
            raise ConfigError(f"Invalid subscriber file: {subscribers_path}") from exc
        if not isinstance(subscribers, list) or any(not isinstance(address, str) for address in subscribers):
            raise ConfigError(f"Invalid subscriber list: {subscribers_path}; expected a list of strings")
        return subscribers

    def add_subscriber(self, email_addr: str):
        """Adds a new subscriber email."""
        subscribers = self.load_subscribers()
        if email_addr not in subscribers:
            subscribers.append(email_addr)
            self._save_subscribers(subscribers)

    def remove_subscriber(self, email_addr: str):
        """Removes a subscriber email."""
        subscribers = self.load_subscribers()
        if email_addr in subscribers:
            subscribers.remove(email_addr)
            self._save_subscribers(subscribers)

    def _save_subscribers(self, subscribers: list):
        """Helper to save subscribers list."""
        subscribers_path = self.data_dir / "subscribers.json"
        atomic_write_text(subscribers_path, json.dumps(subscribers, indent=2))
