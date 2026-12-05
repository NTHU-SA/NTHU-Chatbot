"""Shared LINE cards for the transport menu and query results."""

from linebot.v3.messaging import FlexContainer, FlexMessage

from .flex_theme import bubble, button, inset, text


def postback(label: str, command: str) -> dict:
    return {"type": "postback", "label": label, "data": command, "displayText": label}


def website(label: str, url: str) -> dict:
    return {"type": "uri", "label": label, "uri": url}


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
