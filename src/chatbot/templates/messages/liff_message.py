from urllib.parse import quote

from linebot.v3.messaging import FlexContainer, FlexMessage

from chatbot.core.locale import current_locale, message

from .flex_theme import bubble, inset, text

MAX_QUESTION_CHARS = 500
MAX_SESSION_KEY_CHARS = 64
PREVIEW_CHARS = 120


def liff_url(
    liff_id: str,
    question: str | None = None,
    session_key: str | None = None,
    *,
    lang: str | None = None,
) -> str:
    """
    LIFF 網址。

    `session_key` 讓同一則泡泡永遠開啟同一個對話（後端 get-or-create）；
    `question` 以 `q` 傳遞，前端在對話是新的時候自動送出。
    """
    base = f"https://liff.line.me/{liff_id}"
    params = []
    if session_key:
        params.append(f"s={quote(session_key[:MAX_SESSION_KEY_CHARS], safe='')}")
    if question:
        params.append(f"q={quote(question[:MAX_QUESTION_CHARS], safe='')}")
    if lang:
        params.append(f"lang={lang}")
    return f"{base}?{'&'.join(params)}" if params else base


def open_web_chat(
    liff_id: str,
    question: str | None = None,
    *,
    session_key: str | None = None,
) -> FlexMessage:
    """
    一顆按鈕開啟 LIFF 對話的 Flex 泡泡。

    `question` 會顯示預覽並帶進 LIFF；`session_key` 綁定這則泡泡對應的對話。
    """
    title = message("liff.title")
    subtitle = message("liff.description")
    label = message("liff.open")

    body_contents = [text(subtitle, color="muted")]
    if question:
        body_contents.append(inset([text(question[:PREVIEW_CHARS], maxLines=3)]))

    actions = [
        {
            "type": "uri",
            "label": label,
            "uri": liff_url(liff_id, question, session_key, lang=current_locale.get()),
        },
    ]
    card = bubble(title, body_contents, actions)
    return FlexMessage(alt_text=title, contents=FlexContainer.from_dict(card))
