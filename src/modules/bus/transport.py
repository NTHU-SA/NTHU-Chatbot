"""Bilingual LINE entry points for campus and off-campus transport."""

import re
from datetime import datetime
from math import ceil
from types import SimpleNamespace

from log import logger
from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import CITY_ROUTE, PAGE, action_data
from src.core.config import transport_enabled
from src.core.locale import message
from src.infrastructure.transport.tdx import (
    TdxClient,
    TransportUnavailable,
    next_bus_time,
    source_time,
)
from src.modules.bus.bus import (
    CAMPUS_STOPS,
    TZ,
    bus_menu,
    query_stop_bus,
    select_route,
    shuttle_filters,
    shuttle_stop_params,
)
from templates.messages.bus_message import message_language, tr
from templates.messages.transport_message import (
    availability_message,
    comparison,
    comparison_carousel,
    transport_card,
    website,
)

tdx = TdxClient()
CITY_SITE = "https://hisatisfy.hccg.gov.tw/ibusWeb/Businfo/rt"
COACH_SITE = "https://www.howtai.com.tw/station"
BIKE_SITE = "https://www.youbike.com.tw/region/hccg/stations/"

CAMPUS_ROUTES = {
    "all": ("所有校車", "All shuttles"),
    "main": ("校本部", "Main campus"),
    "nanda": ("南大專車", "Nanda shuttle"),
}
CITY_STOPS = {
    "nanda": (("清大南大校區",), "Nanda Campus"),
    "north": (("北校門", "北校門口"), "NTHU North Gate"),
    "nthu": (("清華大學",), "NTHU"),
    "station": (("新竹轉運站",), "Hsinchu Bus Station"),
}
# 每個方向只列**可以上車**的站，終點不列 —— 沒有人在終點站等車。
# 往臺北：從新竹轉運站發車，沿途經馬偕、清華，終點臺北轉運站不列。
# 往新竹：從臺北轉運站發車，沿途經清華、馬偕，終點新竹轉運站不列。
COACH_BOARDING = {
    "1": (
        (("新竹轉運站",), "Hsinchu Bus Station"),
        (("馬偕醫院",), "MacKay Hospital"),
        (("清華大學",), "NTHU"),
    ),
    "0": (
        (("臺北轉運站",), "Taipei Bus Station"),
        (("清華大學",), "NTHU"),
        (("馬偕醫院",), "MacKay Hospital"),
    ),
}
# (TDX 站名, 中文顯示, 英文顯示)。三站都在清華大學，校名移到卡片標題，
# 每一列只留分得出彼此的那幾個字。
BIKE_STOPS = {
    "north": ("清華大學(北校門)", "北校門", "North Gate"),
    "delta": ("清華大學(台達館)", "台達館", "Delta Building"),
    "nanda": ("清華大學(南大校區)", "南大校區", "Nanda Campus"),
}
# 發車時間的排序偏移：即時估計最多幾千秒，加一天就一定排在它們後面。
ONE_DAY = 86400
STATUS = {
    # 只有在 TDX 沒給 NextBusTime 時才會用到 —— 有的話改寫出發車時間。
    1: ("尚未發車", "Not departed"),
    2: ("本站不停靠", "Does not stop here"),
    3: ("末班已過", "Last bus has passed"),
    4: ("今日停駛", "No service today"),
}


def language(event) -> str:
    default = "en" if getattr(event, "message", "").split(" ", 1)[0] == "@公車/transport" else "zh"
    return message_language(event, default)


def action(lang: str, label: str, view: str = "", **params) -> dict:
    key = {
        "": "transport.open",
        "市公車": "transport.city",
        "客運": "transport.coach",
        "YouBike": "transport.bike",
    }[view]
    return action_data(
        key, label, lang=lang, **{key: value for key, value in params.items() if value}
    )


def back(lang: str, view: str = "", **params) -> dict:
    return action(lang, message("nav.back", lang=lang), view, **params)


def refresh(lang: str, view: str, **params) -> dict:
    return action(lang, message("nav.refresh", lang=lang), view, **params)


def unavailable(lang: str) -> str:
    return tr(
        lang, "暫時無法取得資料，請稍後重試。", "Data is unavailable. Please try again later."
    )


def disabled(lang: str):
    return transport_card(
        tr(lang, "交通資訊", "Transport"),
        note=tr(lang, "交通資訊尚未開放。", "The transport menu is currently unavailable."),
    )


@command_handler.add_command("交通|transport")
def transport_menu(event):
    if not transport_enabled():
        return disabled(language(event))
    return bus_menu(event, expanded=True)


@command_handler.add_command("交通校車")
async def campus_view(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    route = event.params.get("route", "all")
    if route not in CAMPUS_ROUTES:
        route = "all"
    stop = event.params.get("stop")
    if stop not in CAMPUS_STOPS:
        return select_route(event)
    direction = event.params.get("direction", "up")
    if direction not in {"up", "down", "all"}:
        direction = "up"
    day = event.params.get("day", "current")
    if day not in {"current", "weekday", "weekend"}:
        day = "current"
    params = {
        **event.params,
        "lang": lang,
        "stop_name": CAMPUS_STOPS[stop][0],
        "route": route,
        "direction": direction,
        "day": day,
    }
    return await query_stop_bus(
        SimpleNamespace(params=params, message=getattr(event, "message", ""))
    )


@command_handler.add_command("交通班表")
def campus_day_menu(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    raw = event.params
    stop_name = CAMPUS_STOPS.get(raw.get("stop"), (raw.get("stop_name"),))[0]
    filters = shuttle_filters(raw)
    service_day = filters.pop("day", None)
    params = filters | (
        shuttle_stop_params(stop_name) | {"direction": raw.get("direction", "up")}
        if stop_name
        else {}
    )
    key = "shuttle.arrivals" if stop_name else "shuttle.direction"
    return transport_card(
        tr(lang, "校車班表", "Shuttle timetable"),
        choices=[
            action_data(
                key,
                tr(lang, zh, en),
                lang=lang,
                **params,
                day=day,
            )
            for day, zh, en in [
                ("current", "今日接下來班次", "Upcoming today"),
                ("weekday", "平日班表", "Weekdays"),
                ("weekend", "假日班表", "Weekends"),
            ]
        ],
        actions=[
            action_data(
                key,
                message("nav.back", lang=lang),
                lang=lang,
                **params,
                day=service_day,
            )
        ],
        recommend_first=True,
    )


def bus_view(row: dict, lang: str, kind: str, now: datetime) -> dict:
    route = row.get("SubRouteName") or row.get("RouteName") or {}
    route_name = route.get("En" if lang == "en" else "Zh_tw") or route.get("Zh_tw") or "—"
    direction = row.get("Direction")
    directions = (
        {0: ("往新竹", "To Hsinchu"), 1: ("往臺北", "To Taipei")}
        if kind == "coach"
        else {0: ("去程", "Outbound"), 1: ("返程", "Inbound"), 2: ("路線循環", "Loop")}
    )
    heading = tr(lang, *directions.get(direction, ("方向未提供", "Direction unavailable")))
    destination = row.get("DestinationStopName") or {}
    if isinstance(destination, dict):
        name = destination.get("En" if lang == "en" else "Zh_tw") or destination.get("Zh_tw")
        if name:
            heading = tr(lang, f"往{name}", f"To {name}")
    stamp = source_time(row, now)
    status = row.get("StopStatus")
    seconds = row.get("EstimateTime")
    primary = tr(lang, "無即時資訊", "No live estimate")
    sort_key = float("inf")
    if stamp and status == 0 and type(seconds) is int and seconds >= 0:
        remaining = seconds - max(0, (now - stamp).total_seconds())
        if remaining >= -30:
            sort_key = max(0, remaining)
            primary = (
                tr(lang, "即將到站", "Arriving")
                if remaining < 60
                else tr(
                    lang,
                    f"約 {ceil(remaining / 60)} 分",
                    f"{ceil(remaining / 60)} min",
                )
            )
    elif stamp and status == 1 and (departure := next_bus_time(row, now)):
        # 「尚未發車」只說了現在沒車，沒說要等多久。TDX 在這個狀態會附下一班的
        # 發車時間，那才是要等的人需要的。
        clock = departure.astimezone(TZ).strftime("%H:%M")
        primary = tr(lang, f"{clock} 發車", f"Departs {clock}")
        # 發車時間是車離開起點的時刻，不是到這一站的時刻，所以不能和即時估計
        # 直接比。加一天讓它們整批排在有估計的後面，彼此之間仍照時間先後。
        sort_key = ONE_DAY + (departure - now).total_seconds()
    elif stamp and status in STATUS:
        primary = tr(lang, *STATUS[status])
    return {
        "key": (row.get("SubRouteUID") or route_name, direction),
        "title": route_name,
        "heading": heading,
        "primary": primary,
        "stamp": stamp,
        "has_status": stamp is not None and status in STATUS,
        "sort_key": sort_key,
    }


def route_rows(views: list[dict]) -> list[tuple[str, str, str]]:
    """同一條路線只在它的第一列寫號碼，後面幾列留白。

    截斷之後才留白，所以看得到的第一列一定帶著號碼。留白用半形空白而不是
    空字串 —— LINE 會以 `must be non-empty text` 退掉空的 text。
    """
    rows = []
    previous = None
    for item in views:
        rows.append(
            (" " if item["title"] == previous else item["title"], item["heading"], item["primary"])
        )
        previous = item["title"]
    return rows


def bus_row(row: dict, lang: str, kind: str, now: datetime) -> tuple[str, str, float]:
    view = bus_view(row, lang, kind, now)
    return f"{view['title']} · {view['heading']}", view["primary"], view["sort_key"]


def best_view(views):
    return min(
        views,
        key=lambda v: (
            v["sort_key"],
            not v["has_status"],
            not bool(v["stamp"]),
        ),
        default=None,
    )


def updated(stamps, lang):
    stamps = [stamp for stamp in stamps if stamp]
    if not stamps:
        return "TDX"
    time = min(stamps).astimezone(TZ).strftime("%H:%M")
    return tr(lang, f"{time} 更新 · TDX", f"Updated {time} · TDX")


@command_handler.add_command("交通市公車")
async def city_view(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    title = tr(lang, "新竹市公車", "Hsinchu City Bus")
    view = "市公車"
    tracker = website(tr(lang, "官方動態", "Official tracker"), CITY_SITE)
    stop = event.params.get("stop")
    if stop not in CITY_STOPS:
        return transport_card(
            title,
            choices=[
                action(lang, tr(lang, names[0], en), view, stop=k)
                for k, (names, en) in CITY_STOPS.items()
            ],
            actions=[tracker, back(lang)],
        )
    names, en = CITY_STOPS[stop]
    title = tr(lang, names[0], en)
    direction = event.params.get("direction", "all")
    route = event.params.get("route", "")
    if direction not in {"0", "1", "all"} or (route and not re.fullmatch(CITY_ROUTE, route)):
        return transport_card(
            title,
            note=tr(lang, "路線或方向有誤。", "Invalid route or direction."),
            actions=[back(lang, view)],
        )
    params = dict(stop=stop, route=route, direction=direction)
    controls = [
        refresh(lang, view, **params),
        action(
            lang,
            tr(lang, "切換方向", "Switch direction"),
            view,
            **(params | {"direction": {"all": "0", "0": "1", "1": "all"}[direction]}),
        ),
        action(
            lang,
            tr(lang, "選擇路線", "Choose route"),
            view,
            stop=stop,
            direction=direction,
            choose="1",
        ),
        tracker,
        back(lang, view),
    ]
    choosing = event.params.get("choose") == "1"
    try:
        data = await tdx.bus_arrivals("city", "" if choosing else route, names)
    except TransportUnavailable:
        if not choosing:
            return comparison(title, [], note=unavailable(lang), actions=controls)
        data = []
    data = [row for row in data if direction == "all" or row.get("Direction") == int(direction)]
    if choosing:
        names = {(r.get("RouteName") or {}).get("Zh_tw") or "" for r in data}
        numbers = sorted(name for name in names if re.fullmatch(CITY_ROUTE, name))
        # Keep well-known routes selectable even when the live feed is empty.
        numbers = numbers or list(
            {"north": ("83",), "nthu": ("1", "2")}.get(stop, ("83", "72", "73"))
        )
        raw_page = event.params.get("page", "1")
        page = int(raw_page) if re.fullmatch(PAGE, raw_page) else 1
        choices = [
            action(lang, tr(lang, "所有路線", "All routes"), view, stop=stop, direction=direction)
        ]
        choices.extend(
            action(lang, n, view, stop=stop, direction=direction, route=n)
            for n in numbers[(page - 1) * 8 : page * 8]
        )
        if len(numbers) > page * 8 and page < 9999:
            choices.append(
                action(
                    lang,
                    message("nav.next_page", lang=lang),
                    view,
                    stop=stop,
                    direction=direction,
                    choose="1",
                    page=page + 1,
                )
            )
        return transport_card(
            title,
            choices=choices,
            actions=[back(lang, view, stop=stop, direction=direction)],
            recommend_first=True,
        )
    grouped = {}
    now = datetime.now(TZ)
    for row in data:
        v = bus_view(row, lang, "city", now)
        grouped.setdefault(v["key"], []).append(v)
    views = sorted(
        (best_view(rows) for rows in grouped.values()),
        key=lambda v: (v["sort_key"], v["title"]),
    )
    # 同一號公車的兩個方向收在一起，否則它們會被其他路線隔開，得在整張表裡
    # 找同一個號碼。路線之間仍然照最快到的那班排，所以「接下來有什麼」沒有變。
    first_seen = {}
    for item in views:
        first_seen.setdefault(item["title"], len(first_seen))
    views.sort(key=lambda v: (first_seen[v["title"]], v["sort_key"]))
    note = (
        updated((v["stamp"] for v in views[:8]), lang)
        if views
        else tr(lang, "此站與方向暫無即時資料。", "No live data for this stop and direction.")
    )
    if len(views) > 8:
        note += tr(lang, " · 選擇路線可查看更多", " · Choose route for more")
    logger.info("Transport query=city outcome={}", "ok" if views else "empty")
    return comparison(
        title,
        route_rows(views[:8]),
        widths=(2, 4, 3),
        note=note,
        actions=controls,
    )


@command_handler.add_command("交通客運")
async def coach_view(event):
    """兩個方向各一張卡，左右滑動切換。

    一次請求就拿到兩個方向的資料，所以不必為了換方向再打一次 TDX。
    `direction` 保留下來決定哪一張在前面，舊的連結因此還是會先看到它要的那一邊。
    """
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    leading = "0" if event.params.get("direction") in {"0", "hsinchu"} else "1"
    headings = {
        "1": tr(lang, "往臺北轉運站", "To Taipei Bus Station"),
        "0": tr(lang, "往新竹轉運站", "To Hsinchu Bus Station"),
    }
    actions = [
        refresh(lang, "客運", direction=leading),
        website(
            tr(lang, "官方班表", "Official timetable"),
            tr(lang, COACH_SITE, "https://www.howtai.com.tw/en/station"),
        ),
        website(
            tr(lang, "票價", "Fares"),
            tr(lang, "https://www.howtai.com.tw/price", "https://www.howtai.com.tw/en/price"),
        ),
        back(lang),
    ]
    order = [leading, "1" if leading == "0" else "0"]
    wanted = {names[0] for d in order for names, _ in COACH_BOARDING[d]}
    grouped = {}
    failure = ""
    try:
        for row in await tdx.bus_arrivals("coach", "", tuple(sorted(wanted))):
            key = (row.get("Direction"), (row.get("StopName") or {}).get("Zh_tw"))
            grouped.setdefault(key, []).append(row)
    except TransportUnavailable:
        failure = unavailable(lang)
    now = datetime.now(TZ)
    sections = []
    live = False
    for section_index, direction in enumerate(order):
        stops = COACH_BOARDING[direction]
        views = [
            best_view(
                bus_view(row, lang, "coach", now)
                for row in grouped.get((int(direction), names[0]), [])
            )
            for names, _ in stops
        ]
        live = live or any(views)
        # 整個來源掛掉時用破折號；底下的 note 會說明原因，不必每一站重複。
        blank = "—" if failure else tr(lang, "無即時資訊", "No live estimate")
        sections.append(
            {
                "title": tr(lang, "豪泰 2011 主線", "Howtai 2011 Main Line"),
                "heading": headings[direction],
                "rows": [
                    (tr(lang, n[0], en), v["primary"] if v else blank)
                    for (n, en), v in zip(stops, views, strict=True)
                ],
                "note": (
                    (failure if section_index == 0 else "")
                    or updated((v["stamp"] for v in views if v), lang)
                ),
            }
        )
    logger.info(
        "Transport query=coach outcome={}",
        "unavailable" if failure else "ok" if live else "empty",
    )
    return comparison_carousel(sections, actions=actions)


@command_handler.add_command("交通YouBike")
async def bike_view(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    stop = event.params.get("stop")
    return await bike_results(lang, stop if stop in BIKE_STOPS else "all")


async def bike_results(lang: str, stop: str):
    actions = [
        refresh(lang, "YouBike", stop=stop),
        website(tr(lang, "站點地圖", "Station map"), BIKE_SITE),
        back(lang),
    ]
    try:
        stations, availability = await tdx.bikes()
    except TransportUnavailable:
        logger.info("Transport query=bike outcome=unavailable")
        stations, availability = [], []
        error = unavailable(lang)
    else:
        error = ""

    ids = {
        (row.get("StationName") or {})
        .get("Zh_tw", "")
        .removeprefix("YouBike2.0_"): row.get("StationUID")
        for row in stations
        if row.get("StationUID")
    }
    counts = {row.get("StationUID"): row for row in availability}
    now = datetime.now(TZ)
    selected = BIKE_STOPS.values() if stop == "all" else [BIKE_STOPS[stop]]
    items = []
    stamps = []
    live = False
    for tdx_name, zh, en in selected:
        row = counts.get(ids.get(tdx_name), {})
        item = {
            "name": tr(lang, zh, en),
            "status": "unavailable",
            # 整個來源掛掉時底下的 note 已經說過一次，不必每一列再重複。
            "message": "" if error else tr(lang, "無即時資訊", "No live availability"),
        }
        stamp = source_time(row, now)
        if row and not stamp and (row.get("UpdateTime") or row.get("SrcUpdateTime")):
            item["message"] = tr(lang, "資料過期", "Stale data")
        if stamp:
            stamps.append(stamp)
            rent, slots = row.get("AvailableRentBikes"), row.get("AvailableReturnBikes")
            if row.get("ServiceStatus") in {0, 2}:
                item |= {
                    "status": "offline",
                    "message": tr(lang, "站點暫不服務", "Station out of service"),
                }
                live = True
            elif row.get("ServiceStatus") == 1 and all(
                type(count) is int and count >= 0 for count in (rent, slots)
            ):
                item |= {"status": "live", "rent": rent, "return": slots}
                live = True
        items.append(item)
    logger.info("Transport query=bike outcome={}", "ok" if live else "empty")
    return availability_message(
        items,
        title=tr(lang, "YouBike · 清華大學站點", "YouBike · NTHU stations"),
        note=error or updated(stamps, lang),
        actions=actions,
        lang=lang,
    )
