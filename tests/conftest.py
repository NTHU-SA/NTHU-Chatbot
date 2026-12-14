"""pytest 共用 fixture。假物件放在 `tests/fakes.py`。"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from chatbot.app import create_app
from chatbot.application.services.module_registry import StaticModuleRegistry
from chatbot.application.services.usage_stats import MemoryUsageStats
from tests.fakes import make_settings


def pytest_collection_modifyitems(config, items):
    """沒有 Firestore emulator 時跳過標記為 firestore 的測試。"""
    if os.getenv("FIRESTORE_EMULATOR_HOST"):
        return
    skip = pytest.mark.skip(reason="Firestore emulator required")
    for item in items:
        if "firestore" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def bot_app():
    """
    不跑 lifespan 的 LINE Bot app。

    直接覆寫 `app.state`，測試可以再替換其中任何一個元件。
    """
    app = create_app()
    app.state.settings = make_settings()
    app.state.module_registry = StaticModuleRegistry()
    app.state.usage_stats = MemoryUsageStats()
    return app


@pytest.fixture
def client(bot_app) -> TestClient:
    return TestClient(bot_app)
