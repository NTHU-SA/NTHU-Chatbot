from src.app.handlers.postbacks import action_data
from src.core.locale import ui

from .flex_theme import FLEX_THEME, bubble, inset, text

LIBRARY_NAMES = {
    "總館": "Main Library",
    "人社": "Humanities and Social Sciences Library",
    "南大": "Nanda Library",
}


def library_space_bubble(spaces: list[dict]) -> dict:
    rows = [
        {
            "type": "box",
            "layout": "horizontal",
            "contents": [
                text(ui("空間區域", "Space"), color="muted", flex=3),
                text(ui("尚有空間", "Available"), color="muted", align="end", flex=1),
            ],
        }
    ]
    for space in spaces:
        count = space["count"] if "count" in space else "-"
        name = space.get("zonename") or "-"
        display_name = ui(name, space.get("zonename_en") or LIBRARY_NAMES.get(name, name))
        rows.append(
            inset(
                [
                    text(display_name, flex=3),
                    text(
                        str(count), size="value", weight="bold", color="brand", align="end", flex=1
                    ),
                ],
                layout="horizontal",
                paddingAll=FLEX_THEME["spacing"]["row"],
                cornerRadius=FLEX_THEME["radii"]["row"],
            )
        )
    card = bubble(
        ui("圖書館空間現況", "Library space availability"),
        rows,
        [
            {
                "type": "uri",
                "label": ui("預約空間", "Reserve"),
                "uri": "https://libsms.lib.nthu.edu.tw/build/",
            },
            action_data("library.spaces", ui("更新資訊", "Refresh")),
            action_data("library.open", ui("回到首頁", "Library menu")),
        ],
    )
    card["header"]["contents"][0]["action"] = {
        "type": "uri",
        "label": ui("圖書館預約系統", "Reservations"),
        "uri": "https://libsms.lib.nthu.edu.tw/build/",
    }
    card["body"]["spacing"] = FLEX_THEME["spacing"]["item_gap"]
    return card


def library_info_bubble(data: dict[str, str]) -> dict:
    rows = [text(ui("本日開館", "Today's hours"), size="section", weight="bold")]
    for name, name_en in LIBRARY_NAMES.items():
        rows.append(
            {
                "type": "box",
                "layout": "horizontal",
                "spacing": FLEX_THEME["spacing"]["item_gap"],
                "contents": [
                    text(ui(name, name_en), color="muted", flex=1),
                    text(data.get(f"{name}開館") or "N/A", align="end", flex=3),
                ],
            }
        )
    card = bubble(
        ui("圖書館資訊", "Library information"),
        [text(data["今日日期"], color="muted"), inset(rows)],
        [action_data("library.open", ui("回到首頁", "Library menu"))],
    )
    card["header"]["contents"][0]["action"] = {
        "type": "uri",
        "label": ui("圖書館首頁", "Library website"),
        "uri": "https://www.lib.nthu.edu.tw/",
    }
    return card
