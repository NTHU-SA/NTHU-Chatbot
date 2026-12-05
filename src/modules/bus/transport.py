"""Bilingual LINE entry points for campus and off-campus transport."""

import re
from datetime import datetime, timedelta
from math import ceil
from time import monotonic

from log import logger
from src.app.handlers.command_handler import command_handler
from src.core.config import transport_enabled
from src.infrastructure.transport.tdx import TdxClient, TransportUnavailable, source_time
from src.modules.bus.bus import TZ, _day_bounds, _stop_arrivals
from src.utils import nthuapi
from templates.messages.bus_message import runs_today, service_state
from templates.messages.transport_message import postback, transport_card, website

tdx = TdxClient()
CITY_SITE = "https://hisatisfy.hccg.gov.tw/ibusWeb/Businfo/rt"
COACH_SITE = "https://www.howtai.com.tw/station"
BIKE_SITE = "https://www.youbike.com.tw/region/hccg/stations/"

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
CAMPUS_ROUTES = {
    "all": ("所有校車", "All shuttles"),
    "main": ("校本部", "Main campus"),
    "nanda": ("南大專車", "Nanda shuttle"),
}
CAMPUS_LINES = {
    "main_red": ("紅線", "Red line"),
    "main_green": ("綠線", "Green line"),
    "nanda_route_1": ("南大路線一", "Nanda Route 1"),
    "nanda_route_2": ("南大路線二", "Nanda Route 2"),
}
CITY_STOPS = {
    "nanda": (("清大南大校區",), "Nanda Campus"),
    "north": (("北校門", "北校門口"), "NTHU North Gate"),
    "nthu": (("清華大學",), "National Tsing Hua University"),
    "station": (("新竹轉運站",), "Hsinchu Bus Station"),
}
COACH_STOPS = {
    "nthu": (("清華大學",), "National Tsing Hua University"),
    "mackay": (("馬偕醫院",), "MacKay Memorial Hospital"),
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
    3: ("末班車已過", "Last bus has passed"),
    4: ("今日未營運", "No service today"),
}
CAMPUS_STATUS = {
    "before_first": STATUS[1],
    "after_last": STATUS[3],
    "no_service": ("今日無班次", "No scheduled trips today"),
    "suspended": ("今日剩餘班次停駛", "Remaining trips suspended today"),
    "unknown": ("暫時無班次資訊", "Schedule currently unavailable"),
    "no_runs": ("此班表無班次", "No trips in this timetable"),
}


def tr(lang: str, zh: str, en: str) -> str:
    return en if lang == "en" else zh


def language(event) -> str:
    default = "en" if event.message.split(" ", 1)[0] == "@公車/transport" else "zh"
    return "en" if event.params.get("lang", default) == "en" else "zh"


def action(lang: str, label: str, view: str = "", **params) -> dict:
    data = f"@公車/交通{view} lang={lang}"
    for key, value in params.items():
        if value:
            data += f" {key}={value}"
    return postback(label, data)


def back(lang: str, view: str = "", **params) -> dict:
    return action(lang, tr(lang, "返回", "Back"), view, **params)


def refresh(lang: str, view: str, **params) -> dict:
    return action(lang, tr(lang, "重新整理", "Refresh"), view, **params)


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
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    return transport_card(
        tr(lang, "交通資訊", "Transport"),
        choices=[
            action(lang, tr(lang, "校園公車", "Campus shuttle"), "校車"),
            action(lang, "YouBike", "YouBike"),
            action(lang, tr(lang, "新竹市公車", "Hsinchu city buses"), "市公車"),
            action(lang, tr(lang, "豪泰客運 2011", "Howtai coach 2011"), "客運"),
        ],
        actions=[action("zh" if lang == "en" else "en", tr(lang, "English", "繁體中文"))],
    )


@command_handler.add_command("交通校車")
async def campus_view(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    title = tr(lang, "校園公車", "Campus shuttle")
    route = event.params.get("route")
    if route not in CAMPUS_ROUTES:
        return transport_card(
            title,
            choices=[
                action(lang, tr(lang, *label), "校車", route=key)
                for key, label in CAMPUS_ROUTES.items()
            ],
            actions=[back(lang)],
        )
    stop = event.params.get("stop")
    if stop not in CAMPUS_STOPS:
        return transport_card(
            title,
            choices=[
                action(lang, tr(lang, zh, en), "校車", route=route, stop=key)
                for key, (zh, en) in CAMPUS_STOPS.items()
                if route != "main" or key != "nanda"
            ],
            actions=[back(lang, "校車")],
        )
    return await campus_result(event.params, lang, route, stop)


async def campus_result(params: dict, lang: str, route: str, stop: str):
    direction = "down" if params.get("direction") == "down" else "up"
    day = params.get("day", "current")
    if day not in {"current", "weekday", "weekend"}:
        day = "current"
    zh, en = CAMPUS_STOPS[stop]
    heading = tr(lang, "上山", "Uphill") if direction == "up" else tr(lang, "下山", "Downhill")
    title = f"{tr(lang, zh, en)} · {heading}"
    keys = {"route": route, "stop": stop, "direction": direction, "day": day}
    actions = [
        refresh(lang, "校車", **keys),
        action(
            lang,
            tr(lang, "切換方向", "Switch direction"),
            "校車",
            **(keys | {"direction": "down" if direction == "up" else "up"}),
        ),
        action(lang, tr(lang, "切換班表", "Change timetable"), "班表", **keys),
        back(lang, "校車", route=route),
    ]
    started = monotonic()
    try:
        schedules = await nthuapi.get(
            "/buses/schedule",
            params={
                "route": route,
                "stop": zh,
                "direction": direction,
                "day": day,
                "limit": 30,
                "details": True,
            },
            cache=day != "current",
        )
        arrivals = _stop_arrivals(schedules, zh)
    except (ValueError, KeyError, TypeError) as error:
        logger.warning(
            "Transport query=campus outcome={} duration_ms={:.0f}",
            type(error).__name__,
            (monotonic() - started) * 1000,
        )
        return transport_card(title, note=unavailable(lang), actions=actions)

    now = datetime.now(TZ)
    valid = [
        trip
        for trip in arrivals
        if day != "current" or runs_today(trip["description"], now.weekday())
    ]
    rows = []
    for trip in sorted(valid, key=lambda item: item["arrive_time"])[:5]:
        route_label = tr(lang, *CAMPUS_LINES.get(trip["line"], ("路線待確認", "Route unconfirmed")))
        if trip["bus_type"] == "route_83":
            route_label = tr(lang, "83 市公車（付費）", "City bus 83 (fare applies)")
        rows.append((route_label, trip["arrive_time"]))
    labels = {
        "current": ("今日班表 · 臺灣時間", "Today's schedule · Taiwan time"),
        "weekday": ("平日班表 · 臺灣時間", "Weekday timetable · Taiwan time"),
        "weekend": ("假日班表 · 臺灣時間", "Weekend timetable · Taiwan time"),
    }
    note = tr(lang, *labels[day])
    state = "ok"
    if not rows:
        state = "no_runs"
        if day == "current":
            bounds = await _day_bounds(zh, direction, now, route=route)
            state = (
                "suspended" if arrivals else service_state(*bounds, now) if bounds else "unknown"
            )
            if state == "before_first" and bounds:
                rows.append((tr(lang, "今日首班", "First scheduled arrival"), bounds[0]))
            if state in {"after_last", "no_service", "suspended"}:
                tomorrow = await _day_bounds(zh, direction, now + timedelta(days=1), route=route)
                if tomorrow and tomorrow[0]:
                    rows.append((tr(lang, "明日首班", "Tomorrow’s first arrival"), tomorrow[0]))
        note = f"{tr(lang, *CAMPUS_STATUS[state])}\n{note}"
    if route != "main":
        note += "\n" + (
            tr(
                lang,
                "往南大專車在校本部站點只上車。",
                "To Nanda: main-campus stops are pickup only.",
            )
            if direction == "up"
            else tr(
                lang,
                "往校本部專車在校本部站點只下車。",
                "To main campus: main-campus stops are drop-off only.",
            )
        )
    logger.info(
        "Transport query=campus outcome={} duration_ms={:.0f}",
        state,
        (monotonic() - started) * 1000,
    )
    return transport_card(title, rows=rows, note=note, actions=actions)


@command_handler.add_command("交通班表")
def campus_day_menu(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    params = {
        key: event.params[key]
        for key, allowed in (
            ("route", CAMPUS_ROUTES),
            ("stop", CAMPUS_STOPS),
            ("direction", {"up", "down"}),
        )
        if event.params.get(key) in allowed
    }
    return transport_card(
        tr(lang, "校車班表", "Shuttle timetable"),
        choices=[
            action(lang, tr(lang, zh, en), "校車", **params, day=day)
            for day, zh, en in [
                ("current", "今日接下來班次", "Upcoming today"),
                ("weekday", "平日班表", "Weekdays"),
                ("weekend", "假日班表", "Weekends"),
            ]
        ],
        actions=[back(lang, "校車", **params)],
    )


def bus_row(row: dict, lang: str, kind: str, now: datetime) -> tuple[str, str, float]:
    route = row.get("SubRouteName") or row.get("RouteName") or {}
    route_name = route.get("En" if lang == "en" else "Zh_tw") or route.get("Zh_tw") or "—"
    direction = row.get("Direction")
    directions = (
        {0: ("往新竹", "To Hsinchu"), 1: ("往臺北", "To Taipei")}
        if kind == "coach"
        else {0: ("去程", "Outbound"), 1: ("返程", "Inbound"), 2: ("路線循環", "Loop")}
    )
    heading = tr(lang, *directions.get(direction, ("方向未提供", "Direction unavailable")))
    label = f"{route_name} · {heading}"
    stamp = source_time(row, now)
    status = row.get("StopStatus")
    seconds = row.get("EstimateTime")
    if stamp and status == 0 and type(seconds) is int and seconds >= 0:
        remaining = seconds - max(0, (now - stamp).total_seconds())
        if remaining >= -30:
            value = (
                tr(lang, "即將到站", "Arriving")
                if remaining < 60
                else tr(
                    lang, f"約 {ceil(remaining / 60)} 分鐘", f"About {ceil(remaining / 60)} min"
                )
            )
            return label, value, max(0, remaining)
    if stamp and status in STATUS:
        return label, tr(lang, *STATUS[status]), float("inf")
    return label, tr(lang, "無即時資訊", "No live estimate"), float("inf")


async def external_bus(event, kind: str):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    is_coach = kind == "coach"
    stops = COACH_STOPS if is_coach else CITY_STOPS
    view = "客運" if is_coach else "市公車"
    title = (
        tr(lang, "豪泰客運 2011", "Howtai coach 2011")
        if is_coach
        else tr(lang, "新竹市公車", "Hsinchu city buses")
    )
    official = website(
        (
            tr(lang, "官方乘車與班表", "Official stops and times")
            if is_coach
            else tr(lang, "官方公車動態", "Official bus tracker")
        ),
        (
            ("https://www.howtai.com.tw/en/station" if lang == "en" else COACH_SITE)
            if is_coach
            else CITY_SITE
        ),
    )
    tickets = website(
        tr(lang, "票價與購票資訊", "Fares and payment"),
        tr(lang, "https://www.howtai.com.tw/price", "https://www.howtai.com.tw/en/price"),
    )
    links = [official, tickets] if is_coach else [official]
    stop = event.params.get("stop")
    if stop not in stops:
        return transport_card(
            title,
            choices=[
                action(lang, tr(lang, names[0], en), view, stop=key)
                for key, (names, en) in stops.items()
            ],
            note=(
                tr(lang, "臺北轉運站 ↔ 新竹轉運站", "Taipei Bus Station ↔ Hsinchu Bus Station")
                if is_coach
                else ""
            ),
            actions=[*links, back(lang)],
        )

    names, en = stops[stop]
    title = f"{title} · {tr(lang, names[0], en)}"
    route = event.params.get("route", "")
    if not is_coach and route and not re.fullmatch(r"[0-9A-Za-zÀ-ž\u3400-\u9fff-]{1,15}", route):
        return transport_card(
            title,
            note=tr(lang, "路線格式有誤。", "Invalid route number."),
            actions=[back(lang, view)],
        )
    if not is_coach and not route and event.params.get("choose") == "1":
        priority = {
            "nanda": ("83", "72", "73"),
            "north": ("83",),
            "nthu": ("1", "2"),
            "station": ("83", "72", "73"),
        }
        return transport_card(
            title,
            choices=[
                action(lang, tr(lang, "所有路線", "All routes"), view, stop=stop),
                *[action(lang, number, view, stop=stop, route=number) for number in priority[stop]],
            ],
            actions=[back(lang, view, stop=stop)],
        )
    direction = event.params.get("direction", "1" if is_coach else "all")
    if direction not in {"0", "1", "all"}:
        direction = "all"
    next_direction = {"all": "0", "0": "1", "1": "all"}[direction]
    if is_coach and direction == "1":
        next_direction = "0"
    params = {"stop": stop, "route": route if not is_coach else "", "direction": direction}
    controls = [
        refresh(lang, view, **params),
        action(
            lang,
            tr(lang, "切換方向", "Switch direction"),
            view,
            **(params | {"direction": next_direction}),
        ),
    ]
    if not is_coach:
        controls.append(
            action(lang, tr(lang, "選擇路線", "Choose route"), view, stop=stop, choose="1")
        )
    controls.append(back(lang, view))
    heading = {
        "all": ("雙向", "All directions"),
        "0": ("往新竹", "To Hsinchu") if is_coach else ("去程", "Outbound"),
        "1": ("往臺北", "To Taipei") if is_coach else ("返程", "Inbound"),
    }
    title += f" · {tr(lang, *heading[direction])}"
    if route and not is_coach:
        title += f" · {route}"

    try:
        data = await tdx.bus_arrivals(kind, route, names)
    except TransportUnavailable:
        logger.info("Transport query={} outcome=unavailable", kind)
        return transport_card(title, choices=links, note=unavailable(lang), actions=controls)

    if direction != "all":
        data = [row for row in data if row.get("Direction") == int(direction)]
    now = datetime.now(TZ)
    estimates = sorted(
        (bus_row(row, lang, kind, now) for row in data),
        key=lambda row: (row[2], row[0]),
    )[:8]
    note = tr(
        lang,
        "來源：交通部 TDX。到站時間為預估，請以現場為準。",
        "Source: TDX. Arrival estimates may change.",
    )
    if not estimates:
        note = tr(lang, "此站與方向暫無即時資料。", "No live data for this stop and direction.")
    logger.info("Transport query={} outcome={}", kind, "ok" if estimates else "empty")
    return transport_card(
        title,
        rows=[(label, value) for label, value, _ in estimates],
        choices=links,
        note=note,
        actions=controls,
    )


@command_handler.add_command("交通市公車")
async def city_view(event):
    return await external_bus(event, "city")


@command_handler.add_command("交通客運")
async def coach_view(event):
    return await external_bus(event, "coach")


@command_handler.add_command("交通YouBike")
async def bike_view(event):
    lang = language(event)
    if not transport_enabled():
        return disabled(lang)
    stop = event.params.get("stop")
    map_link = website(tr(lang, "站點地圖", "Station map"), BIKE_SITE)
    if stop != "all" and stop not in BIKE_STOPS:
        return transport_card(
            "YouBike",
            choices=[
                action(lang, tr(lang, "全部清大站點", "All NTHU stations"), "YouBike", stop="all"),
                *[
                    action(lang, tr(lang, *label), "YouBike", stop=key)
                    for key, label in BIKE_STOPS.items()
                ],
            ],
            actions=[map_link, back(lang)],
        )
    return await bike_results(lang, stop)


async def bike_results(lang: str, stop: str):
    actions = [
        refresh(lang, "YouBike", stop=stop),
        website(tr(lang, "站點地圖", "Station map"), BIKE_SITE),
        back(lang, "YouBike"),
    ]
    try:
        stations, availability = await tdx.bikes()
    except TransportUnavailable:
        logger.info("Transport query=bike outcome=unavailable")
        return transport_card("YouBike", note=unavailable(lang), actions=actions)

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
    rows = []
    live = False
    for zh, en in selected:
        row = counts.get(ids.get(zh), {})
        value = tr(lang, "無即時資訊", "No live availability")
        if source_time(row, now):
            rent, slots = row.get("AvailableRentBikes"), row.get("AvailableReturnBikes")
            if row.get("ServiceStatus") in {0, 2}:
                live = True
                value = tr(lang, "站點暫不服務", "Station out of service")
            elif row.get("ServiceStatus") == 1 and all(
                type(count) is int and count >= 0 for count in (rent, slots)
            ):
                live = True
                value = tr(lang, f"可借 {rent} · 可還 {slots}", f"{rent} bikes · {slots} docks")
        rows.append((tr(lang, zh, en), value))
    logger.info("Transport query=bike outcome={}", "ok" if live else "empty")
    return transport_card(
        "YouBike",
        rows=rows,
        note=tr(lang, "來源：交通部 TDX。", "Source: TDX."),
        actions=actions,
    )
