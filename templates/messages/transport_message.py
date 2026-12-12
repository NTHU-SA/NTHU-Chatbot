"""Bus-first LINE cards for TDX and shared transport results."""

from linebot.v3.messaging import FlexContainer, FlexMessage, QuickReply

from .bus_message import tr
from .flex_theme import FLEX_THEME, bubble, button, inset, text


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
    rows: list[tuple[str, str]] | None = None,
    note: str = "",
    actions: list[dict] | None = None,
    recommend_first: bool = False,
) -> list[FlexMessage]:
    """`recommend_first` 只在第一個選項真的是預設時才給。

    實心按鈕是在說「多數人要的是這個」。平行的選項（站牌、路線編號）沒有這種
    關係，強調第一個只會讓人以為自己選錯。
    """
    contents = []
    for label, value in rows or []:
        contents.append(
            inset([text(value, size="value", weight="bold"), text(label, color="muted")])
        )
    contents.extend(
        button(choice, primary=recommend_first and not rows and index == 0)
        for index, choice in enumerate(choices or [])
    )
    if note:
        contents.append(text(note, size="caption", color="muted"))
    return [
        FlexMessage(
            alt_text=title,
            contents=FlexContainer.from_dict(
                # footer 只放「返回」和官方網站，兩者都不是這張卡的主要動作。
                bubble(title, contents, actions, emphasize_first_action=False)
            ),
        )
    ]


def _table_card(title, rows, *, note="", heading="", columns=(), widths=(3, 2)) -> dict:
    """一張表格卡。所有列共用同一組欄寬。"""
    contents = []
    if heading:
        contents.append(text(heading, weight="bold"))
    for index, cells in enumerate(([columns] if columns else []) + rows):
        if index:
            contents.append({"type": "separator", "color": FLEX_THEME["colors"]["line"]})
        contents.append(
            {
                "type": "box",
                "layout": "horizontal",
                "spacing": "sm",
                # 同一號公車的兩個方向會連著出現，沒有上下留白時兩列會黏在一起。
                "paddingTop": FLEX_THEME["spacing"]["table_row"],
                "paddingBottom": FLEX_THEME["spacing"]["table_row"],
                "contents": [
                    text(
                        str(cell),
                        flex=width,
                        size="caption" if columns and not index else "body",
                        # 第一欄是名稱靠左，其餘都是數值 —— 一律靠右才會對齊成一直行，
                        # 也不會讓兩個數字被撐開到卡片兩端。
                        align="start" if i == 0 else "end",
                    )
                    for i, (cell, width) in enumerate(zip(cells, widths, strict=True))
                ],
            }
        )
    if note:
        contents.append(text(note, size="caption", color="muted"))
    card = bubble(title, contents)
    # 表格本身留白底，標題仍用主題色 —— 其餘每一張卡都是這樣，而且輪播時
    # 色塊比陰影更能讓人看出一張卡到哪裡結束。
    card["styles"]["body"]["backgroundColor"] = FLEX_THEME["colors"]["surface"]
    return card


def grouped_arrivals(title, groups, *, actions, note=""):
    """一個路線一組：號碼當小標，它的各個方向縮排在底下。

    同一號公車的兩個方向本來只靠「第二列不寫號碼」表示同一組，但每一列都有
    分隔線，看起來就是八個並排的項目，中間還夾著空格子。改成結構上分組之後，
    分隔線只出現在路線之間，眼睛一眼就知道哪幾行是同一班車。
    """
    contents = []
    for index, (route, arrivals) in enumerate(groups):
        if index:
            contents.append({"type": "separator", "color": FLEX_THEME["colors"]["line"]})
        contents.append(text(route, weight="bold", margin="md" if index else "none"))
        for destination, value in arrivals:
            contents.append(
                {
                    "type": "box",
                    "layout": "horizontal",
                    "spacing": "sm",
                    "paddingTop": FLEX_THEME["spacing"]["row"],
                    "paddingBottom": FLEX_THEME["spacing"]["row"],
                    # 縮排讓方向明顯屬於上面那個號碼。
                    "paddingStart": FLEX_THEME["spacing"]["inset"],
                    "contents": [
                        text(destination, flex=5, color="muted"),
                        text(value, flex=3, align="end"),
                    ],
                }
            )
    if note:
        contents.append(text(note, size="caption", color="muted"))
    card = bubble(title, contents)
    card["styles"]["body"]["backgroundColor"] = FLEX_THEME["colors"]["surface"]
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
