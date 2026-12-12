import asyncio
import re
from datetime import datetime, timedelta, timezone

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
from src.core.config import transport_enabled
from src.core.locale import ui
from src.utils import announcecrawler, nthuapi
from templates.messages.bus_message import (
    bus_menu_bubble,
    bus_reply,
    direction_bubble,
    direction_title,
    message_language,
    runs_today,
    short_stop,
    shuttle_resources,
    tr,
)

STATIC_URL = "https://data.nthusa.tw"
# 多跟 API 要一些班次：停駛的濾掉之後才湊得滿使用者要的數量，而且每條線
# 各一張卡 —— 班次少的線（例如南大專車）要在這個範圍內出現才會有卡
API_FETCH_LIMIT = 30
TZ = timezone(timedelta(hours=8))
DIRECTION_NAMES = {"up": "上山", "down": "下山", "all": "雙向"}
DIRECTION_NAMES_EN = {"up": "Uphill", "down": "Downhill", "all": "All directions"}
DAY_NAMES = {"current": "今日", "weekday": "平日", "weekend": "假日"}

CAMPUS_STOPS = {
    "north": ("北校門口", "North Gate"),
    "general2": ("綜二館", "General Building II"),
    "maple": ("楓林小徑", "Maple Trail"),
    "humanities": ("人社院&生科館", "Humanities & Life Sci"),
    "tsmc": ("台積館", "TSMC Building"),
    "parking": ("奕園停車場", "Yiyuan Parking"),
    "south": ("教育學院大樓&南門停車場", "South Gate"),
    "nanda": ("南大校區校門口右側(食品路校牆邊)", "Nanda Campus"),
}


STOP_IDS = {name: key for key, (name, _) in CAMPUS_STOPS.items()}


def shuttle_stop_params(name):
    return {"stop": STOP_IDS[name]} if name in STOP_IDS else {"stop_name": name}


def shuttle_filters(params):
    return {
        key: params[key]
        for key, pattern in SHUTTLE_FILTERS.items()
        if params.get(key) and re.fullmatch(pattern, params[key])
    }


def shuttle_back(lang):
    return button_action("transport.shuttle", tr(lang, "返回接駁車", "Back to shuttle"), lang=lang)


def shuttle_quick_reply(lang):
    return QuickReply(items=[QuickReplyItem(action=shuttle_back(lang))])


def _stop_arrivals(schedules: list[dict], stop_name: str) -> list[dict]:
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
    lang = message_language(event)
    return [
        FlexMessage(
            alt_text=(
                tr(lang, "校園交通", "Transport")
                if expanded
                else tr(lang, "校園接駁車", "Campus Shuttle")
            ),
            contents=FlexContainer.from_dict(bus_menu_bubble(expanded=expanded, lang=lang)),
        )
    ]


@command_handler.add_command("接駁車")
def shuttle_menu(event):
    return select_route(event)


@command_handler.add_command("語言")
def change_language(event):
    return bus_menu(event)


@command_handler.add_command_with_menu(
    name="動態公車查詢",
    menu_key="shuttle.direction",
    title="🚌 動態公車查詢",
    description="點擊這裡查詢各站點公車到站時間",
    actions=[button_action("shuttle.direction", "動態公車查詢")],
)
def select_route(event):
    """方向只是二選一，用泡泡加 Quick Reply 就夠，不開 Flex 卡。

    返回與相關連結由這裡一併附上，不靠呼叫端外掛 —— 從班表按「平日班表」會
    回到這張卡，那條路徑上沒有人補，使用者會卡在只有上山下山的畫面。
    """
    lang = message_language(event)
    preserved = shuttle_filters(event.params)
    quick_reply = QuickReply(
        items=[
            QuickReplyItem(
                action=button_action(
                    "shuttle.stops", tr(lang, zh, en), lang=lang, direction=direction, **preserved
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
                action_data("transport.open", tr(lang, "返回交通", "Transport menu"), lang=lang),
            )
        ]
    )
    return [
        FlexMessage(
            alt_text=direction_title(lang),
            contents=FlexContainer.from_dict(direction_bubble(lang)),
            quick_reply=quick_reply,
        )
    ]


@command_handler.add_command("選擇站點")
async def select_stops(events):
    stops_data = await nthuapi.get("/buses/stops")
    params = events.params
    direction = params.get("direction", "up")
    lang = message_language(events)
    preserved = shuttle_filters(params)
    if direction not in DIRECTION_NAMES:
        return [
            TextMessage(
                text=tr(
                    lang, "未知的公車方向，請重新選擇", "Unknown direction. Please choose again."
                ),
                quick_reply=shuttle_quick_reply(lang),
            )
        ]
    if not stops_data:
        return [
            TextMessage(
                text=tr(
                    lang,
                    "😵‍💫 抱歉，目前無法取得站點資料，請稍後再試",
                    "😵‍💫 Stops are unavailable. Please try again later.",
                ),
                quick_reply=shuttle_quick_reply(lang),
            )
        ]

    quick_reply_items = []
    for stop in stops_data[:11]:
        stop_name = stop["name"]
        label = short_stop(stop_name, lang)
        quick_reply_items.append(
            QuickReplyItem(
                action=button_action(
                    "shuttle.arrivals",
                    label[:20],
                    lang=lang,
                    display_text=tr(
                        lang, f"查詢{stop_name}站點公車", f"Check shuttle arrivals at {label}"
                    ),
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
                    "shuttle.direction",
                    tr(lang, "重新選擇方向", "Change direction"),
                    lang=lang,
                    **preserved,
                )
            ),
            QuickReplyItem(action=shuttle_back(lang)),
        ]
    )
    quick_reply = QuickReply(items=quick_reply_items)
    return [
        TextMessage(
            text=tr(
                lang,
                "請選擇你要搭乘的公車站點",
                "Choose the shuttle stop you are boarding from",
            ),
            quick_reply=quick_reply,
        )
    ]


@command_handler.add_command("查詢站點與方向")  # 處理使用者選擇站點後的查詢
async def query_stop_bus(event):
    """查詢指定站點的公車到站資訊"""
    params = event.params
    lang = message_language(event)
    stop_name = CAMPUS_STOPS.get(params.get("stop"), (params.get("stop_name"),))[0]
    if not stop_name:
        return [
            TextMessage(
                text=tr(
                    lang,
                    "🤔 站點名稱錯誤，請重新選擇",
                    "🤔 Invalid stop. Please choose again.",
                )
            )
        ]

    try:
        limit = min(12, max(1, int(params.get("limit", params.get("limits", 5)))))
    except TypeError, ValueError:
        return [
            TextMessage(
                text=tr(
                    lang,
                    "班次數量必須是整數，請重新查詢",
                    "The number of trips must be an integer. Please try again.",
                )
            )
        ]

    query_params = {
        "day": params.get("day", "current"),
        "limit": API_FETCH_LIMIT,
        "route": params.get("route", params.get("bus_type", "all")),
        "direction": params.get("direction", "up"),
        "stop": stop_name,
        "details": True,
    }
    if query_params["route"] not in {"all", "main", "nanda"}:
        return [
            TextMessage(
                text=tr(lang, "未知的公車路線，請重新選擇", "Unknown route. Please choose again.")
            )
        ]
    if query_params["day"] not in DAY_NAMES:
        return [
            TextMessage(
                text=tr(
                    lang,
                    "未知的公車營運日，請重新選擇",
                    "Unknown service day. Please choose again.",
                )
            )
        ]
    if query_params["direction"] not in DIRECTION_NAMES:
        return [
            TextMessage(
                text=tr(
                    lang,
                    "未知的公車方向，請重新選擇",
                    "Unknown direction. Please choose again.",
                )
            )
        ]
    if params.get("time"):
        query_params["time"] = params["time"]
    schedules = await nthuapi.get("/buses/schedule", params=query_params, cache=False)
    # 截斷留到過濾之後做，否則前幾班剛好都停駛就會誤判成沒有車
    bus_stop_info = _stop_arrivals(schedules, stop_name)

    now = datetime.now(TZ)
    direction = query_params["direction"]
    direction_name = (DIRECTION_NAMES_EN if lang == "en" else DIRECTION_NAMES)[direction]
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

    day_name = (
        {
            "current": "Today",
            "weekday": "Weekday",
            "weekend": "Weekend",
        }[query_params["day"]]
        if lang == "en"
        else DAY_NAMES[query_params["day"]]
    )
    info_message = tr(
        lang,
        f"🚌 【{stop_name}】{day_name}{direction_name}公車資訊\n"
        f"更新時間：{now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"🚌 {short_stop(stop_name, lang)} · {day_name} · {direction_name}\n"
        f"Updated: {now.strftime('%Y-%m-%d %H:%M:%S')} (Taiwan time)",
    )

    flex_message = FlexMessage(
        alt_text=info_message,
        contents=FlexContainer.from_dict(container),
        quickReply=QuickReply(
            items=[
                QuickReplyItem(action=button_action(key, tr(lang, zh, en), lang=lang, **options))
                for key, zh, en, options in (
                    ("shuttle.arrivals", "🔁 重新整理", "🔁 Refresh", stop_params | preserved),
                    ("shuttle.direction", "🚍 重新選擇方向", "🚍 Change direction", preserved),
                    (
                        "shuttle.stops",
                        "🚏 重新選擇站點",
                        "🚏 Change stop",
                        {"direction": direction} | preserved,
                    ),
                    ("shuttle.timetable", "班表", "Timetable", stop_params | preserved),
                    ("transport.open", "🚍 回到選單", "🚍 Main menu", {}),
                )
            ]
        ),
    )
    return [TextMessage(text=info_message), flex_message]


@command_handler.add_command_with_menu(
    name="最新公車資訊公告",
    menu_key="shuttle.notices",
    title="🚌 最新公車資訊公告",
    description="點擊這裡查詢最新的公車資訊公告",
    actions=[button_action("shuttle.notices", "最新公車資訊公告")],
)
async def bus_announce(event):  # 最新公車資訊公告
    # 「最新公告」是事務組的大雜燴看板，前幾筆常是垃圾清運與環境消毒；
    # 公車消息有自己的專屬看板。
    announce = await announcecrawler.get(
        "事務組", "校園公車暨巡迴公車公告", alttext=ui("清華校園情報員", "Shuttle notices")
    )
    announce.quick_reply = shuttle_quick_reply(message_language(event))
    return [announce]


@command_handler.add_command_with_menu(
    name="校本部公車",
    menu_key="shuttle.main_map",
    title="🚌 校本部公車",
    description="點擊這裡查詢校本部公車路線圖",
    actions=[button_action("shuttle.main_map", "校本部公車")],
)
def main_campus_bus_img(event):  # 校本部公車
    main_campus_bus_img_list = [
        "/buses/images/main_0.jpg",
        "/buses/images/main_1.jpg",
    ]
    for index, img in enumerate(main_campus_bus_img_list):
        yield ImageMessage(
            original_content_url=STATIC_URL + img,
            preview_image_url=STATIC_URL + img,
            quick_reply=shuttle_quick_reply(message_language(event)) if index == 1 else None,
        )


@command_handler.add_command_with_menu(
    name="南大專車",
    menu_key="shuttle.nanda_map",
    title="🚌 南大專車",
    description="點擊這裡查詢南大專車路線圖",
    actions=[button_action("shuttle.nanda_map", "南大專車")],
)
def minor_campus_bus_img(event):  # 南大專車
    minor_campus_bus_img_list = [
        "/buses/images/nanda_0.jpg",
        "/buses/images/nanda_1.jpg",
    ]
    for index, img in enumerate(minor_campus_bus_img_list):
        yield ImageMessage(
            original_content_url=STATIC_URL + img,
            preview_image_url=STATIC_URL + img,
            quick_reply=shuttle_quick_reply(message_language(event)) if index == 1 else None,
        )
