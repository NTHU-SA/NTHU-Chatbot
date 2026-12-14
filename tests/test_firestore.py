"""
Firestore 與儲存介面測試。

部分測試需要 Firestore emulator（`@pytest.mark.firestore`）；沒有 emulator 時仍會驗證單元行為與錯誤處理。
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest
from google.cloud import firestore

from chatbot.application.services.module_registry import StaticModuleRegistry
from chatbot.application.services.usage_stats import (
    FOLLOW,
    MESSAGE,
    POSTBACK,
    UNFOLLOW,
    MemoryUsageStats,
)
from chatbot.infrastructure.firebase.module_registry import FirestoreModuleRegistry
from chatbot.infrastructure.firebase.usage_stats import FirestoreUsageStats

PROJECT = "demo-nthu-chatbot"


# -- 不需要 emulator --
async def test_module_registry_falls_back_on_firestore_error():
    client = Mock()
    doc_ref = Mock()
    doc_ref.get = AsyncMock(side_effect=RuntimeError("private detail"))
    client.collection.return_value.document.return_value = doc_ref
    registry = FirestoreModuleRegistry(client)

    with patch("chatbot.infrastructure.firebase.module_registry.logger") as log:
        assert await registry.is_enabled("bus") is True
    log.warning.assert_called_once_with("Module registry unavailable: {}", "RuntimeError")

    # 快取逾期時若查詢失敗，沿用先前已知的停用狀態
    registry._cache["bus"] = (0.0, False)
    with patch("chatbot.infrastructure.firebase.module_registry.logger"):
        assert await registry.is_enabled("bus") is False


async def test_module_registry_caches_enabled_state():
    client = Mock()
    snapshot = Mock()
    snapshot.to_dict.return_value = {"enabled": False}
    doc_ref = Mock()
    doc_ref.get = AsyncMock(return_value=snapshot)
    client.collection.return_value.document.return_value = doc_ref
    registry = FirestoreModuleRegistry(client)

    assert await registry.is_enabled("bus") is False
    assert await registry.is_enabled("bus") is False
    doc_ref.get.assert_awaited_once_with(field_paths=["enabled"])


async def test_static_module_registry_and_memory_usage_stats():
    registry = StaticModuleRegistry(disabled={"bus"})
    assert not await registry.is_enabled("bus")
    assert await registry.is_enabled("library")

    stats = MemoryUsageStats()
    for event in (MESSAGE, POSTBACK, FOLLOW, UNFOLLOW):
        await stats.record(event)
    await stats.record(MESSAGE)
    await stats.record_module("bus")

    day = stats._day()
    assert stats.counts[(day, MESSAGE)] == 2
    assert stats.counts[(day, POSTBACK)] == 1
    assert stats.counts[(day, FOLLOW)] == 1
    assert stats.counts[(day, UNFOLLOW)] == 1
    assert stats.counts[(day, "modules.bus")] == 1


async def test_firestore_usage_stats_increments_today_document():
    client = Mock()
    document = Mock()
    document.set = AsyncMock()
    client.collection.return_value.document.return_value = document

    stats = FirestoreUsageStats(client)
    await stats.record(MESSAGE)
    await stats.record_module("library")

    expected_day = datetime.now(UTC).strftime("%Y-%m-%d")
    client.collection.assert_called_with("usageStats")
    client.collection.return_value.document.assert_called_with(expected_day)
    assert document.set.await_count == 2
    assert document.set.await_args_list[0].kwargs == {"merge": True}
    assert document.set.await_args_list[1].kwargs == {"merge": True}


# -- 需要 Firestore emulator --
@pytest.fixture
async def db():
    client = firestore.AsyncClient(project=PROJECT)
    yield client
    client.close()


async def doc(db, path) -> dict | None:
    snapshot = await db.document(path).get()
    return snapshot.to_dict() if snapshot.exists else None


@pytest.mark.firestore
async def test_chat_room_usage_is_counted_without_any_ids(db):
    stats = FirestoreUsageStats(db)
    path = f"usageStats/{datetime.now(UTC).strftime('%Y-%m-%d')}"
    before = await doc(db, path) or {}
    await stats.record("messages")
    await stats.record("messages")
    await stats.record_module("bus")
    after = await doc(db, path)
    assert after["messages"] == before.get("messages", 0) + 2
    assert after["modules"]["bus"] == before.get("modules", {}).get("bus", 0) + 1


@pytest.mark.firestore
async def test_module_registry_reads_enabled_flag(db):
    registry = FirestoreModuleRegistry(db)
    module = "test-" + uuid4().hex
    assert await registry.is_enabled(module)  # 文件不存在：預設啟用
    await db.document(f"modules/{module}").set({"enabled": False})
    assert await registry.is_enabled(module)  # 60 秒快取
    registry._cache.clear()
    assert not await registry.is_enabled(module)
