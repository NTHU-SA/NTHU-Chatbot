"""訪客僅能操作自己的短期對話，沒有會員 API 的權限。"""

import hashlib
import re
import secrets
from dataclasses import replace
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from src.app.auth.dependencies import _bearer_token
from src.app.routes.chat import (
    AGENT_DEADLINE_SECONDS,
    _retried_message,
    chat_response,
    message_text,
)
from src.application.models.chat import ConsentRequest, Message, SendMessageRequest
from src.application.services.chat_store import new_id, now_utc
from src.application.services.guest_store import GuestSession, GuestStore

router = APIRouter(prefix="/api/guest", tags=["guest"])


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _guests(request: Request) -> GuestStore:
    if "auth0" not in request.app.state.authenticators:
        raise HTTPException(401, "login not configured")
    return request.app.state.guest_store


async def _session(request: Request, token: str = Depends(_bearer_token)):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise HTTPException(401, "invalid guest token")
    key = _key(token)
    session = await _guests(request).get(key)
    if not session:
        raise HTTPException(401, "guest session expired")
    if not request.app.state.rate_limiter.allow(key):
        raise HTTPException(429, "slow down")
    return key, session


@router.post("", status_code=201)
async def start_guest(body: ConsentRequest, request: Request, response: Response):
    store = _guests(request)
    settings = request.app.state.settings
    if body.version != settings.privacy_policy_version:
        raise HTTPException(409, "policy version changed")
    if not request.app.state.guest_limiter.allow(
        request.client.host if request.client else "unknown"
    ):
        raise HTTPException(429, "slow down")
    session = GuestSession.start(body.version)
    token = secrets.token_urlsafe(32)
    if not await store.create(_key(token), session, settings.guest_daily_sessions):
        raise HTTPException(
            429, {"code": "guest_unavailable", "message": "今日訪客名額已滿，請登入。"}
        )
    response.headers["Cache-Control"] = "no-store"
    return {"token": token, "remaining": session.remaining}


@router.get("")
async def resume_guest(response: Response, pair=Depends(_session)):
    _, session = pair
    response.headers["Cache-Control"] = "no-store"
    return {"remaining": session.remaining, "messages": session.messages, "version": session.policy}


@router.delete("", status_code=204)
async def delete_guest(request: Request, pair=Depends(_session)):
    key, _ = pair
    await _guests(request).delete(key)


@router.post("/messages")
async def send_guest(body: SendMessageRequest, request: Request, pair=Depends(_session)):
    key, session = pair
    settings = request.app.state.settings
    store = _guests(request)
    if session.policy != settings.privacy_policy_version:
        raise HTTPException(409, {"code": "policy_stale", "message": "請重新開啟頁面確認政策。"})
    text = message_text(body, settings)
    if session.remaining <= 0:
        raise HTTPException(
            429, {"code": "guest_quota", "message": "訪客額度已用完，請登入後繼續。"}
        )
    now = now_utc()
    conflict = HTTPException(409, {"code": "guest_busy", "message": "請等上一則回覆完成。"})
    if session.busyUntil and session.busyUntil > now:
        raise conflict
    history = session.messages
    retried = _retried_message(history, body.retry_of, text)
    message = retried or Message(id=new_id(), role="user", content=text, created_at=now)
    if retried:
        history = history[:-1]
    reserved = replace(
        session,
        used=session.used + 1,
        messages=[*history, message],
        busyUntil=now + timedelta(seconds=AGENT_DEADLINE_SECONDS + 10),
    )
    # 先原子扣額度再呼叫模型。重試也計一次，刪除後不允許串流把資料寫回。
    if not await store.replace(key, session, reserved):
        raise conflict

    saved = False

    async def save_reply(data):
        nonlocal saved
        reply = Message(
            id=new_id(),
            role="assistant",
            content=data["content"][: settings.max_output_chars],
            created_at=now_utc(),
        )
        completed = replace(reserved, busyUntil=None, messages=[*reserved.messages, reply])
        saved = await store.replace(key, reserved, completed)
        if not saved:
            raise RuntimeError("guest session no longer available")
        return reply

    async def finish():
        if not saved:
            await store.replace(key, reserved, replace(reserved, busyUntil=None))

    return chat_response(
        request.app.state.agent_runner,
        history[-settings.history_window :],
        text,
        None,
        {"id": message.id, "remaining": reserved.remaining},
        save_reply,
        finish,
    )
