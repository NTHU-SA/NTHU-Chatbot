"""Bus-first LINE cards for TDX and shared transport results."""

from linebot.v3.messaging import FlexContainer, FlexMessage, QuickReply, TextMessage

from src.core.locale import tr, ui

from .flex_theme import FLEX_THEME, bubble, menu_card, result_card, table_row, text


def website(label: str, url: str) -> dict:
    return {"type": "uri", "label": label, "uri": url}


def _quick_reply(actions: list[dict] | None) -> QuickReply | None:
    if not actions:
        return None
    return QuickReply.from_dict({"items": [{"action": action} for action in actions[:13]]})


def transport_card(
    title: str,
    *,
    choices: list[dict] | None = None,
    note: str = "",
    actions: list[dict] | None = None,
    recommend_first: bool = False,
    prompt: str = "",
) -> list[FlexMessage | TextMessage]:
    """`recommend_first` 只在第一個選項真的是預設時才給。

    實心按鈕是在說「多數人要的是這個」。平行的選項（站牌、路線編號）沒有這種
    關係，強調第一個只會讓人以為自己選錯。
    """
    if choices:
        card = menu_card(title, choices, primary=recommend_first, footer=actions)
    else:
        card = bubble(title, [], actions, emphasize_first_action=False)
    if note:
        card["body"]["contents"].append(text(note, size="caption", color="muted"))
    messages = [TextMessage(text=prompt)] if prompt else []
    return [*messages, FlexMessage(alt_text=title, contents=FlexContainer.from_dict(card))]


def transport_disabled():
    return transport_card(
        ui("交通資訊", "Transport"),
        note=ui("交通資訊尚未開放。", "The transport menu is currently unavailable."),
    )


def _table_card(title, rows, *, note="", heading="", columns=(), widths=(3, 2)) -> dict:
    """一張表格卡。所有列共用同一組欄寬。"""
    contents = []
    for index, cells in enumerate(([columns] if columns else []) + rows):
        if index:
            contents.append({"type": "separator", "color": FLEX_THEME["colors"]["line"]})
        contents.append(table_row(cells, widths, heading=bool(columns) and index == 0))
    if note:
        contents.append(text(note, size="caption", color="muted"))
    return result_card(title, contents, subtitle=heading, table=True)


def grouped_arrivals(title, groups, *, actions, note="", subtitle="", route_links=None):
    """一個路線一組：號碼當小標，它的各個方向縮排在底下。

    同一號公車的兩個方向本來只靠「第二列不寫號碼」表示同一組，但每一列都有
    分隔線，看起來就是八個並排的項目，中間還夾著空格子。改成結構上分組之後，
    分隔線只出現在路線之間，眼睛一眼就知道哪幾行是同一班車。
    """
    contents = []
    route_links = route_links or {}
    for index, (route, arrivals) in enumerate(groups):
        if index:
            contents.append({"type": "separator", "color": FLEX_THEME["colors"]["line"]})
        route_url = next(
            (
                route_links[(route, destination)]
                for destination, _ in arrivals
                if (route, destination) in route_links
            ),
            None,
        )
        heading = text(
            route,
            weight="bold",
            margin=FLEX_THEME["spacing"]["item_gap"] if index else "none",
            color="brand" if route_url else "text",
        )
        if route_url:
            heading["action"] = website(route, route_url)
            heading["decoration"] = "underline"
        contents.append(heading)
        for destination, value in arrivals:
            row = table_row((destination, value), (5, 3))
            row["paddingStart"] = FLEX_THEME["spacing"]["inset"]
            if url := route_links.get((route, destination)):
                row["action"] = website(route, url)
            contents.append(row)
    if note:
        contents.append(text(note, size="caption", color="muted"))
    card = result_card(title, contents, subtitle=subtitle, table=True)
    return [
        FlexMessage(
            alt_text=title,
            contents=FlexContainer.from_dict(card),
            quick_reply=_quick_reply(actions),
        )
    ]


def comparison(title, rows, *, actions, note="", heading="", columns=(), widths=(3, 2)):
    """Render one wrapping grid. All rows share the same column widths."""
    card = _table_card(title, rows, note=note, heading=heading, columns=columns, widths=widths)
    return [
        FlexMessage(
            alt_text=" · ".join(filter(None, [title, heading])),
            contents=FlexContainer.from_dict(card),
            quick_reply=_quick_reply(actions),
        )
    ]


def comparison_carousel(sections, *, actions):
    """一個方向一張卡，左右滑動切換，不必按鈕來回。

    每張卡都帶著自己的標題與方向，因為滑到哪一張就只看得到那一張。
    """
    cards = [_table_card(**section) for section in sections]
    alt = " · ".join(
        filter(None, [sections[0]["title"], *(section.get("heading", "") for section in sections)])
    )
    return [
        FlexMessage(
            alt_text=alt,
            contents=FlexContainer.from_dict({"type": "carousel", "contents": cards}),
            quick_reply=_quick_reply(actions),
        )
    ]


def availability_message(items, *, title, note, actions, lang):
    rows = []
    for item in items:
        name = item["name"]
        if item["status"] != "live" and item["message"]:
            name += "\n" + item["message"]
        rows.append((name, item.get("rent", "—"), item.get("return", "—")))
    return comparison(
        title,
        rows,
        columns=(tr(lang, "站點", "Station"), tr(lang, "可借", "Bikes"), tr(lang, "可還", "Docks")),
        widths=(6, 2, 2),
        actions=actions,
        note=note,
    )
