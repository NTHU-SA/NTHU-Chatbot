"""測試共用的假物件。所有值都是明顯的假資料，不含任何真實憑證。"""

from __future__ import annotations

from typing import Any

from chatbot.core.config import Settings

TEST_LIFF_ID = "1234567890-abcdefgh"


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "line_channel_secret": "test-secret",
        "line_channel_access_token": "test-token",
        "liff_id": TEST_LIFF_ID,
        "bot_store": "memory",
    }
    values.update(overrides)
    return Settings(**values)
