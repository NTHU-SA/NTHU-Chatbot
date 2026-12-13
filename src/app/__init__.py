"""
這個目錄包含整個 line bot 的主要程式碼。
- `routes`: 處理 API 請求，包含 `/callback`（LINE webhook）、`/api/*`（LIFF 對話）與 `/ping`
- `handlers`: 聊天室內的 `@` 指令路由
- `auth`: 登入 token 驗證（LIFF 與一般瀏覽器都經 Auth0，身分是 NTHUSA ID）、LINE 綁定的對應、限流
- `middleware`: 安全標頭
LIFF 前端在 repo 根目錄的 `frontend/`，由 Firebase Hosting 提供，透過 CORS 呼叫這裡的 API。
"""

import os
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
from fastapi import FastAPI
from google.cloud import firestore
from linebot.v3.messaging import AsyncApiClient, AsyncMessagingApi, Configuration
from linebot.v3.webhook import WebhookParser
from loguru import logger

from src.app.auth.auth0 import Auth0Authenticator, Auth0Directory
from src.app.auth.rate_limit import RateLimiter
from src.app.auth.service import IdentityService
from src.application.services.chat_store import MemoryChatStore
from src.application.services.departments import DepartmentDirectory
from src.application.services.guest_store import MemoryGuestStore
from src.application.services.module_registry import StaticModuleRegistry
from src.application.services.usage_stats import MemoryUsageStats
from src.application.services.user_store import MemoryUserStore
from src.core.config import Settings, parse_cors_origins
from src.infrastructure.ai.agent_runner import AgentRunner
from src.infrastructure.firebase.chat_store import FirestoreChatStore
from src.infrastructure.firebase.guest_store import FirestoreGuestStore
from src.infrastructure.firebase.module_registry import FirestoreModuleRegistry
from src.infrastructure.firebase.usage_stats import FirestoreUsageStats
from src.infrastructure.firebase.user_store import FirestoreUserStore


async def _fetch_departments():
    from src.utils import nthuapi

    return await nthuapi.get("/directory")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    app.state.settings = settings

    database = None
    reuse_delay = timedelta(seconds=settings.account_reuse_delay_seconds)
    if settings.chat_store == "memory":
        logger.warning("Using in-memory chat store (data is NOT persisted)")
        store, user_store = MemoryChatStore(), MemoryUserStore(reuse_delay)
        module_registry, usage_stats = StaticModuleRegistry(), MemoryUsageStats()
    else:
        database = firestore.AsyncClient(
            project=settings.google_cloud_project, database=settings.firestore_database
        )
        store = FirestoreChatStore(database)
        user_store = FirestoreUserStore(database, reuse_delay)
        module_registry = FirestoreModuleRegistry(database)
        usage_stats = FirestoreUsageStats(database)

    runner = AgentRunner(settings)
    try:
        async with (
            httpx.AsyncClient() as http,
            AsyncApiClient(
                Configuration(access_token=settings.line_channel_access_token)
            ) as line_client,
        ):
            app.state.parser = WebhookParser(settings.line_channel_secret)
            app.state.messaging_api = AsyncMessagingApi(line_client)
            app.state.guest_store = (
                FirestoreGuestStore(database) if database is not None else MemoryGuestStore()
            )
            app.state.guest_limiter = RateLimiter(rate_per_minute=2, burst=4)
            app.state.store = store
            app.state.user_store = user_store
            app.state.module_registry = module_registry
            app.state.usage_stats = usage_stats
            app.state.identity_service = IdentityService(user_store)
            app.state.departments = DepartmentDirectory(_fetch_departments)
            # 登入只有 Auth0 一條路（LIFF 也經 Auth0 的 LINE 連線），provider 名稱即前端
            # X-Auth-Provider 的值。沒設定 Auth0 時 /api 一律 401，webhook 與 /ping 照常運作
            app.state.authenticators = {}
            if not settings.auth0_domain:
                logger.warning("Auth0 is not configured; all /api requests will be rejected")
            else:
                app.state.authenticators["auth0"] = Auth0Authenticator(
                    settings.auth0_domain,
                    settings.auth0_audience,
                    settings.auth0_client_id,
                    http,
                    Auth0Directory(
                        http,
                        settings.auth0_management_domain,
                        settings.auth0_m2m_client_id,
                        settings.auth0_m2m_client_secret,
                        settings.auth0_line_connection,
                    ),
                )
            app.state.rate_limiter = RateLimiter()
            app.state.agent_runner = runner
            await runner.start()
            try:
                yield
            finally:
                await runner.stop()
    finally:
        if database is not None:
            database.close()


def create_app() -> FastAPI:
    from .middleware import add_cors, security_headers
    from .routes import account, base, callback, chat, guest

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.middleware("http")(security_headers)
    # middleware 必須在啟動前掛上，所以直接讀環境變數（與 Settings 用同一個解析函式）
    add_cors(app, parse_cors_origins(os.getenv("CORS_ALLOWED_ORIGINS")))
    app.include_router(base.router)
    app.include_router(callback.router)
    app.include_router(account.router)
    app.include_router(chat.router)
    app.include_router(guest.router)
    return app
