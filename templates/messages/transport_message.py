"""Bus-first LINE cards for TDX and shared transport results."""

from linebot.v3.messaging import FlexContainer, FlexMessage, QuickReply

from .bus_message import tr, transit_result_card
from .flex_theme import FLEX_THEME, bubble, button, inset, text


def postback(label: str, command: str) -> dict:
    return {"type": "postback", "label": label, "data": command, "displayText": label}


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
) -> list[FlexMessage]:
    contents = []
    for label, value in rows or []:
        contents.append(
            inset([text(value, size="value", weight="bold"), text(label, color="muted")])
        )
    contents.extend(
        button(choice, primary=not rows and index == 0)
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


def arrival_message(
    items: list[dict],
    *,
    alt_text: str,
    actions: list[dict],
    empty_title: str,
    note: str,
) -> list[FlexMessage]:
    if not items:
        return [
            FlexMessage(
                alt_text=empty_title,
                contents=FlexContainer.from_dict(
                    bubble(
                        empty_title,
                        [text(note, color="muted")],
                    )
                ),
                quick_reply=_quick_reply(actions),
            )
        ]
    cards = [
        transit_result_card(
            item["title"],
            item["subtitle"],
            item["primary"],
            item["secondary"],
            details=[
                text(detail, size="caption", color="muted") for detail in item.get("details", [])
            ],
            notes=[text(note, size="caption", color="muted")],
        )
        for item in items
    ]
    contents = cards[0] if len(cards) == 1 else {"type": "carousel", "contents": cards}
    return [
        FlexMessage(
            alt_text=alt_text,
            contents=FlexContainer.from_dict(contents),
            quick_reply=_quick_reply(actions),
        )
    ]


def _count_box(label: str, value: int, lang: str) -> dict:
    return {
        "type": "box",
        "layout": "vertical",
        "flex": 1,
        "contents": [
            text(str(value), size="arrival", weight="bold"),
            text(
                tr(
                    lang,
                    "可借" if label == "rent" else "可還",
                    "bikes" if label == "rent" else "docks",
                ),
                size="caption",
                color="muted",
            ),
        ],
    }


def availability_message(
    items: list[dict],
    *,
    title: str,
    note: str,
    actions: list[dict],
    lang: str,
) -> list[FlexMessage]:
    cards = []
    for item in items:
        if item["status"] == "live":
            value = {
                "type": "box",
                "layout": "horizontal",
                "spacing": FLEX_THEME["spacing"]["item_gap"],
                "contents": [
                    _count_box("rent", item["rent"], lang),
                    _count_box("return", item["return"], lang),
                ],
            }
        else:
            value = text(item["message"], size="value", weight="bold", color="muted")
        cards.append(
            bubble(
                item["name"],
                [
                    inset([value]),
                    text(note, size="caption", color="muted"),
                ],
            )
        )
    contents = cards[0] if len(cards) == 1 else {"type": "carousel", "contents": cards}
    return [
        FlexMessage(
            alt_text=title,
            contents=FlexContainer.from_dict(contents),
            quick_reply=_quick_reply(actions),
        )
    ]
