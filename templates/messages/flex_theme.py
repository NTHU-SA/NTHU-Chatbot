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
        "tint": "#E1DDE8",
        "selected": "#E1DDE8",
        "brand": "#7362A2",
        "text": "#000000",
        "muted": "#2D2D2D",
        "line": "#E1DDE8",
        # 收費提醒的警示色：紅線的紅會在藍線卡上被誤讀成路線色。字色在底色上對比 ≥ 4.5
        "warning": "#A35600",
        "warning_tint": "#FDF0E2",
    },
    # 七個語意名稱、五個尺寸：有兩對刻意同值，不是漏改。
    # body 與 caption 都是 sm —— 附註靠顏色（muted）和位置分層，不靠字級。
    #   聊天泡泡裡再小一級就是 13px，對整句話來說太小。
    # section 與 value 都是 md —— 一個是小標、一個是數字，大小相同但角色不同，
    #   分開命名是為了日後能各自調整。
    "typography": {
        "body": "sm",
        "caption": "sm",
        "badge": "xs",
        "title": "lg",
        "section": "md",
        "value": "md",
        "arrival": "xxl",
    },
    "spacing": {
        "header": "14px",
        "body": "16px",
        "footer": "12px",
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
    "radii": {"inset": "16px", "row": "12px", "badge": "12px"},
    "components": {
        "bubble_size": "mega",
        "notice_size": "kilo",
        "border_width": "1px",
        # LINE 的 sm 是 40px，低於 iOS 的 44pt 與 Android 的 48dp 觸控下限；md 是 52px。
        "button_height": "md",
        "primary_button_style": "primary",
        "secondary_button_style": "link",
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
    return {
        "type": "button",
        "style": FLEX_THEME["components"][
            "primary_button_style" if primary else "secondary_button_style"
        ],
        "color": FLEX_THEME["colors"]["brand"],
        "height": FLEX_THEME["components"]["button_height"],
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
            "spacing": FLEX_THEME["spacing"]["item_gap"],
            "contents": [
                button(action, primary=emphasize_first_action and index == 0)
                for index, action in enumerate(actions)
            ],
        }
    return result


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
        card = bubble(
            column.title or alt_text,
            [text(column.text)],
            [action.to_dict() for action in column.actions],
        )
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
