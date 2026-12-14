from linebot.v3.messaging import FlexContainer, FlexMessage

from chatbot.app.handlers.postbacks import ENGLISH_COMMANDS, action_data
from chatbot.core.locale import choice_text, current_locale, message, ui

from .flex_theme import bubble, inset, text
from .friend_message import friend_actions
from .liff_message import liff_url

SESSION_LIMIT_NOTE = "網頁對話最多保留 50 則，超過時最久沒更新的會自動刪除。"


def _section(title: str, lines: list[str]) -> dict:
    return inset([text(title, weight="bold", color="brand")] + [text(line) for line in lines])


def help_message(prefixes: list[str], liff_id: str | None = None) -> FlexMessage:
    """
    使用說明泡泡。

    `prefixes` 是聊天室內可用的 `@` 指令前綴（依 bot_config.yaml 動態產生），
    `liff_id` 有值時附上直接開啟網頁對話的按鈕。
    """
    commands = "、".join(f"@{prefix}" for prefix in prefixes)
    commands_en = ", ".join(
        alias
        for alias, command in ENGLISH_COMMANDS.items()
        if "/" not in alias and command[1:] in prefixes
    )
    sections = [
        _section(
            ui("💬 問本汪任何校園問題", "Campus questions"),
            [
                ui(
                    "直接輸入問題，本汪會回一顆按鈕，點開網頁就能和我聊天。",
                    "Send a question and tap the button to open web chat.",
                ),
                ui(
                    "網頁裡可以看到我正在查哪些資料，也能開好幾個對話分開聊。",
                    "Web chat shows the sources being checked and supports multiple conversations.",
                ),
            ],
        ),
        _section(
            ui("⚡ 快速指令", "Quick commands"),
            [
                ui(
                    f"輸入 {commands}，或直接點下方選單。", f"Enter {commands_en}, or use the menu."
                ),
                ui(
                    "指令後面可以接功能名稱，例如「@圖書館/空間狀況」；只打前綴會列出該分類的選單。",
                    "Add a feature name, e.g. @library/spaces, or enter a prefix to open its menu.",
                ),
            ],
        ),
        _section(
            ui("📌 小提醒", "Chat tips"),
            [
                ui(
                    "群組裡只能用 @ 指令；想問 AI 請私訊本汪。",
                    "Use @ commands in groups. Message the assistant directly to ask AI.",
                ),
                ui(
                    SESSION_LIMIT_NOTE,
                    "Web chat keeps your 50 most recently updated conversations.",
                ),
                ui(
                    "覺得本汪太吵，可以關閉「提醒」，不要封鎖我嗚嗚。",
                    "You can mute chat notifications.",
                ),
            ],
        ),
    ]

    actions = []
    if liff_id:
        actions.append(
            {
                "type": "uri",
                "label": ui("開始和本汪聊天", "Start web chat"),
                "uri": liff_url(liff_id, lang=current_locale.get()),
            }
        )
    actions.extend(friend_actions())
    actions.extend(
        [
            action_data("menu.open", message("nav.menu"), display_text=choice_text("menu.open")),
            action_data(
                "onboarding.open",
                ui("新手任務", "Getting started"),
                display_text=choice_text("onboarding.open"),
            ),
        ]
    )
    card = bubble(ui("清華校園情報員使用說明 ฅ'ω'ฅ", "Campus assistant help"), sections, actions)
    return FlexMessage(
        alt_text=ui("清華校園情報員使用說明", "Campus assistant help"),
        contents=FlexContainer.from_dict(card),
    )
