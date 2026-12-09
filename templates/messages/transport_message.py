"""Bus-first LINE cards for TDX and shared transport results."""

from linebot.v3.messaging import FlexContainer, FlexMessage, QuickReply

from .bus_message import tr
from .flex_theme import FLEX_THEME, bubble, button, inset, text


def postback(label: str, command: str) -> dict:
    return {"type": "postback", "label": label, "data": command}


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
            contents=FlexContainer.from_dict(bubble(title, contents, actions)),
        )
    ]


def comparison(title, rows, *, actions, note="", heading="", columns=(), widths=(3, 2)):
    """Render one wrapping grid. All rows share the same column widths."""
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
                "contents": [
                    text(
                        str(cell),
                        flex=width,
                        size="caption" if columns and not index else "body",
                        align="end" if i == len(cells) - 1 else "start",
                    )
                    for i, (cell, width) in enumerate(zip(cells, widths, strict=True))
                ],
            }
        )
    if note:
        contents.append(text(note, size="caption", color="muted"))
    card = bubble(title, contents)
    surface = FLEX_THEME["colors"]["surface"]
    card["header"]["backgroundColor"] = surface
    card["styles"]["body"]["backgroundColor"] = surface
    return [
        FlexMessage(
            alt_text=" · ".join(filter(None, [title, heading])),
            contents=FlexContainer.from_dict(card),
            quick_reply=_quick_reply(actions),
        )
    ]


def availability_message(items, *, title, note, actions, lang):
    rows = []
    for item in items:
        name = item["name"]
        if item["status"] != "live":
            name += "\n" + item["message"]
        rows.append((name, item.get("rent", "—"), item.get("return", "—")))
    return comparison(
        title,
        rows,
        columns=(tr(lang, "站點", "Station"), tr(lang, "可借", "Bikes"), tr(lang, "可還", "Docks")),
        widths=(4, 2, 2),
        actions=actions,
        note=note,
    )
