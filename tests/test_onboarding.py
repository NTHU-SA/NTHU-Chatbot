"""新手任務：進度不存，全部編在按鈕的 postback 裡。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from linebot.v3.messaging import TextMessage

from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import decode, encode
from chatbot.modules import onboarding
from chatbot.modules.bus import bus
from chatbot.templates.messages import onboarding_message as quest


def pressed(data: str):
    """模擬一顆任務按鈕被按下：和 command_handler 解析 postback 的結果一樣。"""
    _module, _prefix, _name, params = command_handler.parse_command(data)
    return SimpleNamespace(user_id="user-1", params=params)


async def test_welcome_offers_both_languages_before_the_first_task():
    greeting, card = quest.welcome_messages("小明")
    assert greeting.text.startswith("小明，初次見面")
    assert "清華校園情報員" in greeting.text and "NTHU Student Association" in greeting.text
    assert len(greeting.text) <= 300
    assert greeting.quick_reply is None and card.quick_reply is None
    choices = card.contents.body.contents[0].contents
    assert [choice.action.label for choice in choices] == ["繁體中文", "English"]
    for lang, choice in zip(("zh", "en"), choices, strict=True):
        assert choice.action.data == encode("onboarding.start", lang)
        intro, checklist = await command_handler.process_message(decode(choice.action.data), None)
        assert ("清華通" if lang == "zh" else "NTHU Campus Pro") in intro.text
        assert len(checklist.contents.body.contents) == 3
        (button,) = checklist.contents.footer.contents
        assert button.action.data == encode("onboarding.task", lang, n="bus")
        assert button.action.display_text == (
            "我想搭校巴！" if lang == "zh" else "I’d like to take the campus shuttle."
        )


def test_welcome_without_a_name_still_greets():
    assert quest.welcome_text(None).startswith("嗨！初次見面")


def test_progress_is_carried_in_the_next_button_not_stored():
    """使用者點到任務 3 時，前兩個任務只靠按鈕裡的 done= 記得。"""
    card = quest.progress_card({"bus", "library"})
    lines = [row["text"] for row in card["body"]["contents"]]
    assert lines[:3] == [
        "✅ 任務 1　查一次校巴",
        "✅ 任務 2　查圖書館空間",
        "⬜ 任務 3　逛一次學生餐廳",
    ]
    assert lines[3] == "最後一個了！"
    (button,) = card["footer"]["contents"]
    assert button["action"]["data"] == encode(
        "onboarding.task", "zh", n="dining", done="bus,library"
    )


def test_progress_card_is_the_small_notice_size():
    """Quick Reply 下一則就消失，進度得是會留在聊天室的卡；但它是配角，用小卡。"""
    assert quest.progress_card({"bus"})["size"] == "kilo"


def test_finished_quest_has_no_next_button():
    assert "footer" not in quest.progress_card({"bus", "library", "dining"})


def test_garbled_done_values_are_ignored():
    assert quest.parse_done("bus,hacker,,library") == {"bus", "library"}
    assert quest.parse_done(None) == set()


async def test_task_button_runs_the_feature_then_appends_progress():
    """點「開始任務 1」= 真的查一次公車，後面接進度卡。"""
    feature = bus.select_route(SimpleNamespace(params={}))
    with patch.object(
        command_handler, "process_message", new=AsyncMock(return_value=feature)
    ) as run:
        messages = await onboarding.start_task(pressed("@新手/任務 n=bus"))
    run.assert_awaited_once_with("@公車/校巴", "user-1")
    assert messages[0].text == feature[0].text
    assert messages[1].contents == feature[1].contents
    assert messages[-1].alt_text == "新手任務進度"
    button = messages[-1].contents.footer.contents[0]
    assert button.action.data == encode("onboarding.task", "zh", n="library", done="bus")


async def test_the_features_quick_reply_moves_to_the_last_message():
    """LINE 只顯示最後一則的 Quick Reply：公車的上山／下山要跟著搬到進度卡上。"""
    # 用真的公車指令，不是假回覆：要守住的正是兩個 PR 接起來之後的形狀
    with patch.object(
        bus.nthuapi, "get", new=AsyncMock(side_effect=AssertionError("方向選擇不該打 API"))
    ):
        messages = await onboarding.start_task(pressed("@新手/任務 n=bus"))
    assert [m.quick_reply is None for m in messages] == [True] * (len(messages) - 1) + [False]
    assert messages[-1].alt_text == "新手任務進度"
    items = messages[-1].quick_reply.items
    assert [item.action.data for item in items[:2]] == [
        encode("shuttle.stops", "zh", direction=direction) for direction in ("up", "down")
    ]
    # 公車卡的相關連結與返回也跟著搬過來 —— 任務進行中一樣要回得去。
    assert [item.action.label for item in items][-1] == "返回交通"


def test_each_task_opens_what_its_checklist_line_promises():
    """「查圖書館空間」直接打開空間狀況，不是圖書館選單。"""
    for module, *_rest, command in quest.TASKS:
        _mod, _prefix, name, _params = command_handler.parse_command(command)
        if module == "library":
            assert name == "空間狀況"
        if module == "bus":
            assert name == "校巴"


async def test_the_progress_card_survives_a_long_feature_reply():
    feature = [TextMessage(text=str(index)) for index in range(5)]
    with patch.object(command_handler, "process_message", new=AsyncMock(return_value=feature)):
        messages = await onboarding.start_task(pressed("@新手/任務 n=bus"))
    assert len(messages) == onboarding.MAX_REPLY_MESSAGES
    assert [m.text for m in messages[:-1]] == ["0", "1", "2", "3"]
    assert messages[-1].alt_text == "新手任務進度"


async def test_last_task_awards_the_title():
    menu = await command_handler.process_message("@學生餐廳", "user-1")
    with patch.object(command_handler, "process_message", new=AsyncMock(return_value=menu)):
        messages = await onboarding.start_task(pressed("@新手/任務 n=dining done=bus,library"))
    assert messages[0] is menu[0]
    assert "清華通" in messages[-1].text


async def test_a_feature_that_did_not_run_is_not_ticked_and_can_be_retried():
    """指令處理器回純文字代表功能沒跑成（停用、找不到指令、例外）：同一顆按鈕再給一次。"""
    failure = "處理訊息時發生錯誤，請稍後再試。"
    with patch.object(command_handler, "process_message", new=AsyncMock(return_value=failure)):
        notice, card = await onboarding.start_task(pressed("@新手/任務 n=library done=bus"))
    assert notice.text == failure
    lines = [row.text for row in card.contents.body.contents]
    assert lines[1].startswith("⬜ 任務 2")
    assert card.contents.footer.contents[0].action.data == encode(
        "onboarding.task", "zh", n="library", done="bus"
    )


async def test_the_callers_runner_is_used_for_the_feature():
    """聊天室傳進來的 `run` 會套用停用檢查與使用統計，所以有就要用它。"""
    event = pressed("@新手/任務 n=bus")
    event.run = AsyncMock(return_value=[TextMessage(text="公車")])
    with patch.object(command_handler, "process_message", new=AsyncMock()) as direct:
        await onboarding.start_task(event)
    event.run.assert_awaited_once_with("@公車/校巴")
    direct.assert_not_awaited()


async def test_moving_the_quick_reply_does_not_change_the_features_own_message():
    """功能回覆可能是快取的共用物件：搬走 Quick Reply 不能改到原本那一則。"""
    shared = bus.select_route(SimpleNamespace(params={}))[-1]
    with patch.object(command_handler, "process_message", new=AsyncMock(return_value=[shared])):
        messages = await onboarding.start_task(pressed("@新手/任務 n=bus"))
    assert messages[0].quick_reply is None
    assert shared.quick_reply is not None


async def test_unknown_task_points_back_to_the_start():
    with patch.object(command_handler, "process_message", new=AsyncMock()) as run:
        (message,) = await onboarding.start_task(pressed("@新手/任務 n=hacker"))
    run.assert_not_awaited()
    assert "@新手" in message.text


async def test_restart_command_resends_the_welcome():
    greeting, card = await command_handler.process_message("@新手", "user-1")
    assert "初次見面" in greeting.text
    assert card.alt_text == "選擇語言 · Language"


def test_onboarding_is_hidden_from_help():
    from chatbot.modules.help import HIDDEN_MODULES

    assert "onboarding" in HIDDEN_MODULES
    assert onboarding  # 模組有被載入
