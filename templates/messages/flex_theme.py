"""Soft Glass tokens and components shared by every LINE card."""

import json
from typing import TypedDict

from linebot.v3.messaging import CarouselColumn, FlexContainer, FlexMessage, QuickReply, Sender


class FlexTheme(TypedDict):
    colors: dict[str, str]
    typography: dict[str, str]
    spacing: dict[str, str]
    radii: dict[str, str]
    components: dict[str, str]
    routes: dict[str, dict[str, str]]


FLEX_THEME: FlexTheme = {
    "colors": {
        "background": "#F5F5F5",
        "surface": "#FFFFFF",
        "tint": "#EAE6F4",
        "menu": "#F4F2F9",
        "external": "#E7EEFA",
        "selected": "#E1DDE8",
        "brand": "#7362A2",
        "text": "#252333",
        "muted": "#595568",
        "line": "#E1DDE8",
        # 收費提醒的警示色：紅線的紅會在藍線卡上被誤讀成路線色。字色在底色上對比 ≥ 4.5
        "warning": "#A35600",
        "warning_tint": "#FDF0E2",
    },
    "typography": {
        "body": "sm",
        "caption": "sm",
        "badge": "xs",
        "title": "md",
        "button": "sm",
        "section": "md",
        "value": "md",
        "arrival": "xxl",
    },
    "spacing": {
        "header": "12px",
        "body": "12px",
        "footer": "10px",
        "button": "12px",
        "button_gap": "5px",
        "inset": "12px",
        "row": "10px",
        # 表格列的上下留白。沒有它，文字會直接貼著分隔線。
        "table_row": "7px",
        "subtitle_gap": "4px",
        "badge_y": "4px",
        "badge_x": "8px",
        "section_gap": "10px",
        "item_gap": "8px",
    },
    "radii": {"button": "9px", "inset": "16px", "row": "12px", "badge": "12px"},
    "components": {
        "bubble_size": "mega",
        "notice_size": "kilo",
        "border_width": "1px",
        "hero_aspect_ratio": "20:13",
    },
    "routes": {
        "red": {"label": "紅線", "ink": "#A23B50", "tint": "#F8E9ED"},
        "green": {"label": "綠線", "ink": "#256745", "tint": "#E7F2EB"},
        "blue": {"label": "藍線 · 南大專車", "ink": "#315DA0", "tint": "#E7EEFA"},
    },
}


def theme_signature() -> str:
    return json.dumps(FLEX_THEME, sort_keys=True)


def text(content: str, *, size: str = "body", color: str = "text", **options) -> dict:
    return {
        "type": "text",
        "text": content,
        "size": FLEX_THEME["typography"][size],
        "color": FLEX_THEME["colors"][color],
        "wrap": True,
        **options,
    }


def header(title: str) -> dict:
    return {
        "type": "box",
        "layout": "vertical",
        "paddingAll": FLEX_THEME["spacing"]["header"],
        "backgroundColor": FLEX_THEME["colors"]["tint"],
        "contents": [text(title, size="title", weight="bold")],
    }


def inset(contents: list[dict], **options) -> dict:
    return {
        "type": "box",
        "layout": "vertical",
        "paddingAll": FLEX_THEME["spacing"]["inset"],
        "backgroundColor": FLEX_THEME["colors"]["surface"],
        "borderColor": FLEX_THEME["colors"]["line"],
        "borderWidth": FLEX_THEME["components"]["border_width"],
        "cornerRadius": FLEX_THEME["radii"]["inset"],
        "spacing": FLEX_THEME["spacing"]["item_gap"],
        "contents": contents,
        **options,
    }


def button(action: dict, *, primary: bool = False) -> dict:
    """讓整列可點，標籤使用可換行的文字，不受原生按鈕的固定字級和高度限制。"""
    external = action.get("uri", "").startswith("https://")
    label = action["label"] + (" ↗" if external else "")
    fill = "brand" if primary else "external" if external else "surface"
    return {
        "type": "box",
        "layout": "vertical",
        "paddingAll": FLEX_THEME["spacing"]["button"],
        "cornerRadius": FLEX_THEME["radii"]["button"],
        "backgroundColor": FLEX_THEME["colors"][fill],
        "contents": [
            text(label, size="button", color="surface" if primary else "text", align="center")
        ],
        "action": action,
    }


def bubble(
    title: str,
    contents: list[dict],
    actions: list[dict] | None = None,
    *,
    size: str | None = None,
    emphasize_first_action: bool = True,
) -> dict:
    """`emphasize_first_action=False` 給 footer 只有導覽與外部連結的卡。

    實心按鈕在說「多數人要的是這個」。當 footer 只放「返回」和官方網站時，
    沒有哪一個該被這樣講 —— 主要動作是卡片內容裡的選項。
    """
    result = {
        "type": "bubble",
        "size": size or FLEX_THEME["components"]["bubble_size"],
        "header": header(title),
        "body": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["body"],
            "spacing": FLEX_THEME["spacing"]["section_gap"],
            "contents": contents,
        },
        "styles": {
            "body": {"backgroundColor": FLEX_THEME["colors"]["background"]},
            "footer": {"backgroundColor": FLEX_THEME["colors"]["surface"]},
        },
    }
    if actions:
        result["footer"] = {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["footer"],
            "spacing": FLEX_THEME["spacing"]["button_gap"],
            "contents": [
                button(action, primary=emphasize_first_action and index == 0)
                for index, action in enumerate(actions)
            ],
        }
    return result


def menu_card(
    title: str,
    actions: list[dict],
    *,
    subtitle: str = "",
    primary: bool = True,
    footer: list[dict] | None = None,
) -> dict:
    card = bubble(
        title,
        [button(a, primary=primary and i == 0) for i, a in enumerate(actions)],
        footer,
        emphasize_first_action=False,
    )
    card["styles"]["body"]["backgroundColor"] = FLEX_THEME["colors"]["menu"]
    card["body"]["spacing"] = FLEX_THEME["spacing"]["button_gap"]
    if subtitle:
        card["header"]["spacing"] = FLEX_THEME["spacing"]["subtitle_gap"]
        card["header"]["contents"].append(text(subtitle, size="caption", color="muted"))
    return card


def table_row(cells, widths, *, heading=False) -> dict:
    """共用表格列。第一欄放名稱，其餘欄位靠右，欄位數與寬度必須一一對應。"""
    contents = []
    for index, (value, width) in enumerate(zip(cells, widths, strict=True)):
        numeric = index > 0 and not heading
        contents.append(
            text(
                str(value),
                flex=width,
                size="caption" if heading else "body",
                weight="bold" if numeric else "regular",
                color="brand" if numeric else "muted" if heading else "text",
                align="end" if index else "start",
            )
        )
    return {
        "type": "box",
        "layout": "horizontal",
        "spacing": FLEX_THEME["spacing"]["item_gap"],
        "paddingTop": FLEX_THEME["spacing"]["table_row"],
        "paddingBottom": FLEX_THEME["spacing"]["table_row"],
        "contents": contents,
    }


def result_card(
    title: str,
    contents: list[dict],
    *,
    subtitle: str = "",
    table: bool = False,
    actions: list[dict] | None = None,
) -> dict:
    """查詢卡共用標題與白底。表格只靠列內留白，分隔線兩側不再疊加段距。"""
    card = bubble(title, contents, actions)
    if subtitle:
        card["header"]["spacing"] = FLEX_THEME["spacing"]["subtitle_gap"]
        card["header"]["contents"].append(text(subtitle, size="caption", color="muted"))
    card["styles"]["body"]["backgroundColor"] = FLEX_THEME["colors"]["surface"]
    card["body"]["spacing"] = "none" if table else FLEX_THEME["spacing"]["item_gap"]
    return card


def carousel_message(
    alt_text: str,
    columns: list[CarouselColumn],
    *,
    quick_reply: QuickReply | None = None,
    sender: Sender | None = None,
) -> FlexMessage:
    """Retain existing menu actions/images while replacing unstyleable templates."""
    if not 1 <= len(columns) <= 12:
        raise ValueError("A Flex carousel requires 1 to 12 cards")
    cards = []
    for column in columns:
        # Flex 沒有舊 Carousel Template 的 40 字標題限制。只為異常長的來源保留上限。
        title = column.title or alt_text
        if len(title) > 180:
            title = title[:140] + "…" + title[-39:]
        card = bubble(
            title,
            [text(column.text)],
            [action.to_dict() for action in column.actions],
        )
        if len(title) > 28:
            card["header"]["contents"][0]["size"] = FLEX_THEME["typography"]["body"]
        if column.thumbnail_image_url:
            card["hero"] = {
                "type": "image",
                "url": column.thumbnail_image_url,
                "size": "full",
                "aspectRatio": FLEX_THEME["components"]["hero_aspect_ratio"],
                "aspectMode": "cover",
            }
        cards.append(card)
    return FlexMessage(
        alt_text=alt_text[:400],
        contents=FlexContainer.from_dict({"type": "carousel", "contents": cards}),
        quick_reply=quick_reply,
        sender=sender,
    )
