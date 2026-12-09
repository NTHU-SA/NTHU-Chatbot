"""新手任務：加好友後用「做一次」認識三個功能，做完給稱號。

進度不存在任何地方 —— 聊天室刻意不留個人紀錄（見 usage_stats）。
已完成的任務編在下一顆按鈕的 postback 裡，所以勾的時機是「開始做」而不是
「做完」；文案用「開始任務」，不說謊。
"""

from linebot.v3.messaging import FlexContainer, FlexMessage, TextMessage

from src.app.handlers.postbacks import action_data
from src.core.locale import message

from .flex_theme import FLEX_THEME, text

TASKS = (
    ("bus", 1, "🚌", "@公車/動態公車查詢"),
    ("library", 2, "📚", "@圖書館/空間狀況"),
    ("dining", 3, "🍜", "@學生餐廳"),
)
TASK_BY_MODULE = {task[0]: task for task in TASKS}


def parse_done(raw: str | None) -> set[str]:
    """postback 帶的 `done=bus,library` → 已完成的模組集合；壞字串當作沒做過。"""
    return {part for part in (raw or "").split(",") if part in TASK_BY_MODULE}


def encode_done(done: set[str]) -> str:
    return ",".join(module for module, *_ in TASKS if module in done)


def next_task(done: set[str]):
    return next((task for task in TASKS if task[0] not in done), None)


def task_postback(done: set[str], task) -> dict:
    """下一顆按鈕：帶著目前進度，點了就把這個任務加進去。"""
    module, index, icon, _command = task
    button = message("onboarding.start", index=index)
    return action_data(
        "onboarding.task",
        f"{icon} {button}",
        n=module,
        done=encode_done(done) or None,
        display_text=button,
    )


def _checklist_lines(done: set[str]) -> list[str]:
    return [
        ("✅" if module in done else "⬜")
        + " "
        + message("onboarding.task", index=index, label=message(f"onboarding.{module}"))
        for module, index, *_ in TASKS
    ]


def welcome_text(display_name: str | None) -> str:
    greeting = (
        message("onboarding.greeting_named", name=display_name)
        if display_name
        else message("onboarding.greeting")
    )
    return greeting + "\n" + message("onboarding.welcome")


def progress_message(done: set[str]) -> FlexMessage:
    return FlexMessage(
        alt_text=message("onboarding.progress"),
        contents=FlexContainer.from_dict(progress_card(done)),
    )


def welcome_messages(display_name: str | None) -> list:
    """問候加一張任務卡。

    「開始任務 1」放在卡上不放 Quick Reply：Quick Reply 只要使用者先點了別的
    （例如下方選單）就消失，而 `@新手` 不在說明裡，消失了就回不來。
    """
    return [TextMessage(text=welcome_text(display_name)), progress_message(set())]


def progress_card(done: set[str]) -> dict:
    """做完一個任務後的進度卡。

    用卡不用純文字，是因為 Quick Reply 只活在最後一則訊息上：使用者接著去點
    公車選單、選方向，那排按鈕就不見了。卡會留在聊天室，往上滑還找得到下一步。
    """
    task = next_task(done)
    remaining = len(TASKS) - len(done)
    cheer = {2: "onboarding.two_left", 1: "onboarding.one_left"}.get(remaining)
    rows = [
        {
            **text(line, weight="bold" if line.startswith("✅") else "regular"),
            "color": FLEX_THEME["colors"]["text" if line.startswith("✅") else "muted"],
        }
        for line in _checklist_lines(done)
    ]
    if cheer:
        rows.append(text(message(cheer), size="caption", color="muted", margin="md"))
    card = {
        "type": "bubble",
        "size": FLEX_THEME["components"]["notice_size"],
        "header": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["header"],
            "backgroundColor": FLEX_THEME["colors"]["tint"],
            "contents": [text(message("onboarding.title"), size="title", weight="bold")],
        },
        "body": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["body"],
            "spacing": FLEX_THEME["spacing"]["item_gap"],
            "backgroundColor": FLEX_THEME["colors"]["surface"],
            "contents": rows,
        },
        "styles": {
            "body": {"backgroundColor": FLEX_THEME["colors"]["background"]},
            "footer": {"backgroundColor": FLEX_THEME["colors"]["surface"]},
        },
    }
    if task:
        card["footer"] = {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["footer"],
            "backgroundColor": FLEX_THEME["colors"]["surface"],
            "contents": [
                {
                    "type": "button",
                    "style": "primary",
                    "color": FLEX_THEME["colors"]["brand"],
                    "height": FLEX_THEME["components"]["button_height"],
                    "action": task_postback(done, task),
                }
            ],
        }
    return card


def reward_text() -> str:
    """任務按鈕是 postback，拿不到顯示名稱，所以稱「你」。"""
    return message("onboarding.reward")
