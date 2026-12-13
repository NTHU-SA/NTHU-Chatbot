"""
應用程式設定。

所有機密（LINE token、OpenAI 金鑰）只從環境變數讀取：本機用 git-ignored 的 `.env`，
Cloud Run 由 Secret Manager 注入。這裡不提供任何機密的預設值，設定錯誤時在啟動階段直接失敗。
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field

from src.core.privacy import PRIVACY_POLICY_VERSION

DEFAULT_MCP_TOOLS = (
    "search_campus",
    "get_bus_schedule",
    "search_courses",
    "get_announcements",
    "find_dining",
    "get_library_info",
    "get_newsletters",
    "get_energy_usage",
)

DEFAULT_CHUMEI_MCP_TOOLS = (
    "get_site_info",
    "search_events",
    "get_event",
    "search_orgs",
    "get_org",
    "get_subscribe_urls",
)

CHAT_STORES = ("firestore", "memory")

# 只接受 https 網域（本機開發可用 http://localhost / 127.0.0.1），不接受萬用字元、路徑或結尾斜線
_ORIGIN = re.compile(
    r"^(https://[a-z0-9-]+(\.[a-z0-9-]+)+|http://(localhost|127\.0\.0\.1))(:\d{1,5})?$"
)


_DOMAIN = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
# Firestore 資料庫 ID：(default) 或 4–63 字元的小寫英數與連字號
_DATABASE = re.compile(r"^(\(default\)|[a-z][a-z0-9-]{2,61}[a-z0-9])$")


def _database(value: str | None) -> str:
    database = (value or "").strip() or "(default)"
    if not _DATABASE.match(database):
        raise RuntimeError("Invalid FIRESTORE_DATABASE")
    return database


def _domains(value: str | None) -> tuple[str, ...]:
    """網路搜尋允許的網域（逗號分隔）；只接受裸網域，子網域自動包含。"""
    domains = _csv((value or "").lower(), ("nthu.edu.tw",))
    invalid = [domain for domain in domains if not _DOMAIN.match(domain)]
    if invalid:
        raise RuntimeError("Invalid WEB_SEARCH_DOMAINS entry: " + ", ".join(invalid))
    return domains


def parse_cors_origins(value: str | None) -> tuple[str, ...]:
    """
    解析 `CORS_ALLOWED_ORIGINS`（逗號分隔）。

    格式不符時啟動失敗：寧可擋下也不要意外放行其他網站呼叫 API。
    """
    origins = tuple(item.strip().lower() for item in (value or "").split(",") if item.strip())
    invalid = [origin for origin in origins if not _ORIGIN.match(origin)]
    if invalid:
        raise RuntimeError("Invalid CORS_ALLOWED_ORIGINS entry: " + ", ".join(invalid))
    return origins


_AUTH0_VARIABLES = ("AUTH0_DOMAIN", "AUTH0_AUDIENCE", "AUTH0_CLIENT_ID")
_CLIENT_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _auth0() -> tuple[str | None, str | None, str | None]:
    """
    Auth0（一般瀏覽器登入）：三個值都設定才啟用，全部留空則停用；只設定一部分時啟動失敗。

    都是公開值（網域、API identifier、SPA 的 client ID），不含任何機密。
    """
    values = [(os.getenv(name) or "").strip() for name in _AUTH0_VARIABLES]
    if not any(values):
        return None, None, None
    missing = [name for name, value in zip(_AUTH0_VARIABLES, values, strict=True) if not value]
    if missing:
        raise RuntimeError("Missing environment variables: " + ", ".join(missing))
    domain, audience, client_id = values
    domain = domain.lower()
    if not _DOMAIN.match(domain):
        raise RuntimeError(
            "Invalid AUTH0_DOMAIN, expected a bare host name such as auth.example.com"
        )
    if not _CLIENT_ID.match(client_id):
        raise RuntimeError("Invalid AUTH0_CLIENT_ID")
    if len(audience) > 200:
        raise RuntimeError("Invalid AUTH0_AUDIENCE")
    return domain, audience, client_id


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int, *, minimum: int = 1) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        parsed = int(value)
    except ValueError:
        raise RuntimeError(f"Invalid integer for {name}") from None
    if parsed < minimum:
        raise RuntimeError(f"Invalid {name}, expected an integer >= {minimum}")
    return parsed


def _float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        parsed = float(value)
    except ValueError:
        raise RuntimeError(f"Invalid number for {name}") from None
    if not math.isfinite(parsed) or parsed <= 0:
        raise RuntimeError(f"Invalid {name}, expected a finite number > 0")
    return parsed


def transport_enabled() -> bool:
    return _bool(os.getenv("TRANSPORT_ENABLED"), False)


def _csv(value: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if value is None or value.strip() == "":
        return default
    return tuple(item.strip() for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    # LINE Messaging API channel（機密）
    line_channel_secret: str = field(repr=False)
    line_channel_access_token: str = field(repr=False)
    # LIFF（聊天室按鈕開啟的網頁；登入經 Auth0，後端不需要 LINE Login channel）
    liff_id: str
    # LLM（任何 OpenAI 相容端點）
    openai_api_key: str = field(repr=False)
    openai_base_url: str | None = None
    openai_model: str = "gpt-6-luna"
    openai_use_responses_api: bool = False
    # 串流模型的思考摘要給前端（僅 reasoning 模型 + Responses API 有效）
    reasoning_summary: bool = False
    # MCP
    mcp_server_url: str = "https://api.nthusa.tw/mcp"
    mcp_allowed_tools: tuple[str, ...] = DEFAULT_MCP_TOOLS
    mcp_timeout_seconds: float = 30.0
    chumei_mcp_enabled: bool = True
    chumei_mcp_server_url: str = "https://chumei.observe.tw/mcp"
    chumei_mcp_allowed_tools: tuple[str, ...] = DEFAULT_CHUMEI_MCP_TOOLS
    # 會員登入使用 Auth0，後端以唯讀 Management API 取得 LINE 綁定。
    auth0_domain: str | None = None
    auth0_audience: str | None = None
    auth0_client_id: str | None = None
    auth0_management_domain: str | None = None
    auth0_m2m_client_id: str | None = None
    auth0_m2m_client_secret: str | None = field(default=None, repr=False)
    auth0_line_connection: str = "line"
    # LIFF 前端（Firebase Hosting）的網域；API 只允許這些網域跨站呼叫
    cors_allowed_origins: tuple[str, ...] = ()
    # 隱私權政策版本（單一來源在 src/core/privacy.py）；改版後使用者需重新同意才能使用 AI 對話
    privacy_policy_version: str = PRIVACY_POLICY_VERSION
    # 儲存
    chat_store: str = "firestore"
    google_cloud_project: str | None = None
    # 同一個 GCP 專案裡 staging 與 prod 各用一個 Firestore 資料庫
    firestore_database: str = "(default)"
    # 限制
    history_window: int = 10
    history_message_chars: int = 1500
    max_tool_output_chars: int = 6000
    max_message_chars: int = 2000
    max_output_tokens: int = 2000
    max_output_chars: int = 8000
    daily_message_limit: int = 100
    guest_daily_sessions: int = 100
    # 刪除資料後要等幾秒才能以同一個 NTHUSA ID 重新開始（見 REUSE_AFTER_DELETION）。
    # 正式環境維持預設；staging 可設 0 方便反覆測試，代價是刪除前還在進行的請求可能寫進新帳號
    account_reuse_delay_seconds: int = 600
    max_agent_turns: int = 8
    # 每則訊息最多幾次外部工具呼叫（MCP + 網路搜尋 + 網頁內文）
    max_tool_calls_per_message: int = 6
    # 網路搜尋（只在官方 OpenAI Responses API 下可用；限定網域）
    web_search_enabled: bool = False
    web_search_model: str | None = None
    web_search_domains: tuple[str, ...] = ("nthu.edu.tw",)
    max_web_searches_per_message: int = 2
    tool_result_preview_chars: int = 500

    @property
    def liff_url(self) -> str:
        return f"https://liff.line.me/{self.liff_id}"

    @classmethod
    def from_env(cls) -> Settings:
        """
        從環境變數建立設定。

        缺少必要變數時只列出變數名稱，不會印出任何值。
        """
        chat_store = (os.getenv("CHAT_STORE") or "firestore").strip().lower()
        if chat_store not in CHAT_STORES:
            raise RuntimeError("Invalid CHAT_STORE, expected one of: " + ", ".join(CHAT_STORES))

        required = [
            "LINE_CHANNEL_SECRET",
            "LINE_CHANNEL_ACCESS_TOKEN",
            "LIFF_ID",
            "OPENAI_API_KEY",
        ]
        if chat_store == "firestore":
            required.append("GOOGLE_CLOUD_PROJECT")
        missing = [name for name in required if not os.getenv(name)]
        if missing:
            raise RuntimeError("Missing environment variables: " + ", ".join(missing))

        auth0_domain, auth0_audience, auth0_client_id = _auth0()
        management = os.getenv("AUTH0_MANAGEMENT_DOMAIN", "").strip().lower()
        machine = os.getenv("AUTH0_M2M_CLIENT_ID", "").strip()
        secret = os.getenv("AUTH0_M2M_CLIENT_SECRET", "").strip()
        connection = os.getenv("AUTH0_LINE_CONNECTION", "line").strip()
        if auth0_domain:
            if not _DOMAIN.fullmatch(management):
                raise RuntimeError("Missing or invalid AUTH0_MANAGEMENT_DOMAIN")
            if not _CLIENT_ID.fullmatch(machine) or machine == auth0_client_id:
                raise RuntimeError("Missing or invalid AUTH0_M2M_CLIENT_ID")
            if not secret:
                raise RuntimeError("Missing AUTH0_M2M_CLIENT_SECRET")
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", connection):
                raise RuntimeError("Invalid AUTH0_LINE_CONNECTION")
        return cls(
            line_channel_secret=os.environ["LINE_CHANNEL_SECRET"],
            line_channel_access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN"],
            liff_id=os.environ["LIFF_ID"],
            openai_api_key=os.environ["OPENAI_API_KEY"],
            openai_base_url=os.getenv("OPENAI_BASE_URL") or None,
            openai_model=os.getenv("OPENAI_MODEL") or "gpt-6-luna",
            openai_use_responses_api=_bool(os.getenv("OPENAI_USE_RESPONSES_API"), False),
            reasoning_summary=_bool(os.getenv("REASONING_SUMMARY"), False),
            mcp_server_url=os.getenv("MCP_SERVER_URL") or "https://api.nthusa.tw/mcp",
            mcp_allowed_tools=_csv(os.getenv("MCP_ALLOWED_TOOLS"), DEFAULT_MCP_TOOLS),
            mcp_timeout_seconds=_float("MCP_TIMEOUT_SECONDS", 30.0),
            chumei_mcp_enabled=_bool(os.getenv("CHUMEI_MCP_ENABLED"), True),
            chumei_mcp_server_url=os.getenv("CHUMEI_MCP_SERVER_URL")
            or "https://chumei.observe.tw/mcp",
            chumei_mcp_allowed_tools=_csv(
                os.getenv("CHUMEI_MCP_ALLOWED_TOOLS"), DEFAULT_CHUMEI_MCP_TOOLS
            ),
            auth0_domain=auth0_domain,
            auth0_audience=auth0_audience,
            auth0_client_id=auth0_client_id,
            auth0_management_domain=management or None,
            auth0_m2m_client_id=machine or None,
            auth0_m2m_client_secret=secret or None,
            auth0_line_connection=connection,
            cors_allowed_origins=parse_cors_origins(os.getenv("CORS_ALLOWED_ORIGINS")),
            chat_store=chat_store,
            google_cloud_project=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
            firestore_database=_database(os.getenv("FIRESTORE_DATABASE")),
            history_window=_int("HISTORY_WINDOW", 10),
            history_message_chars=_int("HISTORY_MESSAGE_CHARS", 1500),
            max_tool_output_chars=_int("MAX_TOOL_OUTPUT_CHARS", 6000),
            max_message_chars=_int("MAX_MESSAGE_CHARS", 2000),
            max_output_tokens=_int("MAX_OUTPUT_TOKENS", 2000),
            max_output_chars=_int("MAX_OUTPUT_CHARS", 8000),
            guest_daily_sessions=_int("GUEST_DAILY_SESSIONS", 100, minimum=0),
            daily_message_limit=_int("DAILY_MESSAGE_LIMIT", 100, minimum=0),
            account_reuse_delay_seconds=_int("ACCOUNT_REUSE_DELAY_SECONDS", 600, minimum=0),
            max_agent_turns=_int("MAX_AGENT_TURNS", 8),
            max_tool_calls_per_message=_int("MAX_TOOL_CALLS_PER_MESSAGE", 6),
            web_search_enabled=_bool(os.getenv("WEB_SEARCH_ENABLED"), False),
            web_search_model=os.getenv("WEB_SEARCH_MODEL") or None,
            web_search_domains=_domains(os.getenv("WEB_SEARCH_DOMAINS")),
            max_web_searches_per_message=_int("MAX_WEB_SEARCHES_PER_MESSAGE", 2),
            tool_result_preview_chars=_int("TOOL_RESULT_PREVIEW_CHARS", 500, minimum=0),
        )
