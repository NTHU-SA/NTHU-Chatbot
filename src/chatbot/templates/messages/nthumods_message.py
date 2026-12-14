from urllib.parse import urlencode

from linebot.v3.messaging import FlexContainer, FlexMessage, TextMessage

from .flex_theme import menu_card

BASE_URL = "https://nthumods.com"


def nthumods_url(path: str, lang: str, **params: str) -> str:
    url = f"{BASE_URL}/{lang}/{path}"
    return f"{url}?{urlencode(params)}" if params else url


def external_action(label: str, path: str, lang: str, **params: str) -> dict:
    return {"type": "uri", "label": label[:20], "uri": nthumods_url(path, lang, **params)}


def deeplink_reply(
    title: str,
    prompt: str,
    groups: list[tuple[str, list[dict]]],
    *,
    subtitle: str,
) -> list[TextMessage | FlexMessage]:
    cards = [
        menu_card(group_title, actions, subtitle=subtitle, primary=False)
        for group_title, actions in groups
    ]
    contents = cards[0] if len(cards) == 1 else {"type": "carousel", "contents": cards}
    return [
        TextMessage(text=prompt),
        FlexMessage(alt_text=title, contents=FlexContainer.from_dict(contents)),
    ]
