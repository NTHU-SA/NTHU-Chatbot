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
from src.infrastructure.transport.tdx import TdxClient, TransportUnavailable, source_time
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
COACH_STOPS = {
    "nthu": (("清華大學",), "NTHU"),
    "mackay": (("馬偕醫院",), "MacKay Hospital"),
    "station": (("新竹轉運站",), "Hsinchu Bus Station"),
}
BIKE_STOPS = {
    "north": ("清華大學(北校門)", "NTHU North Gate"),
    "delta": ("清華大學(台達館)", "NTHU Delta Building"),
    "nanda": ("清華大學(南大校區)", "NTHU Nanda Campus"),
}
STATUS = {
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
            title, choices=choices, actions=[back(lang, view, stop=stop, direction=direction)]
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
        [(v["title"], v["heading"], v["primary"]) for v in views[:8]],
        widths=(2, 4, 3),
        note=note,
        actions=controls,
    )


@command_handler.add_command("交通客運")
async def coach_view(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    direction = "0" if event.params.get("direction") in {"0", "hsinchu"} else "1"
    other = "1" if direction == "0" else "0"
    headings = {
        "1": tr(lang, "往臺北轉運站", "To Taipei Bus Station"),
        "0": tr(lang, "往新竹轉運站", "To Hsinchu Bus Station"),
    }
    actions = [
        refresh(lang, "客運", direction=direction),
        action(
            lang,
            tr(
                lang, headings[other], "To Taipei Bus Stn" if other == "1" else "To Hsinchu Bus Stn"
            ),
            "客運",
            direction=other,
        ),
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
    stops = list(COACH_STOPS.values())
    if direction == "1":
        stops.reverse()
    names = tuple(names[0] for names, _ in stops)
    grouped = {}
    failure = ""
    try:
        for row in await tdx.bus_arrivals("coach", "", names):
            if row.get("Direction") == int(direction):
                grouped.setdefault((row.get("StopName") or {}).get("Zh_tw"), []).append(row)
    except TransportUnavailable:
        failure = unavailable(lang)
    now = datetime.now(TZ)
    views = [
        best_view(bus_view(row, lang, "coach", now) for row in grouped.get(name, []))
        for name in names
    ]
    rows = [
        (tr(lang, n[0], en), v["primary"] if v else tr(lang, "無即時資訊", "No live estimate"))
        for (n, en), v in zip(stops, views, strict=True)
    ]
    logger.info(
        "Transport query=coach outcome={}",
        "unavailable" if failure else "ok" if any(views) else "empty",
    )
    return comparison(
        tr(lang, "豪泰 2011 主線", "Howtai 2011 Main Line"),
        rows,
        heading=headings[direction],
        note=failure or updated((v["stamp"] for v in views if v), lang),
        actions=actions,
    )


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
    for zh, en in selected:
        row = counts.get(ids.get(zh), {})
        item = {
            "name": tr(lang, zh, en),
            "status": "unavailable",
            "message": tr(lang, "無即時資訊", "No live availability"),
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
        title="YouBike",
        note=error or updated(stamps, lang),
        actions=actions,
        lang=lang,
    )
