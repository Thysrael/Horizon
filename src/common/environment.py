"""Task-local workspace settings for embedded Horizon runs."""

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar


_workspace: ContextVar[Mapping[str, str]] = ContextVar("horizon_environment", default={})


def getenv(key: str, default=None):
    """Read explicit process settings first, then the current workspace."""
    return os.environ.get(key, _workspace.get().get(key, default))


@contextmanager
def workspace_environment(values: Mapping[str, str]) -> Iterator[None]:
    token = _workspace.set(values)
    try:
        yield
    finally:
        _workspace.reset(token)
