import os
from unittest.mock import patch

import pytest

from chatbot.core.config import Settings

BASE = {
    "LINE_CHANNEL_SECRET": "test-secret",
    "LINE_CHANNEL_ACCESS_TOKEN": "test-token",
    "LIFF_ID": "1234567890-abcdefgh",
}
MEMORY = {**BASE, "BOT_STORE": "memory"}


def load(environment: dict[str, str]) -> Settings:
    with patch.dict(os.environ, environment, clear=True):
        return Settings.from_env()


def test_missing_variables_are_listed_by_name_only():
    with pytest.raises(RuntimeError) as error:
        load({"BOT_STORE": "memory"})
    message = str(error.value)
    assert "LINE_CHANNEL_SECRET" in message
    assert "LINE_CHANNEL_ACCESS_TOKEN" in message
    assert "LIFF_ID" in message
    assert "OPENAI_API_KEY" not in message
    assert "GOOGLE_CLOUD_PROJECT" not in message


def test_firestore_store_requires_project():
    with pytest.raises(RuntimeError, match="GOOGLE_CLOUD_PROJECT"):
        load(BASE)


def test_memory_store_defaults():
    settings = load(MEMORY)
    assert settings.bot_store == "memory"
    assert settings.google_cloud_project is None
    assert settings.firestore_database == "(default)"
    assert settings.liff_url == "https://liff.line.me/1234567890-abcdefgh"


def test_bot_store_parsing_and_chat_store_fallback():
    settings = load({**BASE, "BOT_STORE": "Firestore", "GOOGLE_CLOUD_PROJECT": "demo"})
    assert settings.bot_store == "firestore"
    assert settings.google_cloud_project == "demo"

    # 相容舊環境變數 CHAT_STORE；兩者皆設時以 BOT_STORE 為準
    assert load({**BASE, "CHAT_STORE": "memory"}).bot_store == "memory"
    assert load({**BASE, "BOT_STORE": "memory", "CHAT_STORE": "firestore"}).bot_store == "memory"


@pytest.mark.parametrize("value", ["prod", "(default)", "stage-01"])
def test_firestore_database_is_configurable(value):
    assert load({**MEMORY, "FIRESTORE_DATABASE": value}).firestore_database == value


@pytest.mark.parametrize("value", ["Prod", "a", "has space", "../x", "-bad", "(other)"])
def test_invalid_firestore_database_fails_fast(value):
    with pytest.raises(RuntimeError, match="FIRESTORE_DATABASE"):
        load({**MEMORY, "FIRESTORE_DATABASE": value})


def test_invalid_values_fail_fast():
    with pytest.raises(RuntimeError, match="BOT_STORE"):
        load({**BASE, "BOT_STORE": "redis"})
    with pytest.raises(RuntimeError, match="BOT_STORE"):
        load({**BASE, "CHAT_STORE": "redis"})


def test_secrets_are_not_in_repr():
    text = repr(load(MEMORY))
    assert "test-secret" not in text
    assert "test-token" not in text
