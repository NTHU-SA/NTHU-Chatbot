from linebot.v3.messaging import QuickReply, QuickReplyItem, URIAction

from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import button_action
from chatbot.core.locale import message, ui
from chatbot.utils import announcecrawler

CHUMEI_EVENTS_URL = "https://chumei.observe.tw/"


def chumei_events_action():
    return URIAction(
        label=ui("竹梅活動觀測站", "View events"),
        uri=CHUMEI_EVENTS_URL,
        altUri=None,
    )


@command_handler.add_command_with_menu(
    name="清華校內工讀",
    menu_key="info.jobs",
    title="清華校內工讀",
    description="看看校內哪些單位正在徵人。",
    actions=[button_action("info.jobs", "查看工讀資訊")],
)
async def recruitment_carousel(event):
    alttext = ui("清華校內工讀", "Campus jobs")
    announce = await announcecrawler.get(
        "清華公佈欄", "校內徵才", alttext=alttext, intro=message("result.jobs")
    )
    announce[-1].quick_reply = QuickReply(
        items=[
            QuickReplyItem(action=button_action("info.open", ui("返回公佈欄", "Back to notices")))
        ]
    )
    return announce


@command_handler.add_command_with_menu(
    name="清華藝文活動",
    menu_key="info.arts",
    title="清華藝文活動",
    description="看看校園裡有哪些展覽和演出。",
    actions=[button_action("info.arts", "查看藝文活動")],
)
async def art_event(event):
    alttext = ui("清華藝文活動", "Arts and culture")
    announce = await announcecrawler.get(
        "清華公佈欄", "藝文活動", alttext=alttext, intro=message("result.arts")
    )
    announce[-1].quick_reply = QuickReply(
        items=[
            QuickReplyItem(action=button_action("info.open", ui("返回公佈欄", "Back to notices")))
        ]
    )
    return announce


@command_handler.add_command_with_menu(
    name="竹梅活動觀測站",
    menu_key="info.events",
    title="竹梅活動觀測站",
    description="看看清大與交大有哪些校園活動。",
    actions=[chumei_events_action],
)
def chumei_events_menu(event):
    return None
