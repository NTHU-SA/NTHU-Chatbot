import asyncio
import re
from datetime import datetime, timedelta

from linebot.v3.messaging import (
    FlexContainer,
    FlexMessage,
    ImageMessage,
    QuickReply,
    QuickReplyItem,
    TextMessage,
)

from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import SHUTTLE_FILTERS, action_data, button_action
from src.application.models.transport import CAMPUS_STOPS, TZ
from src.core.config import transport_enabled
from src.core.locale import choice_text, current_locale, message, ui
from src.utils import announcecrawler, nthuapi
from templates.messages.bus_message import (
    bus_menu_bubble,
    bus_reply,
    direction_bubble,
    direction_title,
    runs_today,
    short_stop,
    shuttle_resources,
)
from templates.messages.result_message import query_time, result_reply
from templates.messages.transport_message import transport_card, transport_disabled

STATIC_URL = "https://data.nthusa.tw"
# 多跟 API 要一些班次：停駛的濾掉之後才湊得滿使用者要的數量，而且每條線
# 各一張卡 —— 班次少的線（例如南大專車）要在這個範圍內出現才會有卡
API_FETCH_LIMIT = 30
DIRECTION_NAMES = {
    "up": ("上山", "Uphill"),
    "down": ("下山", "Downhill"),
    "all": ("雙向", "All directions"),
}
DAY_NAMES = {
    "current": ("今日", "Today"),
    "weekday": ("平日", "Weekday"),
    "weekend": ("假日", "Weekend"),
}

STOP_IDS = {name: key for key, (name, _) in CAMPUS_STOPS.items()}


def shuttle_stop_name(params):
    stop = CAMPUS_STOPS.get(params.get("stop"))
    return stop[0] if stop else params.get("stop_name")


def shuttle_stop_params(name):
    return {"stop": STOP_IDS[name]} if name in STOP_IDS else {"stop_name": name}


def shuttle_filters(params):
    return {
        key: params[key]
        for key, pattern in SHUTTLE_FILTERS.items()
        if params.get(key) and re.fullmatch(pattern, params[key])
    }


def shuttle_quick_reply():
    action = button_action("transport.shuttle", ui("返回校巴", "Back to shuttle"))
    return QuickReply(items=[QuickReplyItem(action=action)])


def _stop_arrivals(schedules: list[dict]) -> list[dict]:
    """Convert canonical detailed schedules to the arrival-card view model.

    Data API 3.0.1 起，帶 `stop` 查詢時每班車都有頂層的 `arrive_time`（到這一站
    的時間），不必再從 `stops_time` 裡找。`stops_time` 只用來列出經過的站。
    """
    if not isinstance(schedules, list):
        raise ValueError("Invalid bus schedule response")
    arrivals = []
    for schedule in schedules:
        departure = schedule["dep_info"]
        arrive_time = schedule.get("arrive_time")
        if not arrive_time:
            raise ValueError("Bus schedule omitted the arrival time at the requested stop")
        arrivals.append(
            {
                "arrive_time": arrive_time,
                "dep_time": departure["time"],
                "dep_stop": departure["dep_stop"],
                "description": departure["description"],
                "bus_type": departure["bus_type"],
                "line": departure.get("line", ""),
                "stops": [item["stop"] for item in schedule.get("stops_time", [])],
            }
        )
    return arrivals


def _day_kind(moment: datetime) -> str:
    # 國定假日會被當成平日 —— 校方 API 沒有行事曆，連假的班表要靠公告看板
    return "weekend" if moment.isoweekday() >= 6 else "weekday"


async def _day_bounds(
    stop_name: str, direction: str, moment: datetime, *, route: str = "all"
) -> tuple[str | None, str | None] | None:
    """當日首末班到站時間；查不到時回 `None`。

    `day=current` 只回「從現在起還剩的車」，所以判斷「尚未發車」或「末班車已過」
    必須另外問整天的班表。這份班表是靜態的，沿用預設快取。只需要每班車到這一站
    的時間（頂層 `arrive_time`），所以不要 `details`，回應小很多。

    回 `None`（查詢失敗）和回 `(None, None)`（那天真的沒有班次）是兩回事：
    前者不能拿來跟使用者說「今日無班次」。

    `moment` 那天停駛的班次不算：週五的「今日首班」不能是一班週五不開的車。
    """
    try:
        schedules = await nthuapi.get(
            "/buses/schedule",
            params={
                "day": _day_kind(moment),
                "limit": 200,
                "route": route,
                "direction": direction,
                "stop": stop_name,
            },
        )
    except ValueError:
        return None
    if not isinstance(schedules, list):
        return None
    try:
        times = sorted(
            schedule["arrive_time"]
            for schedule in schedules
            if runs_today(schedule.get("description"), moment.weekday())
        )
    except KeyError, TypeError:
        return None
    return (times[0], times[-1]) if times else (None, None)


@command_handler.add_default_menu()
def bus_menu(event, *, expanded: bool | None = None):
    if expanded is None:
        expanded = transport_enabled()
    lang = current_locale.get()
    return [
        TextMessage(
            text=ui(
                (
                    "本汪可以查班次，也能幫你找單車 🐾"
                    if expanded
                    else "準備搭校巴嗎？本汪來帶路 🐾"
                ),
                "Woof! Let’s plan your trip.",
            )
        ),
        FlexMessage(
            alt_text=(
                ui("校園交通", "Transport") if expanded else ui("校園公車", "Campus Shuttle")
            ),
            contents=FlexContainer.from_dict(bus_menu_bubble(expanded=expanded, lang=lang)),
        ),
    ]


@command_handler.add_command("校巴班表")
def campus_day_menu(event):
    if not transport_enabled():
        return transport_disabled()
    raw = event.params
    stop_name = shuttle_stop_name(raw)
    params = shuttle_filters(raw)
    service_day = params.pop("day", None)
    key = "transport.shuttle"
    if stop_name:
        key = "shuttle.arrivals"
        params.update(shuttle_stop_params(stop_name), direction=raw.get("direction", "up"))
    return transport_card(
        ui("校巴班表", "Shuttle timetable"),
        prompt=ui(
            "想看今天接下來的車，還是先查別天的班表？",
            "Do you need upcoming shuttles or the regular timetable?",
        ),
        choices=[
            action_data(
                key,
                ui(zh, en),
                display_text=ui(
                    f"我想看{zh}",
                    (
                        "Show me upcoming shuttles."
                        if day == "current"
                        else f"Show me the {day} timetable."
                    ),
                ),
                **params,
                day=day,
            )
            for day, zh, en in [
                ("current", "今天接下來的班次", "Upcoming today"),
                ("weekday", "平日班表", "Weekdays"),
                ("weekend", "假日班表", "Weekends"),
            ]
        ],
        actions=[action_data(key, message("nav.back"), **params, day=service_day)],
        recommend_first=True,
    )


@command_handler.add_command("校巴")
def select_route(event):
    """方向卡的選項與相關連結都放在 Quick Reply。

    返回與相關連結由這裡一併附上，不靠呼叫端外掛 —— 從班表按「平日班表」會
    回到這張卡，那條路徑上沒有人補，使用者會卡在只有上山下山的畫面。
    """
    lang = current_locale.get()
    preserved = shuttle_filters(event.params)
    quick_reply = QuickReply(
        items=[
            QuickReplyItem(
                action=button_action(
                    "shuttle.stops",
                    ui(zh, en),
                    display_text=ui(
                        f"我要{DIRECTION_NAMES[direction][0]}！",
                        f"I’m heading {DIRECTION_NAMES[direction][1].lower()}.",
                    ),
                    direction=direction,
                    **preserved,
                )
            )
            for direction, zh, en in (
                ("up", "⬆️ 我要上山（台積館/南大校區）", "⬆️ Uphill · TSMC"),
                ("down", "⬇️ 我要下山（北校門/綜二）", "⬇️ Downhill · N Gate"),
            )
        ]
        + [
            QuickReplyItem.from_dict({"action": resource})
            for resource in (
                *shuttle_resources(lang),
                action_data("transport.open", ui("返回交通", "Transport menu")),
            )
        ]
    )
    return [
        TextMessage(
            text=ui("好呀！你要上山還是下山？", "Sure! Are you heading uphill or downhill?")
        ),
        FlexMessage(
            alt_text=direction_title(lang),
            contents=FlexContainer.from_dict(direction_bubble(lang)),
            quick_reply=quick_reply,
        ),
    ]


@command_handler.add_command("校巴站點")
async def select_stops(event):
    params = event.params
    direction = params.get("direction", "up")
    lang = current_locale.get()
    preserved = shuttle_filters(params)
    if direction not in DIRECTION_NAMES:
        return [
            TextMessage(
                text=ui("未知的公車方向，請重新選擇", "Unknown direction. Please choose again."),
                quick_reply=shuttle_quick_reply(),
            )
        ]
    stops_data = await nthuapi.get("/buses/stops")
    if not stops_data:
        return [
            TextMessage(
                text=ui(
                    "😵‍💫 抱歉，目前無法取得站點資料，請稍後再試",
                    "😵‍💫 Stops are unavailable. Please try again later.",
                ),
                quick_reply=shuttle_quick_reply(),
            )
        ]

    ordered_stops = list(stops_data[:11])
    if direction == "down":
        ordered_stops.reverse()

    quick_reply_items = []
    for stop in ordered_stops:
        stop_name = stop["name"]
        label = short_stop(stop_name, lang)
        quick_reply_items.append(
            QuickReplyItem(
                action=button_action(
                    "shuttle.arrivals",
                    label[:20],
                    display_text=ui(f"我想從{stop_name}上車", f"I’m boarding at {label}."),
                    direction=direction,
                    **shuttle_stop_params(stop_name),
                    **preserved,
                )
            )
        )

    # 八個站做成卡片的話，手機上會同時出現八列的卡和八顆 Quick Reply，
    # 同一份清單出現兩次，所以只留較輕的 Quick Reply（LINE 電腦版也會顯示）。
    quick_reply_items.extend(
        [
            QuickReplyItem(
                action=button_action(
                    "transport.shuttle",
                    ui("重新選擇方向", "Change direction"),
                    **preserved,
                )
            ),
            QuickReplyItem(
                action=button_action("transport.open", ui("返回交通", "Transport menu"))
            ),
        ]
    )
    quick_reply = QuickReply(items=quick_reply_items)
    return [
        TextMessage(
            text=ui(
                "你想在哪一站搭校巴？",
                "Choose the shuttle stop you are boarding from",
            ),
            quick_reply=quick_reply,
        )
    ]


@command_handler.add_command("校巴到站")  # 處理使用者選擇站點後的查詢
async def query_stop_bus(event):
    """查詢指定站點的公車到站資訊"""
    params = event.params
    lang = current_locale.get()
    stop_name = shuttle_stop_name(params)
    if not stop_name:
        return [
            TextMessage(
                text=ui(
                    "🤔 站點名稱錯誤，請重新選擇",
                    "🤔 Invalid stop. Please choose again.",
                )
            )
        ]

    try:
        limit = min(12, max(1, int(params.get("limit", 5))))
    except TypeError, ValueError:
        return [
            TextMessage(
                text=ui(
                    "班次數量必須是整數，請重新查詢",
                    "The number of trips must be an integer. Please try again.",
                )
            )
        ]

    query_params = {
        "day": params.get("day", "current"),
        "limit": API_FETCH_LIMIT,
        "route": params.get("route", "all"),
        "direction": params.get("direction", "up"),
        "stop": stop_name,
        "details": True,
    }
    if query_params["route"] not in {"all", "main", "nanda"}:
        return [
            TextMessage(
                text=ui("未知的公車路線，請重新選擇", "Unknown route. Please choose again.")
            )
        ]
    if query_params["day"] not in DAY_NAMES:
        return [
            TextMessage(
                text=ui(
                    "未知的公車營運日，請重新選擇",
                    "Unknown service day. Please choose again.",
                )
            )
        ]
    if query_params["direction"] not in DIRECTION_NAMES:
        return [
            TextMessage(
                text=ui(
                    "未知的公車方向，請重新選擇",
                    "Unknown direction. Please choose again.",
                )
            )
        ]
    if params.get("time"):
        query_params["time"] = params["time"]
    schedules = await nthuapi.get("/buses/schedule", params=query_params, cache=False)
    # 截斷留到過濾之後做，否則前幾班剛好都停駛就會誤判成沒有車
    bus_stop_info = _stop_arrivals(schedules)

    now = datetime.now(TZ)
    direction = query_params["direction"]
    direction_name = ui(*DIRECTION_NAMES[direction])
    # 指定平日／假日時，「現在幾點」與「今天星期幾」都不是判斷依據
    today_only = query_params["day"] == "current"
    first_time = last_time = tomorrow_first = None
    hours_known = True
    if today_only:
        today_bounds, tomorrow_bounds = await asyncio.gather(
            _day_bounds(stop_name, direction, now, route=query_params["route"]),
            _day_bounds(
                stop_name,
                direction,
                now + timedelta(days=1),
                route=query_params["route"],
            ),
        )
        hours_known = today_bounds is not None
        if today_bounds:
            first_time, last_time = today_bounds
        if tomorrow_bounds:
            tomorrow_first = tomorrow_bounds[0]

    preserved = shuttle_filters(params | {"route": query_params["route"], "limit": str(limit)})
    stop_params = shuttle_stop_params(stop_name) | {"direction": direction}

    container = bus_reply(
        bus_stop_info,
        stop_name,
        direction_name,
        direction=direction,
        filters=preserved,
        first_time=first_time,
        last_time=last_time,
        tomorrow_first=tomorrow_first,
        limit=limit,
        today_only=today_only,
        hours_known=hours_known,
        now=now,
        lang=lang,
    )

    day_name = ui(*DAY_NAMES[query_params["day"]])
    title = ui(
        f"{stop_name} · {day_name}{direction_name}校巴",
        f"{short_stop(stop_name, lang)} · {day_name} · {direction_name}",
    )
    flex_message = FlexMessage(
        alt_text=title[:400],
        contents=FlexContainer.from_dict(container),
        quickReply=QuickReply(
            items=[
                QuickReplyItem(
                    action=button_action(
                        key,
                        ui(zh, en),
                        display_text=choice_text(key) if key == "shuttle.timetable" else None,
                        **options,
                    )
                )
                for key, zh, en, options in (
                    ("shuttle.arrivals", "🔁 重新整理", "🔁 Refresh", stop_params | preserved),
                    ("transport.shuttle", "🚍 重新選擇方向", "🚍 Change direction", preserved),
                    (
                        "shuttle.stops",
                        "🚏 重新選擇站點",
                        "🚏 Change stop",
                        {"direction": direction} | preserved,
                    ),
                    ("shuttle.timetable", "班表", "Timetable", stop_params | preserved),
                    ("transport.open", "🚍 回到選單", "🚍 Main menu", {}),
                )
                if key != "shuttle.timetable" or transport_enabled()
            ]
        ),
    )
    if container["type"] != "carousel":
        # 無班次或無法確認時，只交代查詢條件。
        return result_reply([flex_message], title, query_time(now))
    return result_reply(
        [flex_message],
        message("result.shuttle", day=day_name, direction=direction_name),
        query_time(now),
    )


@command_handler.add_command("校巴公告")
async def bus_announce(event):
    # 「最新公告」是事務組的大雜燴看板，前幾筆常是垃圾清運與環境消毒；
    # 公車消息有自己的專屬看板。
    announce = await announcecrawler.get(
        "事務組",
        "校園公車暨巡迴公車公告",
        alttext=ui("校巴公告", "Shuttle notices"),
        intro=message("result.notices"),
    )
    announce[-1].quick_reply = shuttle_quick_reply()
    return announce


def route_images(campus: str) -> list[ImageMessage]:
    images = []
    for index in range(2):
        url = f"{STATIC_URL}/buses/images/{campus}_{index}.jpg"
        images.append(ImageMessage(original_content_url=url, preview_image_url=url))
    images[-1].quick_reply = shuttle_quick_reply()
    return images


@command_handler.add_command("校本部路線圖")
def main_campus_bus_img(event):
    return route_images("main")


@command_handler.add_command("南大專車路線圖")
def minor_campus_bus_img(event):
    return route_images("nanda")
