from urllib.parse import quote

from linebot.v3.messaging import FlexContainer, FlexMessage

from chatbot.core.locale import ui

from .flex_theme import bubble, inset, text

ADD_FRIEND_URL = "https://line.me/R/ti/p/@741vdfol"
QR_CODE_URL = "https://qr-official.line.me/gs/M_741vdfol_BW.png"
SHARE_TEXT = f"清華校園情報員｜查公車、餐廳、圖書館，也能問 AI 校園問題。\n{ADD_FRIEND_URL}"
SHARE_URL = f"https://line.me/R/share?text={quote(SHARE_TEXT, safe='')}"


def friend_actions() -> list[dict]:
    invitation = f"Meet the NTHU campus assistant for transport, dining, library news and campus questions.\n{ADD_FRIEND_URL}"
    share_url = ui(SHARE_URL, "https://line.me/R/share?text=" + quote(invitation, safe=""))
    return [
        {"type": "uri", "label": ui("分享給 LINE 好友", "Share on LINE"), "uri": share_url},
        {"type": "uri", "label": ui("加入情報員好友", "Add friend"), "uri": ADD_FRIEND_URL},
    ]


def friend_message() -> FlexMessage:
    card = bubble(
        ui("清華校園情報員", "NTHU campus assistant"),
        [
            text(
                ui(
                    "把校園生活的小幫手，介紹給你的朋友。",
                    "Introduce your friends to the campus assistant.",
                )
            ),
            inset(
                [
                    text(ui("公車・餐廳・圖書館", "Transport, dining and library"), weight="bold"),
                    text(
                        ui(
                            "快速指令查資訊，AI 網頁對話陪你找答案。",
                            "Use commands for campus information or open the AI chat.",
                        ),
                        color="muted",
                    ),
                    text(ui("LINE ID：@741vdfol", "LINE ID: @741vdfol"), color="brand"),
                ]
            ),
        ],
        friend_actions(),
    )
    card["hero"] = {
        "type": "image",
        "url": QR_CODE_URL,
        "size": "full",
        "aspectRatio": "1:1",
        "aspectMode": "fit",
        "action": {
            "type": "uri",
            "label": ui("加入情報員好友", "Add friend"),
            "uri": ADD_FRIEND_URL,
        },
    }
    return FlexMessage(
        alt_text=ui("加入或分享清華校園情報員", "Share the NTHU campus assistant"),
        contents=FlexContainer.from_dict(card),
    )
