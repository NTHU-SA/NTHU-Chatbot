"""短期訪客對話。一次試用一份文件，沒有會員資料或子集合。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

from src.application.models.chat import Message
from src.application.services.chat_store import now_utc

GUEST_LIMIT = 5
GUEST_LIFETIME = timedelta(days=1)


@dataclass
class GuestSession:
    policy: str
    acceptedAt: datetime
    expiresAt: datetime
    messages: list[Message] = field(default_factory=list, repr=False)
    used: int = 0
    busyUntil: datetime | None = None

    @classmethod
    def start(cls, policy: str) -> GuestSession:
        now = now_utc()
        return cls(policy, now, now + GUEST_LIFETIME)

    @property
    def remaining(self) -> int:
        return GUEST_LIMIT - self.used


class GuestStore(Protocol):
    async def create(self, key: str, session: GuestSession, daily_limit: int) -> bool: ...
    async def get(self, key: str) -> GuestSession | None: ...
    async def replace(self, key: str, before: GuestSession, after: GuestSession) -> bool:
        """若文件已刪除、過期或被其他請求修改，回傳 False。"""
        ...

    async def delete(self, key: str) -> None: ...


class MemoryGuestStore:
    """本機單一事件迴圈，檢查與寫入之間不 await。"""

    def __init__(self):
        self.sessions: dict[str, GuestSession] = {}
        self.day = None
        self.count = 0

    async def create(self, key, session, daily_limit):
        now = now_utc()
        if self.day != now.date():
            self.day, self.count = now.date(), 0
        if self.count >= daily_limit:
            return False
        self.count += 1
        self.sessions = {k: s for k, s in self.sessions.items() if s.expiresAt > now}
        self.sessions[key] = session
        return True

    async def get(self, key):
        session = self.sessions.get(key)
        return session if session and session.expiresAt > now_utc() else None

    async def replace(self, key, before, after):
        if self.sessions.get(key) != before or before.expiresAt <= now_utc():
            return False
        self.sessions[key] = after
        return True

    async def delete(self, key):
        self.sessions.pop(key, None)
