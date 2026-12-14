"""LINE actions for TDX city buses, Howtai and YouBike."""

from datetime import datetime

from log import logger
from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import action_data
from src.application.models.transport import CITY_STOPS, TZ
from src.core.config import transport_enabled
from src.core.locale import current_locale, message, ui
from src.infrastructure.transport.tdx import TdxClient, TransportUnavailable, source_time
from templates.messages.nthumods_message import nthumods_url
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
CITY_SITE = "https://id.hccg.gov.tw/BusStatus"
CITY_ROUTE_SITE = f"{CITY_SITE}/LiveBusMap"
COACH_SITE = "https://www.howtai.com.tw/station"
BIKE_SITE = "https://www.youbike.com.tw/region/hccg/stations/"
# 路線名稱來自當次 TDX 查詢；新竹通不支援由名稱直接組 URL，所以只維護名稱到 token 的對照。
CITY_ROUTE_PAGES = {
    "2": ("D263B78EABF2B7896792BE1B9651B312", "E4ADBFCD7FBD59D1EFD7D487AB2D9CFE"),
    "2支A": ("97C3A97D146E672CC6152D05C3C65825", "F3F4E7EEF14FCDF4C025F49E0542976C"),
    "10": ("C0FF58E2E4213E96E0B611D9DBE3D645", "3815BA6DCB8BE86B6420443AA2198230"),
    "11": ("D65D999A5B1526AF7D3BF3BB432B631D", "02BC09452284903400FD73E07B2BAC2B"),
    "11甲": ("86BDE8958FC00F4FAC35DD032A36FD28", "0637C690A8628AF9E4437F9C2F50F962"),
    "12": ("33A4D24067BB7142D0847152DBF5A5BC", "08E583BF83BA2469A319046C3610AC76"),
    "16": ("4130EF41010D7786499575274A6074B8", "8928E21490FECAD3005B23A244CE2964"),
    "20": ("A21F1A3111B701051B7AAB02446E188F", "2048414654294F67FFCEB3BD00C07A36"),
    "20支A": ("14FD1DEECA5741D765F92AD1E67ECCAF",),
    "23": ("9B923BC887183E6180F21CE7F0B0F8FA", "EAB659352DAD09123A2EC49866834352"),
    "23支A": ("20391AC4641258165E291630AB87EE3B", "A108F726ACBBA68221B1B872E9A94665"),
    "27": ("C757180D0A97BAA59C96DC148BA8528C",),
    "31": ("1BF800A1316059A90DA66019355728ED",),
    "50A": ("2C6B1E907C767E37CC44725DD13DCB43",),
    "51A": ("14181065679F26A094B45FBD9A8AD250",),
    "52": ("B2A2BECDB12298DB0D8A4D0D4EE5BCFB",),
    "52支A": ("B4908D2E17AD54F3925CF5CCC41FA924",),
    "53": ("B477E5E05992A0ACC505186511B6BF53",),
    "71A": ("F1A7A5A7B01AD991962CA029D9BAA59D",),
    "72": ("C370F7F45B5AF3D6EE07438AC22401D8", "7AB7C30D21DCBE372F0E2BE789131F2C"),
    "73": ("3D4D083D7BD1B4D91B093FDD8D7B3BEB", "01C834CF1D69BB189C42C0E4726DEFEC"),
    "81": ("FA0F0489331C8403B0D8A334C9D86B2E", "0FB2B1CDB069E05B7CB6B729E44A393B"),
    "83": ("C0CA137216D31EB99577F67C616C1C00", "9E435E5DE982F98EABC8C8FE98AEC102"),
    "83A": ("6A750B42032B2AEC987084E5CA5A3A7F", "507959224FCF2F028BB5E646DF28B6BB"),
    "83B": ("9519479AAB22DD3B4FFFB52614DC7088", "FF7401D5B86BEDD38CF5A2B834531CB5"),
    "182": ("4BBEC1A479D60567BB60F8CAAE0715DC", "8357DE4849B3B6CC65039008C2432ABD"),
}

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


def city_route_page(route: str, direction: int | None) -> str:
    tokens = CITY_ROUTE_PAGES.get(route)
    if not tokens:
        return CITY_SITE
    token = tokens[0] if len(tokens) == 1 or direction != 1 else tokens[1]
    return f"{CITY_ROUTE_SITE}/{token}"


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
            prompt=ui("你在哪一站等車？本汪幫你看還要多久。", "Which stop are you waiting at?"),
            choices=[
                action_data(
                    view,
                    ui(names[0], en),
                    display_text=ui(f"我想從{names[0]}上車", f"I’m boarding at {en}."),
                    stop=k,
                )
                for k, (names, en) in CITY_STOPS.items()
            ],
            actions=[tracker, back()],
        )
    names, en = CITY_STOPS[stop]
    # 站名當標題（這張卡講的就是這一站），副標說明是哪一種車 —— 和校車到站卡
    # 的「紅線 ／ 綜二館 · 下山」同一個模式。
    title = ui(names[0], en)
    subtitle = ui("新竹市公車", "Hsinchu City Bus")
    controls = [
        refresh(view, stop=stop),
        tracker,
        back(view),
    ]
    try:
        data = await tdx.bus_arrivals("city", "", names)
    except TransportUnavailable:
        logger.info("Transport query=city outcome=unavailable")
        return comparison(title, [], note=unavailable(), heading=subtitle, actions=controls)
    views = city_arrivals(data, lang, datetime.now(TZ))
    note = "" if views else ui("此站暫無即時資料。", "No live data is available for this stop.")
    route_links = {
        (view["title"], view["heading"]): city_route_page(view["route_id"], view["direction"])
        for view in views
    }
    logger.info("Transport query=city outcome={}", "ok" if views else "empty")
    cards = grouped_arrivals(
        title,
        route_groups(views),
        note=note,
        subtitle=subtitle,
        actions=controls,
        route_links=route_links,
    )
    return tdx_reply(cards, message("result.city", stop=title), (v["result_stamp"] for v in views))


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
        website("NTHUMods YouBike", nthumods_url("youbike", lang)),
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
        (row.get("StationName") or {}).get("Zh_tw", "").removeprefix("YouBike2.0_"): row.get(
            "StationUID"
        )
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
