import json
import random

from linebot.v3.messaging import (
    QuickReply,
    QuickReplyItem,
    TextMessage,
)

from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import button_action
from chatbot.core.locale import ui
from chatbot.templates.messages.friend_message import friend_message


def back_to_magic():
    return QuickReply(
        items=[QuickReplyItem(action=button_action("magic.open", ui("回到選單", "Back to menu")))]
    )


@command_handler.add_command_with_menu(
    name="分享清華校園情報員",
    menu_key="magic.share",
    title="分享清華校園情報員",
    description="邀請朋友一起用本汪查校園資訊。",
    actions=[
        button_action("magic.share", "分享清華校園情報員"),
    ],
)
def share_template(event):
    card = friend_message()
    card.quick_reply = back_to_magic()
    return [
        TextMessage(
            text=ui("汪！歡迎分享給更多朋友認識我！", "Share the campus assistant with a friend!")
        ),
        card,
    ]


@command_handler.add_command_with_menu(
    name="笑一下",
    menu_key="magic.story",
    title="笑話",
    description="聽個校園笑話，放鬆一下。",
    actions=[
        button_action("magic.story", "笑一下"),
    ],
)
def joke_response(event):
    with open("data/anecdotes.json", encoding="utf-8") as f:
        anecdotes_data = json.load(f)
        field = ui("content", "content_en")
        anecdote = random.choice([entry[field] for entry in anecdotes_data if field in entry])
    return [
        TextMessage(
            text=anecdote,
            quick_reply=QuickReply(
                items=[
                    QuickReplyItem(
                        action=button_action(
                            "magic.story",
                            ui("再一個！", "Another story"),
                            display_text=ui("再來一個！", "Tell me another one!"),
                        ),
                    ),
                    QuickReplyItem(
                        action=button_action("magic.open", ui("回到選單", "Back to menu")),
                    ),
                ]
            ),
        )
    ]


@command_handler.add_command_with_menu(
    name="今日運勢",
    menu_key="magic.fortune",
    title="今日運勢",
    description="讓本汪幫你抽個籤，僅供娛樂。",
    actions=[
        button_action("magic.fortune", "今日運勢"),
    ],
)
def fortune(event):
    random_fortune = random.choice(
        ui(
            ["大吉", "中吉", "小吉", "吉", "末吉", "凶", "大凶"],
            [
                "Excellent luck",
                "Very good luck",
                "A little luck",
                "Good luck",
                "Luck to come",
                "Bad luck",
                "Very bad luck",
            ],
        )
    )
    return [
        TextMessage(
            text=ui(
                f"今天你的運勢是：{random_fortune}！", f"Your fortune today: {random_fortune}!"
            ),
            quick_reply=back_to_magic(),
        )
    ]
