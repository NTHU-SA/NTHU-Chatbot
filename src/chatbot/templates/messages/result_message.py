"""LINE 查詢結果的開場文字。每次回覆只加一則，保留最後一張卡的 Quick Reply。"""

from collections.abc import Iterable
from datetime import datetime

from linebot.v3.messaging import FlexMessage, TextMessage

from chatbot.application.models.transport import TZ
from chatbot.core.locale import message

MAX_REPLY_MESSAGES = 5


def result_reply(cards: list[FlexMessage], intro: str, detail: str = "") -> list:
    # 餐廳清單可能已用滿五則，不能為了開場白少送一整組結果。
    if not cards or len(cards) >= MAX_REPLY_MESSAGES:
        return cards
    return [TextMessage(text="\n".join(filter(None, (intro, detail)))), *cards]


def query_time(moment: datetime) -> str:
    return message("result.queried", time=moment.strftime("%Y-%m-%d %H:%M"))


def transport_reply(
    cards: list[FlexMessage], intro: str, stamps: Iterable[datetime | None]
) -> list:
    # 避免以查詢或快取命中時間代替即時資料時間。雙向輪播取兩張最早的有效時間。
    earliest = min((stamp for stamp in stamps if stamp), default=None)
    if not earliest:
        return cards
    detail = message("result.updated", time=earliest.astimezone(TZ).strftime("%Y-%m-%d %H:%M"))
    return result_reply(cards, intro, detail)
