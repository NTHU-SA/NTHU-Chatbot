"""
這個目錄包含 LINE Bot webhook 的主要程式碼。
- `routes`: 處理 API 請求，包含 `/callback`（LINE webhook）與 `/ping`
- `handlers`: 聊天室內的 `@` 指令路由
- `middleware`: 安全標頭
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from google.cloud import firestore
from linebot.v3.messaging import AsyncApiClient, AsyncMessagingApi, Configuration
from linebot.v3.webhook import WebhookParser
from loguru import logger

from chatbot.application.services.module_registry import StaticModuleRegistry
from chatbot.application.services.usage_stats import MemoryUsageStats
from chatbot.core.config import Settings
from chatbot.infrastructure.firebase.module_registry import FirestoreModuleRegistry
from chatbot.infrastructure.firebase.usage_stats import FirestoreUsageStats


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    app.state.settings = settings

    database = None
    if settings.bot_store == "memory":
        logger.warning("Using in-memory store (data is NOT persisted)")
        module_registry, usage_stats = StaticModuleRegistry(), MemoryUsageStats()
    else:
        database = firestore.AsyncClient(
            project=settings.google_cloud_project, database=settings.firestore_database
        )
        module_registry = FirestoreModuleRegistry(database)
        usage_stats = FirestoreUsageStats(database)

    try:
        async with AsyncApiClient(
            Configuration(access_token=settings.line_channel_access_token)
        ) as line_client:
            app.state.parser = WebhookParser(settings.line_channel_secret)
            app.state.messaging_api = AsyncMessagingApi(line_client)
            app.state.module_registry = module_registry
            app.state.usage_stats = usage_stats
            yield
    finally:
        if database is not None:
            database.close()


def create_app() -> FastAPI:
    from .middleware import security_headers
    from .routes import base, callback

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.middleware("http")(security_headers)
    app.include_router(base.router)
    app.include_router(callback.router)
    return app
