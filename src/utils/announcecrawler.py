from datetime import date

from linebot.v3.messaging import (
    CarouselColumn,
    Sender,
    TextMessage,
    URIAction,
)

from src.core.locale import message, ui
from src.utils import nthuapi
from templates.messages.flex_theme import carousel_message
from templates.messages.result_message import result_reply


def _normalize(title) -> str:
    """API 的佈告欄名稱有時含多餘空白（如「最新公告  - 清華書院」），比對前先壓平。"""
    return " ".join(str(title or "").split())


async def get(
    department_name,
    announcement_title,
    *,
    intro: str,
    language: str = "zh-tw",
    alttext: str | None = None,
):
    """
    取得 Rpage 公告的資料，並且轉換成 Soft Glass Flex 輪播。
    Args:
        department_name (str): 系所名稱
        announcement_title (str): 佈告欄名稱（不是 API 的文章標題篩選）
        intro (str): 有結果時才送出的開場文字。
        alttext (str): Line 在無法顯示 FlexMessage 時的替代文字
    Returns:
        回覆陣列。沒有公告時只回傳 TextMessage。
    """
    params = {
        "department": department_name,
        "language": language,
    }
    data = await nthuapi.get("/announcements", params=params)
    wanted = _normalize(announcement_title)
    columns = []
    dates = []
    for board in data or []:
        if board.get("language") != language:
            continue
        if wanted and _normalize(board.get("title")) != wanted:
            continue
        for article in board.get("articles", []):
            link = article.get("link") or board.get("link")
            if not link:
                continue
            title = ui(article.get("title"), article.get("title_en") or article.get("title"))
            title = title or ui("未命名公告", "Untitled notice")
            if len(title) > 40:
                title = title[:37] + "..."
            try:
                dates.append(date.fromisoformat(article.get("date")))
            except TypeError, ValueError:
                pass
            columns.append(
                CarouselColumn(
                    title=title,
                    text=ui("發布日期：", "Published: ")
                    + (article.get("date") or ui("未知", "Unknown")),
                    actions=[URIAction(label=ui("更多資訊", "Read more"), uri=link)],
                )
            )
            if len(columns) == 10:
                break
        if len(columns) == 10:
            break
    if not columns:
        return [
            TextMessage(
                text=ui(
                    "目前沒有符合條件的公告，請稍後再試",
                    "No matching announcements. Please try again later.",
                )
            )
        ]

    alttext = alttext or ui("清華校園情報員", "NTHU campus assistant")
    carousel_template = carousel_message(
        alt_text=alttext,
        sender=Sender(name=ui(alttext, "NTHU notices")),
        columns=columns,
    )

    detail = message("result.published", date=max(dates).isoformat()) if dates else ""
    return result_reply([carousel_template], intro, detail)
