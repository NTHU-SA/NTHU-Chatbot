from chatbot.app.handlers.postbacks import action_data
from chatbot.core.locale import current_locale, ui

from .flex_theme import FLEX_THEME, bubble, inset, result_card, table_row, text
from .nthumods_message import external_action

LIBRARY_NAMES = {
    "總館": "Main Library",
    "人社": "Humanities and Social Sciences Library",
    "南大": "Nanda Library",
}


def library_space_bubble(spaces: list[dict]) -> dict:
    widths = (5, 2)
    rows = [table_row((ui("空間區域", "Space"), ui("剩餘數量", "Available")), widths, heading=True)]
    for space in spaces:
        rows.append({"type": "separator", "color": FLEX_THEME["colors"]["line"]})
        name = space.get("zonename") or "—"
        display_name = ui(name, space.get("zonename_en") or LIBRARY_NAMES.get(name, name))
        count = space.get("count")
        rows.append(table_row((display_name, count if count is not None else "—"), widths))
    card = result_card(
        ui("圖書館空間現況", "Library space availability"),
        rows,
        table=True,
        actions=[
            {
                "type": "uri",
                "label": ui("預約空間", "Reserve"),
                "uri": "https://libsms.lib.nthu.edu.tw/build/",
            },
            external_action(
                ui("NTHUMods 即時座位", "NTHUMods seats"),
                "library",
                current_locale.get(),
            ),
        ],
    )
    card["header"]["contents"][0]["action"] = {
        "type": "uri",
        "label": ui("圖書館預約系統", "Reservations"),
        "uri": "https://libsms.lib.nthu.edu.tw/build/",
    }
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
