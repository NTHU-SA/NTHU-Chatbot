import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from linebot.v3.messaging import ApiException
from linebot.v3.webhook import WebhookParser

from src.app import create_app
from src.app.handlers.postbacks import decode, encode
from src.app.routes.callback import MODULE_DISABLED_MESSAGE
from src.application.models.identity import AccountDisabledError
from src.application.services.chat_store import MemoryChatStore
from src.application.services.module_registry import StaticModuleRegistry
from src.application.services.usage_stats import MemoryUsageStats
from src.application.services.user_store import MemoryUserStore
from tests.fakes import TEST_LIFF_ID, TEST_USR, make_settings

LIFF_BASE = f"https://liff.line.me/{TEST_LIFF_ID}"
PROCESS_MESSAGE = "src.app.routes.callback.command_handler.process_message"


@pytest.fixture
def webhook_app():
    app = create_app()
    app.state.settings = make_settings()
    app.state.parser = WebhookParser("test-secret")
    app.state.messaging_api = AsyncMock()
    app.state.user_store = AsyncMock()
    app.state.identity_service = AsyncMock()
    # 預設：這個 LINE 已綁定 NTHUSA ID
    app.state.identity_service.find_line_user.return_value = TEST_USR
    app.state.module_registry = StaticModuleRegistry()
    app.state.usage_stats = MemoryUsageStats()
    return app


@pytest.fixture
def post(webhook_app):
    """以正確簽章送出 webhook 事件。"""
    client = TestClient(webhook_app)

    def send(events):
        body = json.dumps({"destination": "bot", "events": events})
        signature = base64.b64encode(
            hmac.new(b"test-secret", body.encode(), hashlib.sha256).digest()
        ).decode()
        return client.post("/callback", content=body, headers={"X-Line-Signature": signature})

    send.client = client
    return send


def event(source=None, event_id="event-1", text="Question", kind="message"):
    payload = {
        "type": kind,
        "timestamp": 1,
        "mode": "active",
        "webhookEventId": event_id,
        "deliveryContext": {"isRedelivery": False},
        "replyToken": "reply-" + event_id,
        "source": source or {"type": "user", "userId": "user-1"},
    }
    if kind == "message":
        payload["message"] = {
            "type": "text",
            "id": "message-1",
            "text": text,
            "quoteToken": "quote-1",
        }
    elif kind == "follow":
        payload["follow"] = {"isUnblocked": False}
    return payload


def replied_messages(app, index=0):
    call = app.state.messaging_api.reply_message.call_args_list[index]
    return call.args[0].messages


def counted(app) -> dict[str, int]:
    """今天的匿名統計（欄位 → 次數）。"""
    return {field: count for (_, field), count in app.state.usage_stats.counts.items()}


def assert_nothing_stored_per_user(app):
    """聊天室只累計總數：不寫入任何個人資料（綁定了也一樣）。"""
    assert app.state.user_store.mock_calls == []


def test_signature_required_and_validated_before_processing(post, webhook_app):
    assert post.client.post("/callback", json={}).status_code == 400
    assert (
        post.client.post("/callback", json={}, headers={"X-Line-Signature": "invalid"}).status_code
        == 400
    )
    webhook_app.state.identity_service.find_line_user.assert_not_awaited()


def test_free_text_replies_liff_button_with_question(post, webhook_app):
    assert post([event(text="機器學習的課")]).status_code == 200
    webhook_app.state.identity_service.find_line_user.assert_awaited_once_with("user-1")
    assert_nothing_stored_per_user(webhook_app)
    assert counted(webhook_app) == {"messages": 1}
    (message,) = replied_messages(webhook_app)
    assert message.type == "flex"
    uri = message.contents.footer.contents[0].action.uri
    # 泡泡以 webhook event id 綁定對話，並帶入 URL 編碼後的問題
    assert uri.startswith(LIFF_BASE + "?s=event-1&q=")
    assert "%E6%A9%9F%E5%99%A8" in uri  # url-encoded 機器
    webhook_app.state.messaging_api.show_loading_animation.assert_not_awaited()


def test_group_text_gets_liff_button_without_question(post, webhook_app):
    post([event({"type": "group", "groupId": "group-1", "userId": "user-1"})])
    (message,) = replied_messages(webhook_app)
    assert message.type == "flex"
    assert message.contents.footer.contents[0].action.uri == LIFF_BASE + "?lang=zh"
    webhook_app.state.messaging_api.show_loading_animation.assert_not_awaited()
    webhook_app.state.messaging_api.get_rich_menu_id_of_user.assert_not_awaited()
    # 群組發言者沒有和 bot 建立關係：不查詢、不寫入任何使用者資料
    webhook_app.state.identity_service.find_line_user.assert_not_awaited()
    assert_nothing_stored_per_user(webhook_app)
    assert counted(webhook_app) == {"messages": 1}


def test_command_uses_command_handler_and_loading_animation(post, webhook_app):
    with patch(PROCESS_MESSAGE, new=AsyncMock(return_value="Command answer")) as process:
        assert post([event(text="@公車")]).status_code == 200
    process.assert_awaited_once_with("@公車", TEST_USR, run=ANY)
    loading = webhook_app.state.messaging_api.show_loading_animation.await_args.args[0]
    assert loading.chat_id == "user-1"
    (message,) = replied_messages(webhook_app)
    assert message.text == "Command answer"
    assert counted(webhook_app) == {"messages": 1, "modules.bus": 1}
    assert_nothing_stored_per_user(webhook_app)


def test_unbound_line_user_gets_the_same_service_and_nothing_is_created(post, webhook_app):
    """聊天室不需要登入：沒綁定 NTHUSA ID 的人一樣能用指令，只是不會有任何個人資料。"""
    webhook_app.state.identity_service.find_line_user.return_value = None
    with patch(PROCESS_MESSAGE, new=AsyncMock(return_value="Command answer")) as process:
        assert post([event(text="@公車")]).status_code == 200
    process.assert_awaited_once_with("@公車", None, run=ANY)
    webhook_app.state.messaging_api.show_loading_animation.assert_awaited_once()
    assert replied_messages(webhook_app)[0].text == "Command answer"
    assert counted(webhook_app) == {"messages": 1, "modules.bus": 1}
    assert_nothing_stored_per_user(webhook_app)


def test_disabled_module_replies_fixed_message(post, webhook_app):
    webhook_app.state.module_registry = StaticModuleRegistry(disabled={"bus"})
    with patch(PROCESS_MESSAGE, new=AsyncMock()) as process:
        post([event(text="@公車")])
    process.assert_not_awaited()
    (message,) = replied_messages(webhook_app)
    assert message.text == MODULE_DISABLED_MESSAGE
    assert counted(webhook_app) == {"messages": 1}


def test_a_quest_task_respects_the_disabled_switch_of_the_feature_it_runs(post, webhook_app):
    """新手任務轉跑的指令也要經過停用檢查：停用中的功能不執行，任務也不打勾。"""
    webhook_app.state.module_registry = StaticModuleRegistry(disabled={"library"})
    payload = event(kind="postback")
    payload["postback"] = {"data": encode("onboarding.task", "zh", n="library", done="bus")}
    with patch("src.modules.library.library.nthuapi.get", new=AsyncMock()) as library_api:
        assert post([payload]).status_code == 200
    library_api.assert_not_awaited()
    notice, card = replied_messages(webhook_app)
    assert notice.text == MODULE_DISABLED_MESSAGE
    assert card.contents.footer.contents[0].action.data == encode(
        "onboarding.task", "zh", n="library", done="bus"
    )
    assert counted(webhook_app) == {"postbacks": 1, "modules.onboarding": 1}


def test_a_quest_task_counts_the_feature_it_runs(post, webhook_app):
    payload = event(kind="postback")
    payload["postback"] = {"data": encode("onboarding.task", "zh", n="bus")}
    assert post([payload]).status_code == 200
    assert counted(webhook_app) == {"postbacks": 1, "modules.onboarding": 1, "modules.bus": 1}


def test_disabled_account_gets_no_reply(post, webhook_app):
    webhook_app.state.identity_service.find_line_user.side_effect = AccountDisabledError("x")
    assert post([event(text="@公車")]).status_code == 200
    webhook_app.state.messaging_api.reply_message.assert_not_awaited()


@pytest.mark.parametrize("text", ["說明", "help", "？"])
def test_help_keyword_routes_to_help_command(post, text):
    with patch(PROCESS_MESSAGE, new=AsyncMock(return_value="help")) as process:
        post([event(text=text)])
    process.assert_awaited_once_with(
        "@說明 lang=en" if text == "help" else "@說明", TEST_USR, run=ANY
    )


def test_help_command_renders_usage_bubble(post, webhook_app):
    with patch.dict(os.environ, {"LIFF_ID": TEST_LIFF_ID}):
        post([event(text="@說明")])
    (message,) = replied_messages(webhook_app)
    assert message.type == "flex"
    assert message.alt_text == "清華校園情報員使用說明"
    assert message.contents.header.contents[0].wrap is True
    assert message.contents.footer.contents[0].action.uri == LIFF_BASE + "?lang=zh"
    body_text = str(message.contents.body.contents)
    assert "@公車" in body_text
    assert "@開發者" not in body_text
    assert "@說明" not in body_text


def test_follow_sends_the_quest_welcome_and_stores_nothing(post, webhook_app):
    """加好友送雙語問候和語言選單。進度編在按鈕裡，不留個人紀錄。"""
    assert post([event(kind="follow")]).status_code == 200
    assert counted(webhook_app) == {"follows": 1}
    assert_nothing_stored_per_user(webhook_app)
    greeting, card = replied_messages(webhook_app)
    assert greeting.type == "text" and card.type == "flex"
    assert "清華校園情報員" in greeting.text
    assert "NTHU Student Association" in greeting.text
    assert [b.action.data for b in card.contents.body.contents[0].contents] == [
        encode("onboarding.start", lang) for lang in ("zh", "en")
    ]


def test_welcome_greets_by_name_using_the_line_user_id(post, webhook_app):
    """要用 LINE userId 查名字 —— 內部 id LINE 不認得，傳錯會永遠查不到。"""
    webhook_app.state.messaging_api.get_profile.return_value = SimpleNamespace(display_name="小明")
    assert post([event(kind="follow")]).status_code == 200
    webhook_app.state.messaging_api.get_profile.assert_awaited_once_with("user-1")
    greeting, _card = replied_messages(webhook_app)
    assert greeting.text.startswith("小明，初次見面")


@pytest.mark.parametrize(
    "failure", [ApiException(status=500), TimeoutError(), ValueError("malformed profile")]
)
def test_welcome_still_goes_out_when_the_profile_cannot_be_read(post, webhook_app, failure):
    webhook_app.state.messaging_api.get_profile.side_effect = failure
    assert post([event(kind="follow")]).status_code == 200
    greeting, _card = replied_messages(webhook_app)
    assert greeting.text.startswith("嗨！初次見面")


def test_share_postback_returns_working_friend_and_share_links(post, webhook_app):
    from templates.messages.friend_message import ADD_FRIEND_URL, SHARE_URL

    payload = event(kind="postback")
    payload["postback"] = {"data": encode("magic.share", "zh")}
    assert post([payload]).status_code == 200
    messages = replied_messages(webhook_app)
    assert [message.type for message in messages] == ["text", "flex"]
    actions = messages[1].contents.footer.contents
    assert actions[0].action.uri == SHARE_URL
    assert actions[1].action.uri == ADD_FRIEND_URL


def test_unfollow_is_only_counted(post, webhook_app):
    unfollow = event(kind="unfollow")
    unfollow.pop("replyToken")
    assert post([unfollow]).status_code == 200
    assert counted(webhook_app) == {"unfollows": 1}
    assert_nothing_stored_per_user(webhook_app)


def test_failure_is_sanitized_and_next_event_still_runs(post, webhook_app):
    webhook_app.state.identity_service.find_line_user.side_effect = [
        RuntimeError("secret-value"),
        TEST_USR,
    ]
    assert post([event(), event(event_id="event-2")]).status_code == 200
    assert webhook_app.state.messaging_api.reply_message.await_count == 2
    first = webhook_app.state.messaging_api.reply_message.call_args_list[0].args[0]
    assert first.reply_token == "reply-event-1"
    assert "secret-value" not in first.messages[0].text
    assert replied_messages(webhook_app, 1)[0].type == "flex"


def test_loading_failure_does_not_block_command(post, webhook_app):
    webhook_app.state.messaging_api.show_loading_animation.side_effect = ApiException(status=503)
    with patch(PROCESS_MESSAGE, new=AsyncMock(return_value="Command answer")):
        post([event(text="@公車")])
    webhook_app.state.messaging_api.reply_message.assert_awaited_once()


# -- app lifecycle --
LIFECYCLE_ENVIRONMENT = {
    "OPENAI_API_KEY": "test-key",
    "LINE_CHANNEL_ACCESS_TOKEN": "test-token",
    "LINE_CHANNEL_SECRET": "test-secret",
    "LIFF_ID": TEST_LIFF_ID,
}


@pytest.fixture
def lifecycle_mocks():
    """替換 Firestore client 與 AgentRunner，避免啟動時連到外部服務。"""
    with (
        patch("src.app.firestore.AsyncClient") as database,
        patch("src.app.AgentRunner") as runner_cls,
    ):
        runner_cls.return_value.start = AsyncMock()
        runner_cls.return_value.stop = AsyncMock()
        yield database, runner_cls.return_value


def test_memory_store_startup_skips_firestore_and_manages_runner(lifecycle_mocks):
    database, runner = lifecycle_mocks
    environment = {**LIFECYCLE_ENVIRONMENT, "CHAT_STORE": "memory"}
    with patch.dict(os.environ, environment, clear=True):
        app = create_app()
        with TestClient(app) as client:
            assert client.get("/ping").json() == {"message": "pong"}
            assert isinstance(app.state.store, MemoryChatStore)
            assert isinstance(app.state.user_store, MemoryUserStore)
            assert app.state.authenticators == {}  # 沒設定 Auth0：/api 一律 401
            assert app.state.agent_runner is runner
            runner.start.assert_awaited_once()
            runner.stop.assert_not_awaited()
        runner.stop.assert_awaited_once()
    database.assert_not_called()


def test_auth0_is_the_only_authenticator(lifecycle_mocks):
    environment = {
        **LIFECYCLE_ENVIRONMENT,
        "CHAT_STORE": "memory",
        "AUTH0_MANAGEMENT_DOMAIN": "tenant.example.test",
        "AUTH0_M2M_CLIENT_ID": "readonlyClient",
        "AUTH0_M2M_CLIENT_SECRET": "fake-secret",
        "AUTH0_DOMAIN": "auth.example.test",
        "AUTH0_AUDIENCE": "https://chat.example.test/api",
        "AUTH0_CLIENT_ID": "chatClientId123",
    }
    with patch.dict(os.environ, environment, clear=True):
        app = create_app()
        with TestClient(app):
            assert set(app.state.authenticators) == {"auth0"}
            assert isinstance(app.state.usage_stats, MemoryUsageStats)


def test_firestore_store_startup_wires_and_closes_client(lifecycle_mocks):
    database, _ = lifecycle_mocks
    environment = {
        **LIFECYCLE_ENVIRONMENT,
        "CHAT_STORE": "firestore",
        "GOOGLE_CLOUD_PROJECT": "demo-nthu-chatbot",
    }
    with patch.dict(os.environ, environment, clear=True):
        app = create_app()
        with TestClient(app):
            database.assert_called_once_with(project="demo-nthu-chatbot", database="(default)")
            assert app.state.store._db is database.return_value
    database.return_value.close.assert_called_once()


def test_missing_configuration_fails_startup():
    with (
        patch.dict(os.environ, {}, clear=True),
        pytest.raises(RuntimeError, match="Missing environment variables"),
        TestClient(create_app()),
    ):
        pass


def test_rich_menu_missing_assets_does_not_call_line(tmp_path):
    from scripts import rich_menu

    with (
        patch.object(rich_menu, "ApiClient") as api_client,
        patch.object(rich_menu.configuration, "access_token", "test-token"),
        patch.object(
            rich_menu, "rich_menu_list", [{"richmenu_image": Path(tmp_path) / "missing.png"}]
        ),
        pytest.raises(FileNotFoundError),
    ):
        rich_menu.set_rich_menu()
    api_client.assert_not_called()


@pytest.mark.parametrize("data", ["menu-main", "menu-more"])
def test_rich_menu_switch_postbacks_are_ignored_quietly(post, webhook_app, data):
    switch = event(kind="postback")
    switch["postback"] = {"data": data}
    with patch("src.app.routes.callback.logger") as log:
        assert post([switch]).status_code == 200
    webhook_app.state.messaging_api.reply_message.assert_not_awaited()
    log.warning.assert_not_called()


def test_unlinked_bilingual_transport_through_signed_webhook(post, webhook_app, monkeypatch):
    from src.modules.bus.transport import tdx

    monkeypatch.setenv("TRANSPORT_ENABLED", "true")
    monkeypatch.setattr(tdx, "bus_arrivals", AsyncMock(return_value=[]))
    webhook_app.state.identity_service.find_line_user.return_value = None

    def tap(data):
        p = event(kind="postback")
        p["postback"] = {"data": data}
        assert post([p]).status_code == 200
        return replied_messages(webhook_app, -1)[-1].to_dict()

    def quick(card, index):
        return card["quickReply"]["items"][index]["action"]["data"]

    menu = tap("v=1&a=transport.open&lang=en")
    coach = tap(menu["contents"]["body"]["contents"][2]["action"]["data"])
    # 兩個方向在同一則訊息的兩張卡上，滑動切換，不再需要「切換方向」按鈕。
    headings = [card["header"]["contents"][1]["text"] for card in coach["contents"]["contents"]]
    assert headings == ["To Taipei Bus Station", "To Hsinchu Bus Station"]
    refreshed = tap(quick(coach, 0))
    assert refreshed == coach
    assert tap(quick(refreshed, -1)) == menu
    assert tap(encode("transport.open", "zh"))["altText"] == "校園交通"
    reverse = tap(encode("transport.coach", "en", direction=0))
    assert [card["header"]["contents"][1]["text"] for card in reverse["contents"]["contents"]] == [
        "To Hsinchu Bus Station",
        "To Taipei Bus Station",
    ]
    assert tap("v=2&a=transport.open&lang=en")["text"].startswith("Invalid button")
    assert tap("v=1&a=transport.fake&lang=zh")["text"].startswith("按鈕資料無效")
    assert tap("v=1&a=transport.coach&lang=en&direction=all")["text"].startswith("Invalid button")


@pytest.mark.parametrize(
    ("status", "silent"), [("SUCCESS", True), ("RICHMENU_ALIAS_ID_NOTFOUND", False)]
)
def test_switch_result(post, webhook_app, status, silent):
    p = event(kind="postback")
    p["postback"] = {
        "data": "menu-more-en&from=en",
        "params": {"status": status, "newRichMenuAliasId": "menu-more-en"},
    }
    post([p])
    if silent:
        webhook_app.state.messaging_api.reply_message.assert_not_awaited()
    else:
        assert "switch failed" in replied_messages(webhook_app)[0].text


def postback_event(data, event_id="event-1", source=None):
    payload = event(kind="postback", event_id=event_id, source=source)
    payload["postback"] = {"data": data}
    return payload


def response_actions(node):
    if isinstance(node, dict):
        if node.get("type") == "postback":
            yield node
        for child in node.values():
            yield from response_actions(child)
    elif isinstance(node, list):
        for child in node:
            yield from response_actions(child)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_registered_features_round_trip_with_the_real_dispatcher(
    post, webhook_app, monkeypatch, lang
):
    from src.infrastructure.transport.tdx import TransportUnavailable
    from src.modules.bus import transport
    from src.utils import nthuapi

    building = "教學大樓 A&B = Food Court"
    place = "社團空間 Main Hall ＋ O’Neil_space_分館"
    api_calls = []
    restaurant = {
        "area": building,
        "area_en": "Teaching Building",
        "name": "Cafe 記憶",
        "note": "原始備註",
        "schedule": {"saturday": "09:00–12:00"},
        "image": None,
    }
    locations = [
        {"name": place, "name_en": "Student Club Room", "latitude": 24.79, "longitude": 120.99}
    ]

    async def get(path, params=None, **_kwargs):
        api_calls.append((path, params))
        if path == "/dining":
            return [
                {
                    "building": building,
                    "building_en": "Teaching Building",
                    "restaurants": [restaurant],
                }
            ]
        if path == "/locations":
            return locations
        if path == "/libraries/spaces":
            return [{"zonename": "總館", "count": 0}]
        if path == "/libraries/rss/news":
            return [{"title": "原始消息", "pubDate": "2026-10-04"}] * 11
        if path == "/buses/stops":
            return [{"name": "北校門口"}]
        if path == "/buses/schedule":
            return []
        if path == "/announcements":
            return []
        raise AssertionError(path)

    monkeypatch.setattr(nthuapi, "get", get)
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(side_effect=TransportUnavailable))
    monkeypatch.setenv("TRANSPORT_ENABLED", "true")
    monkeypatch.setenv("LIFF_ID", TEST_LIFF_ID)
    webhook_app.state.identity_service.find_line_user.return_value = None

    def tap(payload):
        before = webhook_app.state.messaging_api.reply_message.await_count
        assert post([postback_event(payload)]).status_code == 200
        assert webhook_app.state.messaging_api.reply_message.await_count == before + 1
        messages = replied_messages(webhook_app, -1)
        for item in response_actions([entry.to_dict() for entry in messages]):
            spec = decode(item["data"])
            if spec.action != "onboarding.start":
                assert spec.lang == lang
        return messages

    def open_feature(key, **params):
        return tap(encode(key, lang, **params))

    def action(messages, name, **params):
        for item in response_actions([entry.to_dict() for entry in messages]):
            spec = decode(item["data"])
            if spec.action == name and params.items() <= spec.params.items():
                return item
        raise AssertionError((name, params))

    def follow(messages, name, **params):
        return tap(action(messages, name, **params)["data"])

    traffic = open_feature("transport.open")
    shuttle = follow(traffic, "transport.shuttle")
    stops = follow(shuttle, "shuttle.stops", direction="up")
    arrivals = follow(stops, "shuttle.arrivals", stop="north")
    refresh = action(arrivals, "shuttle.arrivals", stop="north")
    assert "displayText" not in refresh
    tap(refresh["data"])
    timetable = follow(arrivals, "shuttle.timetable")
    follow(timetable, "shuttle.arrivals", day="weekend")
    assert any(
        params and params.get("day") == "weekend" and params["stop"] == "北校門口"
        for path, params in api_calls
        if path == "/buses/schedule"
    )
    follow(arrivals, "transport.open")
    notices = follow(shuttle, "shuttle.notices")
    assert ("No matching announcements" if lang == "en" else "還沒找到") in notices[0].text
    follow(notices, "transport.shuttle")
    for key in ("shuttle.main_map", "shuttle.nanda_map"):
        maps = follow(shuttle, key)
        assert [item.type for item in maps] == ["image", "image"]
        follow(maps, "transport.shuttle")

    city = follow(traffic, "transport.city")
    city_stop = follow(city, "transport.city", stop="nanda")
    city_results = follow(city_stop, "transport.city", stop="nanda")
    back = next(
        item
        for item in response_actions([entry.to_dict() for entry in city_results])
        if decode(item["data"]).action == "transport.city" and not decode(item["data"]).params
    )
    city = tap(back["data"])
    follow(city, "transport.open")
    for key in ("transport.coach", "transport.bike"):
        results = follow(traffic, key)
        follow(results, "transport.open")

    campus_notices = open_feature("info.open")
    assert [m.type for m in campus_notices] == ["text", "flex"]
    assert action(campus_notices, "info.jobs")["displayText"] == (
        "Who’s hiring on campus?" if lang == "en" else "最近校內哪裡在徵人呀？"
    )
    for key in ("info.jobs", "info.arts"):
        follow(follow(campus_notices, key), "info.open")
    assert len(open_feature("affair.open")[-1].contents.body.contents) == 5

    map_menu = open_feature("map.open")
    map_place = place if lang == "zh" else "Student Club Room"
    map_action = action(map_menu, "map.location", query=map_place)
    assert map_action["label"] == map_place[:20]
    location = follow(map_menu, "map.location", query=map_place)
    assert ("/locations", {"name": map_place, "fuzzy": True}) in api_calls
    assert location[0].title == ("Student Club Room" if lang == "en" else place)
    assert location[0].address == ("Student Club Room" if lang == "en" else place)
    follow(location, "map.open")

    library = open_feature("library.open")
    spaces = follow(library, "library.spaces")
    follow(spaces, "library.spaces")
    follow(spaces, "library.open")
    news = follow(library, "library.news", page="1")
    assert [m.type for m in news] == ["text", "flex", "flex"]
    assert "原始消息" in str(news[1].to_dict())
    second_page = follow(news, "library.news", page="2")
    follow(second_page, "library.news", page="1")
    follow(second_page, "library.open")
    follow(open_feature("library.news", page="3"), "library.open")

    dining = open_feature("dining.open")
    directory = follow(dining, "dining.directory")
    restaurants = follow(directory, "dining.building", building_name=building)
    assert ("/dining", {"building_name": building}) in api_calls
    follow(restaurants, "dining.directory")
    follow(follow(dining, "dining.random"), "dining.random")
    days = follow(dining, "dining.days")
    follow(follow(days, "dining.weekend", schedule="saturday"), "dining.days")

    magic = open_feature("magic.open")
    for key in ("magic.story", "magic.fortune", "magic.share"):
        follow(follow(magic, key), "magic.open")
    help_card = open_feature("help.open")
    assert help_card[0].contents.footer.contents[0].action.uri == LIFF_BASE + f"?lang={lang}"
    follow(follow(help_card, "menu.open"), "map.open")
    welcome = follow(help_card, "onboarding.open")
    choices = {
        decode(b.action.data).lang: b.action.data
        for b in welcome[-1].contents.body.contents[0].contents
    }
    assert set(choices) == {"zh", "en"}
    quest = tap(choices[lang])
    assert ("checklist" if lang == "en" else "新手任務進度") in quest[-1].alt_text
    first = follow(quest, "onboarding.task", n="bus")
    assert first[-1].quick_reply is not None
    follow(first, "shuttle.stops", direction="down")
    second = follow(first, "onboarding.task", n="library", done="bus")
    assert [m.type for m in second] == ["text", "flex", "flex"]
    assert second[1].quick_reply is None
    assert [decode(b.action.data).action for b in second[2].quick_reply.items] == [
        "library.spaces",
        "library.open",
    ]
    last = follow(second, "onboarding.task", n="dining", done="bus,library")
    assert ("Campus Pro" if lang == "en" else "清華通") in last[-1].text
    webhook_app.state.module_registry = StaticModuleRegistry(disabled={"library"})
    retry = follow(first, "onboarding.task", n="library", done="bus")
    assert action(retry, "onboarding.task", n="library", done="bus")
    assert retry[0].text == (
        "This feature is temporarily unavailable." if lang == "en" else MODULE_DISABLED_MESSAGE
    )
    assert_nothing_stored_per_user(webhook_app)
    webhook_app.state.messaging_api.get_rich_menu_id_of_user.assert_not_awaited()


def test_linked_menu_sets_text_follow_and_switch_failure_language(post, webhook_app):
    from urllib.parse import parse_qs, urlsplit

    api = webhook_app.state.messaging_api
    api.get_rich_menu_id_of_user.return_value = SimpleNamespace(rich_menu_id="richmenu-fake")
    api.get_rich_menu.return_value = SimpleNamespace(name="menu-more-en:migration-id")
    api.get_profile.return_value = SimpleNamespace(display_name="小明")
    assert (
        post([event(text="Where is 清齋?", event_id="s-id"), event(kind="follow")]).status_code
        == 200
    )
    (card,) = replied_messages(webhook_app)
    assert card.alt_text == "Ask the campus assistant"
    uri = card.contents.footer.contents[0].action.uri
    assert parse_qs(urlsplit(uri).query) == {"s": ["s-id"], "q": ["Where is 清齋?"], "lang": ["en"]}
    greeting, task = replied_messages(webhook_app, 1)
    assert greeting.text.startswith("Nice to meet you, 小明!")
    assert "清華校園情報員" in greeting.text
    assert task.alt_text == "選擇語言 · Language"
    p = postback_event("menu-more&from=en")
    p["postback"]["params"] = {"status": "RICHMENU_ALIAS_ID_NOTFOUND"}
    assert post([p]).status_code == 200
    assert "Menu switch failed" in replied_messages(webhook_app, -1)[0].text

    api.get_rich_menu_id_of_user.reset_mock()
    assert (
        post(
            [
                event(text="@新手 lang=en"),
                event(text="help"),
                postback_event("v=1&a=help.open&lang=zh"),
            ]
        ).status_code
        == 200
    )
    assert "Language" in replied_messages(webhook_app, -3)[-1].alt_text
    assert "help" in replied_messages(webhook_app, -2)[0].alt_text
    assert "使用說明" in replied_messages(webhook_app, -1)[0].alt_text
    api.get_rich_menu_id_of_user.assert_not_awaited()
    api.link_rich_menu_id_to_user.assert_not_awaited()


async def test_concurrent_webhooks_and_events_keep_their_own_locale(webhook_app, monkeypatch):
    import asyncio

    from httpx import ASGITransport, AsyncClient

    from src.core.locale import current_locale
    from src.utils import nthuapi

    both_started = asyncio.Event()
    observed = []

    async def get(_path, **_kwargs):
        locale = current_locale.get()
        observed.append(locale)
        if len(observed) == 2:
            both_started.set()
        await asyncio.wait_for(both_started.wait(), 2)
        assert current_locale.get() == locale
        return []

    monkeypatch.setattr(nthuapi, "get", get)
    api = webhook_app.state.messaging_api
    webhook_app.state.identity_service.find_line_user.return_value = None

    async def send(client, payloads):
        body = json.dumps({"destination": "bot", "events": payloads})
        signature = base64.b64encode(
            hmac.new(b"test-secret", body.encode(), hashlib.sha256).digest()
        ).decode()
        return await client.post("/callback", content=body, headers={"X-Line-Signature": signature})

    async with AsyncClient(
        transport=ASGITransport(app=webhook_app), base_url="http://test"
    ) as client:
        results = await asyncio.gather(
            send(
                client,
                [
                    postback_event(encode("library.spaces", "en"), "en"),
                    event(text="?", event_id="fallback"),
                ],
            ),
            send(
                client,
                [
                    postback_event(encode("library.spaces", "zh"), "zh"),
                    postback_event(encode("onboarding.start", "en"), "later"),
                ],
            ),
        )
    assert all(result.status_code == 200 for result in results)
    replies = {
        call.args[0].reply_token: call.args[0].messages
        for call in api.reply_message.await_args_list
    }
    assert "Space availability" in replies["reply-en"][0].text
    assert "圖書館" in replies["reply-zh"][0].text
    assert "使用說明" in replies["reply-fallback"][0].alt_text
    assert "Getting started" in replies["reply-later"][-1].alt_text
    assert current_locale.get() == "zh"


def test_rich_menu_lookup_is_bounded_and_falls_back_to_chinese(post, webhook_app, monkeypatch):
    import asyncio

    async def slow(_user):
        await asyncio.sleep(20)

    monkeypatch.setattr("src.app.routes.callback.MENU_TIMEOUT_SECONDS", 0.01)
    api = webhook_app.state.messaging_api
    api.get_rich_menu_id_of_user.side_effect = slow
    assert post([event(text=" "), event(text="help")]).status_code == 200
    assert replied_messages(webhook_app, -2)[0].alt_text.startswith("交給本汪")
    assert replied_messages(webhook_app, -1)[0].alt_text == "Campus assistant help"
    api.get_rich_menu_id_of_user.assert_awaited_once_with("user-1")
    api.get_rich_menu.assert_not_awaited()


def test_plain_command_still_opens_transport_but_raw_postback_cannot_run_it(
    post, webhook_app, monkeypatch
):
    monkeypatch.setenv("TRANSPORT_ENABLED", "true")
    assert post([postback_event("@公車"), event(text="@公車", event_id="text")]).status_code == 200
    (notice,) = replied_messages(webhook_app)
    assert "按鈕資料無效" in notice.text
    assert notice.quick_reply.items[0].action.data == encode("menu.open", "zh")
    assert replied_messages(webhook_app, 1)[-1].alt_text == "校園交通"
    assert counted(webhook_app) == {"postbacks": 1, "messages": 1, "modules.bus": 1}


def test_free_text_cannot_override_rich_menu_language(post, webhook_app):
    api = webhook_app.state.messaging_api
    api.get_rich_menu_id_of_user.return_value = SimpleNamespace(rich_menu_id="richmenu-fake")
    api.get_rich_menu.return_value = SimpleNamespace(name="menu-main-en:test")
    assert post([event(text="lang=zh")]).status_code == 200
    (card,) = replied_messages(webhook_app)
    assert "lang=en" in card.contents.footer.contents[0].action.uri
