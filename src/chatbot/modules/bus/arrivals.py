"""Convert NTHU Data API transport rows to localized arrival estimates at reply time."""

from datetime import datetime, timedelta
from math import ceil

from chatbot.application.models.transport import TZ
from chatbot.core.locale import tr

FRESHNESS = timedelta(minutes=5)

# 發車時間的排序偏移：即時估計最多幾千秒，加一天就一定排在它們後面。
ONE_DAY = 86400
STATUS = {
    # 只有在還沒給 next_bus_time 時才會用到 —— 有的話改寫出發車時間。
    "not_departed": ("尚未發車", "Not departed"),
    "no_stop": ("本站不停靠", "Does not stop here"),
    "last_bus_passed": ("末班已過", "Last bus has passed"),
    "no_service": ("今日停駛", "No service today"),
}


def next_bus_time(row: dict, now: datetime) -> datetime | None:
    """Data API 在 status='not_departed' 時附的下一班發車時間。

    沒有、壞掉或已經過去的一律回 None —— 寧可退回「尚未發車」，也不要寫一個
    已經過了的時間。
    """
    try:
        stamp = datetime.fromisoformat(row.get("next_bus_time"))
    except TypeError, ValueError:
        return None
    return stamp if stamp.tzinfo and stamp >= now else None


def source_time(row: dict, now: datetime) -> datetime | None:
    if row.get("is_fresh") is False:
        return None
    value = row.get("source_updated_at")
    try:
        stamp = datetime.fromisoformat(value)
    except TypeError, ValueError:
        return None
    if stamp.tzinfo and -timedelta(minutes=1) <= now - stamp <= FRESHNESS:
        return stamp
    return None


def bus_view(row: dict, lang: str, kind: str, now: datetime) -> dict:
    if lang == "en":
        route_name = (
            row.get("sub_route_name_en")
            or row.get("route_name_en")
            or row.get("sub_route_name")
            or row.get("route_name")
            or "—"
        )
    else:
        route_name = row.get("sub_route_name") or row.get("route_name") or "—"
    direction = row.get("direction")
    directions = (
        {0: ("往新竹", "To Hsinchu"), 1: ("往臺北", "To Taipei")}
        if kind == "coach"
        else {0: ("去程", "Outbound"), 1: ("返程", "Inbound"), 2: ("路線循環", "Loop")}
    )
    heading = tr(lang, *directions.get(direction, ("方向未提供", "Direction unavailable")))
    destination = (
        (row.get("destination_en") or row.get("destination"))
        if lang == "en"
        else row.get("destination")
    )
    if destination:
        heading = tr(lang, f"往{destination}", f"To {destination}")
    stamp = source_time(row, now)
    status = row.get("status")
    seconds = row.get("estimate_seconds")
    primary = tr(lang, "無即時資訊", "No live estimate")
    sort_key = float("inf")
    if stamp and status == "normal" and type(seconds) is int and seconds >= 0:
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
    elif stamp and status == "not_departed" and (departure := next_bus_time(row, now)):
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
        "key": (row.get("sub_route_uid") or route_name, direction),
        "route_id": row.get("sub_route_name") or row.get("route_name") or route_name,
        "direction": direction,
        "tracking_url": row.get("tracking_url") or "",
        "title": route_name,
        "heading": heading,
        "primary": primary,
        "stamp": stamp,
        "result_stamp": stamp if status in STATUS or sort_key < float("inf") else None,
        "has_status": stamp is not None and status in STATUS,
        "sort_key": sort_key,
    }


def city_arrivals(rows: list[dict], lang: str, now: datetime) -> list[dict]:
    """Take the nearest arrival per direction, keeping each route together."""
    grouped = {}
    for row in rows:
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
    return views


def route_groups(views: list[dict]) -> list[tuple[str, list[tuple[str, str]]]]:
    """把排好序的班次依路線收成組，組內維持原本的時間先後。"""
    groups: list[tuple[str, list[tuple[str, str]]]] = []
    for item in views:
        if not groups or groups[-1][0] != item["title"]:
            groups.append((item["title"], []))
        groups[-1][1].append((item["heading"], item["primary"]))
    return groups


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


def coach_stop_rows(stops: list[dict], direction: int, lang: str, now: datetime) -> list[tuple]:
    """Group the 2011 coach stops in route order from a CoachDirectionArrivals feed."""
    stations = {}
    for index, row in enumerate(stops):
        zh_name = row.get("stop_name")
        if not isinstance(zh_name, str) or not zh_name:
            continue
        key = row.get("stop_uid") or (row.get("stop_sequence"), zh_name)
        sequence = row.get("stop_sequence")
        name = (row.get("stop_name_en") or zh_name) if lang == "en" else zh_name
        station = stations.setdefault(
            key,
            {
                "name": name,
                "sequence": sequence if type(sequence) is int else 10000 + index,
                "views": [],
            },
        )
        station["views"].append(bus_view(row | {"direction": direction}, lang, "coach", now))
    return [
        (station["name"], best_view(station["views"]))
        for station in sorted(stations.values(), key=lambda item: item["sequence"])
    ]
