"""LINE actions for TDX city buses, Howtai and YouBike."""

import re
from datetime import datetime

from log import logger
from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import CITY_ROUTE, PAGE, action_data
from src.application.models.transport import CITY_STOPS, TZ
from src.core.config import transport_enabled
from src.core.locale import current_locale, message, ui
from src.infrastructure.transport.tdx import TdxClient, TransportUnavailable, source_time
from templates.messages.result_message import tdx_reply
from templates.messages.transport_message import (
    availability_message,
    comparison,
    comparison_carousel,
    grouped_arrivals,
    transport_card,
    transport_disabled,
    website,
)

from .arrivals import city_arrivals, coach_stop_rows, route_groups

tdx = TdxClient()
CITY_SITE = "https://hisatisfy.hccg.gov.tw/ibusWeb/Businfo/rt"
COACH_SITE = "https://www.howtai.com.tw/station"
BIKE_SITE = "https://www.youbike.com.tw/region/hccg/stations/"

# (TDX 站名, 中文顯示, 英文顯示)。各站都在清華大學，校名移到卡片標題，
# 每一列只留分得出彼此的那幾個字。
BIKE_STOPS = {
    "north": ("清華大學(北校門)", "北校門", "North Gate"),
    "snackbar": ("清華大學(小吃部)", "小吃部", "Snack Bar"),
    "delta": ("清華大學(台達館)", "台達館", "Delta Building"),
    "nanda": ("清華大學(南大校區)", "南大校區", "Nanda Campus"),
}


def back(action="transport.open", **params):
    return action_data(action, message("nav.back"), **params)


def refresh(action, **params):
    return action_data(action, message("nav.refresh"), **params)


def unavailable():
    return ui("暫時無法取得資料，請稍後重試。", "Data is unavailable. Please try again later.")


def route_picker(data, title, stop, direction, raw_page):
    view = "transport.city"
    names = {(r.get("RouteName") or {}).get("Zh_tw") or "" for r in data}
    numbers = sorted(name for name in names if re.fullmatch(CITY_ROUTE, name))
    # Keep well-known routes selectable even when the live feed is empty.
    numbers = numbers or list({"north": ("83",), "nthu": ("1", "2")}.get(stop, ("83", "72", "73")))
    page = int(raw_page) if re.fullmatch(PAGE, raw_page) else 1
    choices = [action_data(view, ui("所有路線", "All routes"), stop=stop, direction=direction)]
    choices.extend(
        action_data(view, n, stop=stop, direction=direction, route=n)
        for n in numbers[(page - 1) * 8 : page * 8]
    )
    if len(numbers) > page * 8 and page < 9999:
        choices.append(
            action_data(
                view,
                message("nav.next_page"),
                stop=stop,
                direction=direction,
                choose="1",
                page=page + 1,
            )
        )
    return transport_card(
        title,
        choices=choices,
        actions=[back(view, stop=stop, direction=direction)],
        recommend_first=True,
    )


@command_handler.add_command("交通市公車")
async def city_view(event):
    lang = current_locale.get()
    if not transport_enabled():
        return transport_disabled()
    title = ui("新竹市公車", "Hsinchu City Bus")
    view = "transport.city"
    tracker = website(ui("官方動態", "Official tracker"), CITY_SITE)
    stop = event.params.get("stop")
    if stop not in CITY_STOPS:
        return transport_card(
            title,
            choices=[
                action_data(view, ui(names[0], en), stop=k) for k, (names, en) in CITY_STOPS.items()
            ],
            actions=[tracker, back()],
        )
    names, en = CITY_STOPS[stop]
    title = ui(names[0], en)
    direction = event.params.get("direction", "all")
    route = event.params.get("route") or None
    if direction not in {"0", "1", "all"} or (route and not re.fullmatch(CITY_ROUTE, route)):
        return transport_card(
            title,
            note=ui("路線或方向有誤。", "Invalid route or direction."),
            actions=[back(view)],
        )
    params = dict(stop=stop, route=route, direction=direction)
    controls = [
        refresh(view, **params),
        action_data(
            view,
            ui("切換方向", "Switch direction"),
            **(params | {"direction": {"all": "0", "0": "1", "1": "all"}[direction]}),
        ),
        action_data(
            view,
            ui("選擇路線", "Choose route"),
            stop=stop,
            direction=direction,
            choose="1",
        ),
        tracker,
        back(view),
    ]
    choosing = event.params.get("choose") == "1"
    try:
        data = await tdx.bus_arrivals("city", "" if choosing else route or "", names)
    except TransportUnavailable:
        logger.info("Transport query=city outcome=unavailable")
        if not choosing:
            return comparison(title, [], note=unavailable(), actions=controls)
        data = []
    data = [row for row in data if direction == "all" or row.get("Direction") == int(direction)]
    if choosing:
        return route_picker(data, title, stop, direction, event.params.get("page", "1"))
    views = city_arrivals(data, lang, datetime.now(TZ))
    shown = views[:8]
    note = (
        "" if shown else ui("此站與方向暫無即時資料。", "No live data for this stop and direction.")
    )
    if len(views) > 8:
        note = ui("選擇路線可查看更多班次", "Choose a route for more arrivals.")
    logger.info("Transport query=city outcome={}", "ok" if views else "empty")
    cards = grouped_arrivals(title, route_groups(shown), note=note, actions=controls)
    return tdx_reply(cards, message("result.city", stop=title), (v["result_stamp"] for v in shown))


@command_handler.add_command("交通客運")
async def coach_view(event):
    lang = current_locale.get()
    if not transport_enabled():
        return transport_disabled()
    leading = "0" if event.params.get("direction") == "0" else "1"
    headings = {
        "1": ui("往臺北轉運站", "To Taipei Bus Station"),
        "0": ui("往新竹轉運站", "To Hsinchu Bus Station"),
    }
    actions = [
        refresh("transport.coach", direction=leading),
        website(
            ui("官方班表", "Official timetable"),
            ui(COACH_SITE, "https://www.howtai.com.tw/en/station"),
        ),
        website(
            ui("票價", "Fares"),
            ui("https://www.howtai.com.tw/price", "https://www.howtai.com.tw/en/price"),
        ),
        back(),
    ]
    order = [leading, "1" if leading == "0" else "0"]
    try:
        arrivals = await tdx.bus_arrivals("coach", "", ())
    except TransportUnavailable:
        logger.info("Transport query=coach outcome=unavailable")
        return comparison(
            ui("豪泰 2011", "Howtai 2011"),
            [],
            note=ui(
                "暫時無法從 TDX 取得資料，請稍後重試。",
                "TDX data is temporarily unavailable. Please try again later.",
            ),
            actions=actions,
        )
    now = datetime.now(TZ)
    sections = []
    stamps = []
    for direction in order:
        stops = coach_stop_rows(arrivals, int(direction), lang, now)
        stamps.extend(view["result_stamp"] for _, view in stops if view["result_stamp"])
        sections.append(
            {
                "title": ui("豪泰 2011 主線", "Howtai 2011 Main Line"),
                "heading": headings[direction],
                "rows": [(name, view["primary"]) for name, view in stops],
                "note": (
                    "" if stops else ui("此方向暫無站點資料。", "No stop data for this direction.")
                ),
            }
        )
    logger.info(
        "Transport query=coach outcome={}",
        "ok" if stamps else "empty",
    )
    return tdx_reply(
        comparison_carousel(sections, actions=actions), message("result.coach"), stamps
    )


@command_handler.add_command("交通YouBike")
async def bike_view(event):
    lang = current_locale.get()
    if not transport_enabled():
        return transport_disabled()
    actions = [
        refresh("transport.bike"),
        website(ui("站點地圖", "Station map"), BIKE_SITE),
        back(),
    ]
    try:
        stations, availability = await tdx.bikes()
    except TransportUnavailable:
        stations, availability = [], []
        error = unavailable()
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
    items = []
    stamps = []
    for tdx_name, zh, en in BIKE_STOPS.values():
        row = counts.get(ids.get(tdx_name), {})
        item = {
            "name": ui(zh, en),
            "status": "unavailable",
            # 整個來源掛掉時底下的 note 已經說過一次，不必每一列再重複。
            "message": "" if error else ui("無即時資訊", "No live availability"),
        }
        stamp = source_time(row, now)
        if row and not stamp and (row.get("UpdateTime") or row.get("SrcUpdateTime")):
            item["message"] = ui("資料過期", "Stale data")
        if stamp:
            rent, slots = row.get("AvailableRentBikes"), row.get("AvailableReturnBikes")
            if row.get("ServiceStatus") in {0, 2}:
                item |= {
                    "status": "offline",
                    "message": ui("站點暫不服務", "Station out of service"),
                }
                stamps.append(stamp)
            elif row.get("ServiceStatus") == 1 and all(
                type(count) is int and count >= 0 for count in (rent, slots)
            ):
                item |= {"status": "live", "rent": rent, "return": slots}
                stamps.append(stamp)
        items.append(item)
    outcome = "unavailable" if error else "ok" if stamps else "empty"
    logger.info("Transport query=bike outcome={}", outcome)
    cards = availability_message(
        items,
        title=ui("YouBike · 清華大學站點", "YouBike · NTHU stations"),
        note=error,
        actions=actions,
        lang=lang,
    )
    return tdx_reply(cards, message("result.bike"), stamps)
