"""Convert TDX rows to localized arrival estimates at the time of the reply."""

from datetime import datetime
from math import ceil

from src.application.models.transport import TZ
from src.core.locale import tr
from src.infrastructure.transport.tdx import next_bus_time, source_time

STATUS = {
    # 只有在 TDX 沒給 NextBusTime 時才會用到 —— 有的話改寫出到站時間。
    1: ("尚未發車", "Not departed"),
    2: ("本站不停靠", "Does not stop here"),
    3: ("末班已過", "Last bus has passed"),
    4: ("今日停駛", "No service today"),
}


def bus_view(
    row: dict, lang: str, kind: str, now: datetime, *, at_origin: bool = False
) -> dict:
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
    elif stamp and status == 1 and (scheduled := next_bus_time(row, now)):
        # 「尚未發車」只說了現在沒車，沒說要等多久。TDX 在這個狀態會附下一班的
        # 時刻，那才是要等的人需要的。
        clock = scheduled.astimezone(TZ).strftime("%H:%M")
        # 起點的車是從這裡開出去的，不是開過來的 —— 寫「到站」會讓人以為還要再等。
        primary = (
            tr(lang, f"{clock} 發車", f"Departs {clock}")
            if at_origin
            else tr(lang, f"{clock} 到站", f"Arrives {clock}")
        )
        # 和即時估計同一把尺：兩者都是「這班車出現在這一站」的時刻。
        sort_key = max(0, (scheduled - now).total_seconds())
    elif stamp and status in STATUS:
        primary = tr(lang, *STATUS[status])
    return {
        "key": (row.get("SubRouteUID") or route_name, direction),
        "route_id": (route.get("Zh_tw") or (row.get("RouteName") or {}).get("Zh_tw") or route_name),
        "direction": direction,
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


def coach_stop_rows(rows: list[dict], direction: int, lang: str, now: datetime) -> list[tuple]:
    """Group the 2011 ETA feed by stop and restore TDX's route order."""
    stations = {}
    for index, row in enumerate(rows):
        if row.get("Direction") != direction:
            continue
        name = row.get("StopName") or {}
        zh_name = name.get("Zh_tw") if isinstance(name, dict) else None
        if not zh_name:
            continue
        key = row.get("StopUID") or (row.get("StopSequence"), zh_name)
        sequence = row.get("StopSequence")
        station = stations.setdefault(
            key,
            {
                "name": name.get("En" if lang == "en" else "Zh_tw") or zh_name,
                "sequence": sequence if type(sequence) is int else 10000 + index,
                "rows": [],
            },
        )
        station["rows"].append(row)
    # 站序最前面的那一站就是這個方向的起點，它的班次是發車不是到站。
    return [
        (
            station["name"],
            best_view(
                bus_view(row, lang, "coach", now, at_origin=not position)
                for row in station["rows"]
            ),
        )
        for position, station in enumerate(
            sorted(stations.values(), key=lambda item: item["sequence"])
        )
    ]
