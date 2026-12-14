import asyncio
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from google.cloud import firestore
from httpx import ASGITransport, AsyncClient

from src.application.services.chat_store import now_utc
from src.application.services.guest_store import GuestSession
from src.infrastructure.firebase.guest_store import FirestoreGuestStore
from tests.fakes import AUTH, make_settings, parse_sse

GUEST = "/api/guest"


def start(client):
    response = client.post(GUEST, json={"version": "1"})
    assert response.status_code == 201
    assert response.json()["remaining"] == 5
    assert response.headers["cache-control"] == "no-store"
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_guests_are_isolated_and_limited(client, chat_app, runner):
    assert client.post(GUEST, json={"version": "6"}).status_code == 409
    assert client.get(GUEST, headers=AUTH).status_code == 401
    guest = start(client)
    assert client.get("/api/me", headers=guest).status_code == 401
    assert client.get("/api/sessions", headers=guest).status_code == 401
    assert client.post(GUEST + "/messages", json={"text": " "}, headers=guest).status_code == 422
    for i in range(5):
        response = client.post(GUEST + "/messages", json={"text": "hello"}, headers=guest)
        events = parse_sse(response.text)
        assert events[0][1]["remaining"] == 4 - i
        assert events[-1][0] == "done"
        assert len(runner.streams[-1][0]) == i * 2
        assert runner.contexts[-1] is None
    res = client.post(GUEST + "/messages", json={"text": "six"}, headers=guest)
    assert res.status_code == 429 and res.json()["detail"]["code"] == "guest_quota"
    assert len(runner.streams) == 5
    assert not chat_app.state.user_store.users
    assert len(client.get(GUEST, headers=guest).json()["messages"]) == 10
    assert not client.get(GUEST, headers=start(client)).json()["messages"]
    assert client.delete(GUEST, headers=guest).status_code == 204
    assert client.get(GUEST, headers=guest).status_code == 401


def test_retry_policy_expiry_and_daily_cap(client, chat_app, runner):
    chat_app.state.settings = make_settings(guest_daily_sessions=1)
    guest = start(client)
    assert client.post(GUEST, json={"version": "1"}).status_code == 429
    runner.fail = True
    response = client.post(GUEST + "/messages", json={"text": "hello"}, headers=guest)
    receipt = parse_sse(response.text)[0][1]
    runner.fail = False
    res = client.post(
        GUEST + "/messages", json={"text": "hello", "retry_of": receipt["id"]}, headers=guest
    )
    assert parse_sse(res.text)[0][1]["remaining"] == 3
    assert len(client.get(GUEST, headers=guest).json()["messages"]) == 2
    chat_app.state.settings = make_settings(privacy_policy_version="2")
    assert client.post(GUEST + "/messages", json={"text": "hi"}, headers=guest).status_code == 409
    session = next(iter(chat_app.state.guest_store.sessions.values()))
    session.expiresAt = now_utc() - timedelta(seconds=1)
    assert client.get(GUEST, headers=guest).status_code == 401


@pytest.mark.firestore
async def test_guest_firestore_concurrency_and_deletion():
    db = firestore.AsyncClient(project="demo-nthu-chatbot")
    store = FirestoreGuestStore(db)
    key = uuid4().hex
    before = GuestSession.start("1")
    try:
        assert await store.create(key, before, 100000)
        after = replace(before, used=1, busyUntil=now_utc())
        results = await asyncio.gather(*(store.replace(key, before, after) for _ in range(5)))
        assert sum(results) == 1
        assert await store.get(key) == after
        await store.delete(key)
        assert not await store.replace(key, after, before)
        assert await store.get(key) is None
    finally:
        db.close()


@pytest.mark.firestore
async def test_guest_message_round_trip_in_firestore(chat_app):
    db = firestore.AsyncClient(project="demo-nthu-chatbot")
    chat_app.state.guest_store = FirestoreGuestStore(db)
    chat_app.state.settings = make_settings(guest_daily_sessions=100000)
    try:
        async with AsyncClient(
            transport=ASGITransport(app=chat_app), base_url="http://test"
        ) as client:
            session = await client.post(GUEST, json={"version": "1"})
            client.headers["Authorization"] = "Bearer " + session.json()["token"]
            for i in range(5):
                response = await client.post(GUEST + "/messages", json={"text": f"你好{i}"})
                assert parse_sse(response.text)[-1][0] == "done"
            data = (await client.get(GUEST)).json()
            assert data["remaining"] == 0
            assert len(data["messages"]) == 10
            assert data["messages"][-2]["content"] == "你好4"
            assert (await client.post(GUEST + "/messages", json={"text": "6"})).status_code == 429
            assert (await client.delete(GUEST)).status_code == 204
    finally:
        db.close()


def test_guest_agent_has_no_personalisation_tools():
    from src.infrastructure.ai.agent_runner import AgentRunner
    from src.infrastructure.ai.personal_tools import PERSONAL_TOOLS

    runner = AgentRunner(make_settings())
    assert not set(PERSONAL_TOOLS).intersection(tool.name for tool in runner._guest_agent.tools)
    assert set(PERSONAL_TOOLS).issubset(tool.name for tool in runner._agent.tools)
