"""LINE actions for NTHU Data API city buses, Howtai 2011, and YouBike."""

from datetime import datetime

from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import action_data
from chatbot.application.models.transport import CITY_STOPS, TZ
from chatbot.core.locale import current_locale, message, ui
from chatbot.log import logger
from chatbot.templates.messages.nthumods_message import nthumods_url
from chatbot.templates.messages.result_message import transport_reply
from chatbot.templates.messages.transport_message import (
    availability_message,
    comparison,
    comparison_carousel,
    grouped_arrivals,
    transport_card,
    website,
)
from chatbot.utils import nthuapi

from .arrivals import city_arrivals, coach_stop_rows, route_groups, source_time

CITY_SITE = "https://id.hccg.gov.tw/BusStatus"
COACH_SITE = "https://www.howtai.com.tw/station"
BIKE_SITE = "https://www.youbike.com.tw/region/hccg/stations/"

# (NTHU Data API station_id, 中文顯示, 英文顯示)。各站都在清華大學，校名移到卡片標題，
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


async def _fetch_list(path: str, params: dict | None = None) -> list[dict]:
    data = await nthuapi.get(path, cache=False, params=params)
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise ValueError(f"Invalid transport response from {path}")
    return data


@command_handler.add_command("交通市公車")
async def city_view(event):
    lang = current_locale.get()
    title = ui("新竹市公車", "Hsinchu City Bus")
    view = "transport.city"
    tracker = website(ui("官方動態", "Official tracker"), CITY_SITE)
    stop = event.params.get("stop")
    if stop not in CITY_STOPS:
        return transport_card(
            title,
            prompt=ui("你在哪一站等車？本汪幫你看還要多久。", "Which stop are you waiting at?"),
            choices=[
                action_data(
                    view,
                    ui(stop_name, en),
                    display_text=ui(f"我想從{stop_name}上車", f"I’m boarding at {en}."),
                    stop=k,
                )
                for k, (stop_name, en) in CITY_STOPS.items()
            ],
            actions=[tracker, back()],
        )
    stop_name, en = CITY_STOPS[stop]
    title = ui(stop_name, en)
    controls = [
        refresh(view, stop=stop),
        tracker,
        back(view),
    ]
    try:
        groups = await _fetch_list("/transport/city-buses", {"stop": stop_name})
    except ValueError:
        logger.info("Transport query=city outcome=unavailable")
        return comparison(title, [], note=unavailable(), actions=controls)
    arrivals = [
        row
        for group in groups
        for row in (group.get("arrivals") or [])
        if isinstance(row, dict)
    ]
    views = city_arrivals(arrivals, lang, datetime.now(TZ))
    note = "" if views else ui("此站暫無即時資料。", "No live data is available for this stop.")
    route_links = {
        (v["title"], v["heading"]): v["tracking_url"] or CITY_SITE
        for v in views
    }
    logger.info("Transport query=city outcome={}", "ok" if views else "empty")
    cards = grouped_arrivals(
        title,
        route_groups(views),
        note=note,
        actions=controls,
        route_links=route_links,
    )
    return transport_reply(
        cards, message("result.city", stop=title), (v["result_stamp"] for v in views)
    )


@command_handler.add_command("交通客運")
async def coach_view(event):
    lang = current_locale.get()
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
        directions = await _fetch_list("/transport/coaches", {"route": "2011"})
    except ValueError:
        logger.info("Transport query=coach outcome=unavailable")
        return comparison(
            ui("豪泰 2011", "Howtai 2011"),
            [],
            note=unavailable(),
            actions=actions,
        )
    by_direction = {
        row.get("direction"): row for row in directions if row.get("direction") in (0, 1)
    }
    now = datetime.now(TZ)
    sections = []
    stamps = []
    for direction in order:
        raw_stops = (by_direction.get(int(direction)) or {}).get("stops") or []
        stops = coach_stop_rows(raw_stops, int(direction), lang, now)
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
    return transport_reply(
        comparison_carousel(sections, actions=actions), message("result.coach"), stamps
    )


@command_handler.add_command("交通YouBike")
async def bike_view(event):
    lang = current_locale.get()
    actions = [
        refresh("transport.bike"),
        website(ui("站點地圖", "Station map"), BIKE_SITE),
        website("NTHUMods YouBike", nthumods_url("youbike", lang)),
        back(),
    ]
    try:
        rows = await _fetch_list("/transport/youbike")
    except ValueError:
        rows = []
        error = unavailable()
    else:
        error = ""

    by_station = {row.get("station_id"): row for row in rows if row.get("station_id")}
    now = datetime.now(TZ)
    items = []
    stamps = []
    for station_id, zh, en in BIKE_STOPS.values():
        row = by_station.get(station_id, {})
        item = {
            "name": ui(zh, en),
            "status": "unavailable",
            # 整個來源掛掉時底下的 note 已經說過一次，不必每一列再重複。
            "message": "" if error else ui("無即時資訊", "No live availability"),
        }
        status = row.get("status")
        stamp = source_time(row, now)
        if status == "stale" or (row and not stamp and row.get("source_updated_at")):
            item["message"] = ui("資料過期", "Stale data")
        elif stamp and status == "offline":
            item |= {
                "status": "offline",
                "message": ui("站點暫不服務", "Station out of service"),
            }
            stamps.append(stamp)
        elif stamp and status == "live":
            rent, slots = row.get("available_rent_bikes"), row.get("available_return_bikes")
            if all(type(count) is int and count >= 0 for count in (rent, slots)):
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
    return transport_reply(cards, message("result.bike"), stamps)
