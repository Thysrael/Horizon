import asyncio
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError

from src.models import SourcesConfig, TelegramConfig
from src.scrapers import telegram


NOW = datetime(2026, 3, 12, 12, tzinfo=timezone.utc)
SINCE = NOW - timedelta(hours=2)


def test_groups_count_as_targets_and_validate_public_names():
    cfg = SourcesConfig(telegram={"groups": [{"group": "@Dev_News"}, {"group": "quiet", "enabled": False}]})
    assert cfg.enabled_target_counts()["telegram"] == 1
    assert cfg.telegram.groups[0].group == "dev_news"
    for name in ("", "-1001234", "https://t.me/+invite", "a/b", "me", "123456789", "@@name"):
        with pytest.raises(ValidationError):
            TelegramConfig(groups=[{"group": name}])
    with pytest.raises(ValidationError):
        TelegramConfig(groups=[{"group": "dev_news", "fetch_limit": 0}])


def fetch(monkeypatch, config, client):
    create = Mock(return_value=client)
    monkeypatch.setattr(telegram, "_group_client", create)
    scraper = telegram.TelegramScraper(TelegramConfig(**config), AsyncMock())
    return asyncio.run(scraper.fetch(SINCE)), create


def client_with(messages):
    client = AsyncMock()
    client.is_user_authorized.return_value = True
    client.get_entity.return_value = SimpleNamespace(megagroup=True, left=False, username="Dev_News")

    async def history(entity, limit):
        for message in messages[:limit]:
            yield message

    client.iter_messages = Mock(side_effect=history)
    return client


def test_group_history_respects_the_window_and_does_not_copy_sender_data(monkeypatch):
    messages = [
        SimpleNamespace(id=9, date=NOW, raw_text="Protected", noforwards=True),
        SimpleNamespace(id=8, date=NOW, raw_text="  New release\n\nDetails  ", sender_id=777),
        SimpleNamespace(id=7, date=NOW, raw_text=" "),
        SimpleNamespace(id=6, date=SINCE, raw_text="On the boundary"),
        SimpleNamespace(id=5, date=SINCE - timedelta(seconds=1), raw_text="Too old"),
    ]
    client = client_with(messages)
    config = {"groups": [{"group": "dev_news", "category": "dev", "profile": "auto", "fetch_limit": 8}]}
    result, create = fetch(monkeypatch, config, client)
    assert result.status == "success"
    assert [i.id for i in result.items] == ["telegram:dev_news:8", "telegram:dev_news:6"]
    first = result.items[0]
    assert first.title == "New release"
    assert first.author == "dev_news"
    assert str(first.url) == "https://t.me/dev_news/8"
    assert first.profile == "auto" and first.metadata["category"] == "dev"
    assert "sender_id" not in first.metadata
    create.assert_called_once_with()
    client.get_entity.assert_awaited_once_with("@dev_news")
    client.iter_messages.assert_called_once_with(client.get_entity.return_value, limit=8)
    client.disconnect.assert_awaited_once()


def test_no_group_client_for_disabled_targets_or_plain_channels(monkeypatch):
    for config in ({}, {"enabled": False, "groups": [{"group": "dev_news"}]},
                   {"groups": [{"group": "dev_news", "enabled": False}]}):
        result, create = fetch(monkeypatch, config, None)
        create.assert_not_called()
        assert result.status == "empty"


def test_bad_group_preserves_the_others_and_never_echoes_session_errors(monkeypatch):
    client = client_with([SimpleNamespace(id=8, date=NOW, raw_text="New release")])
    client.get_entity.side_effect = [
        RuntimeError("sensitive details"),
        SimpleNamespace(megagroup=False, left=False, username="broadcast"),
        SimpleNamespace(megagroup=True, left=True, username="unjoined"),
        SimpleNamespace(megagroup=True, left=False, username="dev_news"),
    ]
    config = {"groups": [{"group": name} for name in ("broken", "broadcast", "unjoined", "dev_news")]}
    result, create = fetch(monkeypatch, config, client)
    assert result.status == "partial_failure"
    assert len(result.items) == 1
    assert set(result.failures) == {"broken", "broadcast", "unjoined"}
    assert "sensitive" not in str(result.failures)
    client.iter_messages.assert_called_once()
    create.assert_called_once()
    client.disconnect.assert_awaited_once()


def test_an_expired_session_does_not_try_interactive_login(monkeypatch):
    client = client_with([])
    client.is_user_authorized.return_value = False
    result, _ = fetch(monkeypatch, {"groups": [{"group": "dev_news"}]}, client)
    assert result.status == "failure"
    assert "session" in result.failures["dev_news"].lower()
    client.start.assert_not_called()
    client.get_entity.assert_not_called()
    client.disconnect.assert_awaited_once()


@pytest.mark.parametrize("username, protected", [(None, False), ("renamed", False), ("dev_news", True)])
def test_private_renamed_and_protected_groups_are_not_read(monkeypatch, username, protected):
    client = client_with([])
    client.get_entity.return_value = SimpleNamespace(
        megagroup=True, left=False, username=username, noforwards=protected
    )
    result, _ = fetch(monkeypatch, {"groups": [{"group": "dev_news"}]}, client)
    assert result.status == "failure"
    client.iter_messages.assert_not_called()


def test_missing_optional_client_does_not_block_channel_previews(monkeypatch):
    monkeypatch.setitem(sys.modules, "telethon", None)
    config = TelegramConfig(channels=[{"channel": "updates"}], groups=[{"group": "dev_news"}])
    scraper = telegram.TelegramScraper(config, AsyncMock())
    preview = AsyncMock(return_value=[])
    monkeypatch.setattr(scraper, "_fetch_channel", preview)
    result = asyncio.run(scraper.fetch(SINCE))
    assert result.status == "partial_failure"
    assert result.successful == 1
    assert "telegram extra" in result.failures["dev_news"]
    preview.assert_awaited_once()


def test_connection_failures_are_sanitized_and_disconnected(monkeypatch):
    client = client_with([])
    client.connect.side_effect = RuntimeError("private account details")
    result, _ = fetch(monkeypatch, {"groups": [{"group": "dev_news"}, {"group": "other"}]}, client)
    assert result.status == "failure"
    assert set(result.failures) == {"dev_news", "other"}
    assert "private" not in str(result.failures)
    client.disconnect.assert_awaited_once()
