from linebot.v3.messaging import QuickReply, QuickReplyItem

from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import button_action
from src.core.locale import ui
from src.utils import announcecrawler


@command_handler.add_command_with_menu(
    name="清華校內工讀",
    menu_key="info.jobs",
    title="清華校內工讀",
    description="點擊這裡查看清華校內工讀資訊",
    actions=[button_action("info.jobs", "查看清華校內工讀！")],
)
async def recruitment_carousel(event):
    alttext = ui("清華校內工讀", "Campus jobs")
    announce = await announcecrawler.get("清華公佈欄", "校內徵才", alttext=alttext)
    announce.quick_reply = QuickReply(
        items=[
            QuickReplyItem(action=button_action("info.open", ui("返回公佈欄", "Back to notices")))
        ]
    )
    return [announce]


@command_handler.add_command_with_menu(
    name="清華藝文活動",
    menu_key="info.arts",
    title="清華藝文活動",
    description="點擊這裡尋找清華藝文活動",
    actions=[button_action("info.arts", "找找清華藝文活動！")],
)
async def art_event(event):
    alttext = ui("清華藝文活動", "Arts and culture")
    announce = await announcecrawler.get("清華公佈欄", "藝文活動", alttext=alttext)
    announce.quick_reply = QuickReply(
        items=[
            QuickReplyItem(action=button_action("info.open", ui("返回公佈欄", "Back to notices")))
        ]
    )
    return [announce]
