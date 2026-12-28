"""Regression tests for the orchestrator failure-notification guard.

When ``DigestPublisher.notify_failure`` itself raises, the original digest
error must still propagate to the caller.
"""

import asyncio
from io import StringIO
from unittest.mock import AsyncMock

import pytest
from rich.console import Console

from src.models import AIConfig, Config, SourcesConfig
from src.orchestrator import HorizonOrchestrator
from src.storage.manager import StorageManager


@pytest.fixture
def orchestrator(tmp_path):
    config = Config(
        ai=AIConfig(provider="openai", model="test", api_key_env="TEST_API_KEY", languages=["zh"]),
        sources=SourcesConfig(),
    )
    return HorizonOrchestrator(
        config, StorageManager(str(tmp_path / "data")),
        console=Console(file=StringIO()),
    )


def test_run_reraises_original_error_when_notify_failure_fails(orchestrator, caplog):
    """notify_failure raising must not mask the original collection error."""
    orchestrator.collector.fetch = AsyncMock(
        side_effect=RuntimeError("collection blew up")
    )
    orchestrator.publisher.notify_failure = AsyncMock(
        side_effect=RuntimeError("webhook down")
    )

    with caplog.at_level("WARNING"):
        with pytest.raises(RuntimeError, match="collection blew up"):
            asyncio.run(orchestrator.run())

    assert any(
        "Failure notification could not be delivered" in record.message
        for record in caplog.records
    )
