"""
應用程式設定。

所有機密（LINE token、channel secret）只從環境變數讀取：本機用 git-ignored 的 `.env`，
Cloud Run 由 Secret Manager 注入。這裡不提供任何機密的預設值，設定錯誤時在啟動階段直接失敗。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

STORE_BACKENDS = ("firestore", "memory")

# Firestore 資料庫 ID：(default) 或 4–63 字元的小寫英數與連字號
_DATABASE = re.compile(r"^(\(default\)|[a-z][a-z0-9-]{2,61}[a-z0-9])$")


def _database(value: str | None) -> str:
    database = (value or "").strip() or "(default)"
    if not _DATABASE.match(database):
        raise RuntimeError("Invalid FIRESTORE_DATABASE")
    return database


@dataclass(frozen=True)
class Settings:
    # LINE Messaging API channel（機密）
    line_channel_secret: str = field(repr=False)
    line_channel_access_token: str = field(repr=False)
    # LIFF（聊天室按鈕開啟的網頁）
    liff_id: str
    # 儲存
    bot_store: str = "firestore"
    google_cloud_project: str | None = None
    # 同一個 GCP 專案裡 staging 與 prod 各用一個 Firestore 資料庫
    firestore_database: str = "(default)"

    @property
    def liff_url(self) -> str:
        return f"https://liff.line.me/{self.liff_id}"

    @classmethod
    def from_env(cls) -> Settings:
        """
        從環境變數建立設定。

        缺少必要變數時只列出變數名稱，不會印出任何值。
        """
        bot_store = (
            (os.getenv("BOT_STORE") or os.getenv("CHAT_STORE") or "firestore").strip().lower()
        )
        if bot_store not in STORE_BACKENDS:
            raise RuntimeError("Invalid BOT_STORE, expected one of: " + ", ".join(STORE_BACKENDS))

        required = [
            "LINE_CHANNEL_SECRET",
            "LINE_CHANNEL_ACCESS_TOKEN",
            "LIFF_ID",
        ]
        if bot_store == "firestore":
            required.append("GOOGLE_CLOUD_PROJECT")
        missing = [name for name in required if not os.getenv(name)]
        if missing:
            raise RuntimeError("Missing environment variables: " + ", ".join(missing))

        return cls(
            line_channel_secret=os.environ["LINE_CHANNEL_SECRET"],
            line_channel_access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN"],
            liff_id=os.environ["LIFF_ID"],
            bot_store=bot_store,
            google_cloud_project=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
            firestore_database=_database(os.getenv("FIRESTORE_DATABASE")),
        )
