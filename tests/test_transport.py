from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs

import pytest

from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import encode
from chatbot.modules.bus import bus, transport
from chatbot.modules.bus.arrivals import bus_view, next_bus_time, route_groups
from chatbot.templates.messages.flex_theme import FLEX_THEME

NOW = datetime(2026, 12, 6, 13, 0, tzinfo=UTC)


def groups_of(card: dict) -> list[tuple[str, list[list[str]]]]:
    """把「路線小標 + 縮排方向列」讀回 (路線, [[方向, 時間], ...]) 的形狀。"""
    out = []
    for item in card["body"]["contents"]:
        if item["type"] == "text" and item.get("weight") == "bold":
            out.append((item["text"], []))
        elif item["type"] == "box" and out:
            out[-1][1].append([cell["text"] for cell in item["contents"]])
    return out


async def command(text):
    messages = await command_handler.process_message(text, "test")
    assert isinstance(messages, list)
    message = messages[-1].to_dict()
    return message, str(message)


async def test_menu_registers_normal_command_and_preserves_language():
    menu, _ = await command("@公車")
    assert menu["altText"] == "校園交通"
    zh_actions = [item["action"] for item in menu["contents"]["body"]["contents"]]
    assert [a["label"] for a in zh_actions] == [
        "校園公車",
        "新竹市公車",
        "豪泰客運 2011",
        "YouBike",
    ]
    assert zh_actions[0]["data"] == "v=1&a=transport.shuttle&lang=zh"

    menu, _ = await command("@transport")
    assert menu["altText"] == "Transport"
    actions = [item["action"] for item in menu["contents"]["body"]["contents"]]
    assert [a["label"] for a in actions] == [
        "Campus Shuttle",
        "Hsinchu City Bus",
        "Howtai 2011",
        "YouBike",
    ]
    assert all(
        "lang=en" in a["data"] and a["displayText"] != a["label"] and a["displayText"]
        for a in actions
    )


async def test_city_table_uses_queried_routes_and_links_both_directions(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    fetch = AsyncMock(
        return_value=[
            {
                "stop_id": "清大南大校區",
                "arrivals": [
                    {
                        "route_name": "83A",
                        "direction": 0,
                        "status": "not_departed",
                        "source_updated_at": fresh,
                        "is_fresh": True,
                        "tracking_url": "https://id.hccg.gov.tw/BusStatus/83A-0",
                    },
                    {
                        "route_name": "83A",
                        "direction": 1,
                        "status": "last_bus_passed",
                        "source_updated_at": fresh,
                        "is_fresh": True,
                        "tracking_url": "https://id.hccg.gov.tw/BusStatus/83A-1",
                    },
                    {
                        "route_name": "99",
                        "direction": 0,
                        "status": "no_service",
                        "source_updated_at": fresh,
                        "is_fresh": True,
                    },
                ],
            }
        ]
    )
    monkeypatch.setattr(transport.nthuapi, "get", fetch)
    message, content = await command("@公車/交通市公車 lang=en stop=nanda")
    assert "Not departed" in content
    assert "Last bus has passed" in content
    refresh, official, _ = [
        parse_qs(item["action"].get("data", "")) for item in message["quickReply"]["items"]
    ]
    assert refresh == {
        "v": ["1"],
        "a": ["transport.city"],
        "lang": ["en"],
        "stop": ["nanda"],
    }
    assert official == {}
    card = message["contents"]
    assert card["header"]["contents"][0]["text"] == "Nanda Campus"
    body = card["body"]["contents"]
    assert body[0]["text"] == "83A"  # 路線是小標
    assert body[0]["action"]["uri"] == "https://id.hccg.gov.tw/BusStatus/83A-0"
    assert [cell["text"] for cell in body[1]["contents"]] == ["Outbound", "Not departed"]
    assert body[1]["action"]["uri"] == "https://id.hccg.gov.tw/BusStatus/83A-0"
    assert [cell["text"] for cell in body[2]["contents"]] == ["Inbound", "Last bus has passed"]
    assert body[2]["action"]["uri"] == "https://id.hccg.gov.tw/BusStatus/83A-1"
    assert body[4]["text"] == "99"
    assert body[4]["action"]["uri"] == transport.CITY_SITE
    assert body[5]["action"]["uri"] == transport.CITY_SITE
    assert "footer" not in card
    fetch.assert_awaited_once_with(
        "/transport/city-buses", cache=False, params={"stop": "清大南大校區"}
    )


@pytest.mark.parametrize(
    ("age", "is_fresh", "seconds", "status", "expected"),
    [
        (0, True, 0, "normal", "Arriving"),
        (60, True, 180, "normal", "2 min"),
        (360, True, 120, "normal", "No live estimate"),
        (0, False, 120, "normal", "No live estimate"),
        (180, True, 60, "normal", "No live estimate"),
        (0, True, -1, "normal", "No live estimate"),
        (0, True, "bad", "normal", "No live estimate"),
        (0, True, True, "normal", "No live estimate"),
        (0, True, 0, "not_departed", "Not departed"),
        (0, True, None, "no_stop", "Does not stop here"),
        (0, True, None, "last_bus_passed", "Last bus has passed"),
        (0, True, None, "no_service", "No service today"),
        (0, True, None, "unavailable", "No live estimate"),
        (360, True, None, "last_bus_passed", "No live estimate"),
        (0, False, None, "last_bus_passed", "No live estimate"),
    ],
)
def test_bus_estimates_and_status(age, is_fresh, seconds, status, expected):
    row = {
        "source_updated_at": (NOW - timedelta(seconds=age)).isoformat(),
        "is_fresh": is_fresh,
        "status": status,
        "estimate_seconds": seconds,
        "direction": 1,
        "route_name": "2011",
    }
    view = bus_view(row, "en", "coach", NOW)
    assert (view["title"], view["heading"]) == ("2011", "To Taipei")
    assert view["primary"] == expected


def test_bus_view_prefers_english_names_and_rejects_naive_stamp():
    row = {
        "sub_route_name": "83區",
        "sub_route_name_en": "83 Shuttle",
        "route_name": "83",
        "route_name_en": "83 Main",
        "destination": "南大校區",
        "destination_en": "Nanda Campus",
        "direction": 0,
        "status": "normal",
        "estimate_seconds": 60,
        "source_updated_at": "2026-12-06T13:00:00",
        "is_fresh": True,
    }
    view = bus_view(row, "en", "city", NOW)
    assert view["title"] == "83 Shuttle"
    assert view["heading"] == "To Nanda Campus"
    assert view["stamp"] is None
    assert view["primary"] == "No live estimate"


async def test_coach_falls_back_to_official_stops_and_tickets(monkeypatch):
    monkeypatch.setattr(
        transport.nthuapi, "get", AsyncMock(side_effect=ValueError("API request failed: 503"))
    )
    message, content = await command("@公車/交通客運 lang=en")
    assert message["contents"]["type"] == "bubble"
    assert "Data is unavailable. Please try again later." in content
    assert "To Taipei" not in content
    assert "https://www.howtai.com.tw/en/station" in content
    assert "https://www.howtai.com.tw/en/price" in content


async def test_city_routes_share_bus_card_language_and_controls(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(
            return_value=[
                {
                    "stop_id": "清大南大校區",
                    "arrivals": [
                        {
                            "route_name": "83",
                            "direction": 0,
                            "status": "normal",
                            "estimate_seconds": 120,
                            "source_updated_at": fresh,
                            "is_fresh": True,
                        }
                    ],
                }
            ]
        ),
    )
    message, content = await command("@公車/交通市公車 lang=en stop=nanda")
    assert content.count("83") >= 2
    card = message["contents"]
    assert groups_of(card) == [("83", [["Outbound", "2 min"]])]
    assert [item["action"]["label"] for item in message["quickReply"]["items"]] == [
        "Refresh",
        "Official tracker",
        "Back",
    ]
    assert all(len(item["action"]["label"]) <= 20 for item in message["quickReply"]["items"])


async def test_youbike_station_join_zero_counts_and_missing_data(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    fetch = AsyncMock(
        return_value=[
            {
                "station_id": "清華大學(北校門)",
                "status": "live",
                "available_rent_bikes": 0,
                "available_return_bikes": 5,
                "source_updated_at": fresh,
                "is_fresh": True,
            },
            {
                "station_id": "清華大學(小吃部)",
                "status": "live",
                "available_rent_bikes": 12,
                "available_return_bikes": 3,
                "source_updated_at": fresh,
                "is_fresh": True,
            },
            {
                "station_id": "清華大學(南大校區)",
                "status": "offline",
                "source_updated_at": fresh,
                "is_fresh": True,
            },
        ]
    )
    monkeypatch.setattr(transport.nthuapi, "get", fetch)
    message, result = await command("@公車/交通YouBike lang=en")
    assert message["contents"]["type"] == "bubble"
    rows = [
        [cell["text"] for cell in row["contents"]]
        for row in message["contents"]["body"]["contents"]
        if row["type"] == "box"
    ]
    assert rows[0] == ["Station", "Bikes", "Docks"]
    assert rows[1] == ["North Gate", "0", "5"]
    assert rows[2] == ["Snack Bar", "12", "3"]
    assert rows[3] == ["Delta Building\nNo live availability", "—", "—"]
    assert rows[4] == ["Nanda Campus\nStation out of service", "—", "—"]
    assert "Station out of service" in result
    assert "No live availability" in result
    assert "Station map" in result
    assert "Delta Building" in result
    assert "NTHU stations" in result  # 校名在標題，不在每一列
    fetch.assert_awaited_once_with("/transport/youbike", cache=False, params=None)


@pytest.mark.parametrize(
    ("query", "url"),
    (
        ("@公車/交通YouBike", "https://nthumods.com/zh/youbike"),
        ("@公車/交通YouBike lang=en", "https://nthumods.com/en/youbike"),
    ),
)
async def test_youbike_menu_links_to_localized_nthumods_page(monkeypatch, query, url):
    monkeypatch.setattr(transport.nthuapi, "get", AsyncMock(return_value=[]))
    message, _ = await command(query)
    actions = {item["action"]["label"]: item["action"] for item in message["quickReply"]["items"]}
    assert actions["NTHUMods YouBike"]["uri"] == url


async def test_youbike_stale_status_and_expired_timestamp_report_stale_data(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    stale = (datetime.now(UTC) - timedelta(minutes=6)).isoformat()
    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(
            return_value=[
                {
                    "station_id": "清華大學(北校門)",
                    "status": "stale",
                    "available_rent_bikes": 4,
                    "available_return_bikes": 6,
                    "source_updated_at": fresh,
                    "is_fresh": True,
                },
                {
                    "station_id": "清華大學(小吃部)",
                    "status": "live",
                    "available_rent_bikes": 1,
                    "available_return_bikes": 2,
                    "source_updated_at": fresh,
                    "is_fresh": False,
                },
                {
                    "station_id": "清華大學(台達館)",
                    "status": "live",
                    "available_rent_bikes": 0,
                    "available_return_bikes": 0,
                    "source_updated_at": stale,
                    "is_fresh": True,
                },
            ]
        ),
    )
    message, _ = await command("@公車/交通YouBike lang=en")
    rows = [
        [cell["text"] for cell in row["contents"]]
        for row in message["contents"]["body"]["contents"]
        if row["type"] == "box"
    ]
    assert rows[1] == ["North Gate\nStale data", "—", "—"]
    assert rows[2] == ["Snack Bar\nStale data", "—", "—"]
    assert rows[3] == ["Delta Building\nStale data", "—", "—"]
    assert rows[4] == ["Nanda Campus\nNo live availability", "—", "—"]


async def test_youbike_invalid_counts_report_no_live_availability(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(
            return_value=[
                {
                    "station_id": "清華大學(北校門)",
                    "status": "live",
                    "available_rent_bikes": -1,
                    "available_return_bikes": 5,
                    "source_updated_at": fresh,
                    "is_fresh": True,
                },
                {
                    "station_id": "清華大學(小吃部)",
                    "status": "live",
                    "available_rent_bikes": "3",
                    "available_return_bikes": 5,
                    "source_updated_at": fresh,
                    "is_fresh": True,
                },
                {
                    "station_id": "清華大學(台達館)",
                    "status": "live",
                    "available_rent_bikes": True,
                    "available_return_bikes": 5,
                    "source_updated_at": fresh,
                    "is_fresh": True,
                },
                {
                    "station_id": "清華大學(南大校區)",
                    "status": "live",
                    "available_rent_bikes": 3,
                    "available_return_bikes": None,
                    "source_updated_at": fresh,
                    "is_fresh": True,
                },
            ]
        ),
    )
    messages = await command_handler.process_message("@公車/交通YouBike lang=en", "test")
    assert len(messages) == 1
    rows = [
        [cell["text"] for cell in row["contents"]]
        for row in messages[0].to_dict()["contents"]["body"]["contents"]
        if row["type"] == "box"
    ]
    assert rows[1:] == [
        ["North Gate\nNo live availability", "—", "—"],
        ["Snack Bar\nNo live availability", "—", "—"],
        ["Delta Building\nNo live availability", "—", "—"],
        ["Nanda Campus\nNo live availability", "—", "—"],
    ]


async def test_campus_timetable_uses_nthu_api_and_translates_line(monkeypatch):
    fetch = AsyncMock(
        return_value=[
            {
                "arrive_time": "07:30",
                "dep_info": {
                    "time": "07:20",
                    "dep_stop": "北校門口",
                    "bus_type": "large-sized_bus",
                    "description": "",
                    "line": "main_red",
                },
            }
        ]
    )
    monkeypatch.setattr(bus.nthuapi, "get", fetch)
    messages = await command_handler.process_message(
        "@公車/校巴到站 lang=en route=main stop=north day=weekend", "test"
    )
    content = str([message.to_dict() for message in messages])
    assert "Weekend" in content
    assert "Red line" in content
    assert "07:30" in content
    assert "Change direction" in content
    fetch.assert_awaited_once_with(
        "/buses/schedule",
        params={
            "route": "main",
            "stop": "北校門口",
            "direction": "up",
            "day": "weekend",
            "limit": 30,
            "details": True,
        },
        cache=False,
    )


async def test_coach_metadata_only_feed_is_logged_empty(monkeypatch):
    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(
            return_value=[
                {
                    "route_id": "2011",
                    "direction": 1,
                    "stops": [
                        {
                            "stop_uid": "stop-1",
                            "stop_sequence": 1,
                            "stop_name": "清華大學",
                        }
                    ],
                }
            ]
        ),
    )
    info = Mock()
    monkeypatch.setattr(transport.logger, "info", info)

    await command("@公車/交通客運")

    info.assert_any_call("Transport query=coach outcome={}", "empty")


async def test_city_compares_and_links_every_arrival(monkeypatch):
    now = datetime.now(UTC).isoformat()

    def arrival(number, seconds):
        return {
            "route_name": number,
            "destination_en": "Science Park",
            "direction": 0,
            "estimate_seconds": seconds,
            "status": "normal",
            "source_updated_at": now,
            "is_fresh": True,
            "tracking_url": f"https://id.hccg.gov.tw/BusStatus/{number}",
        }

    rows = [arrival(str(n), n * 60) for n in range(10, 0, -1)] + [arrival("10", 0)]
    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(return_value=[{"stop_id": "清華大學", "arrivals": rows}]),
    )
    card, _ = await command("@公車/交通市公車 lang=en stop=nthu")
    groups = groups_of(card["contents"])
    # 大表顯示全部 10 條路線，不再透過路線選單看剩餘班次。
    assert sum(len(arrivals) for _, arrivals in groups) == 10
    assert groups[0] == ("10", [["To Science Park", "Arriving"]])
    assert groups[1][0] == "1"
    route_headings = [
        item
        for item in card["contents"]["body"]["contents"]
        if item["type"] == "text" and item.get("weight") == "bold"
    ]
    assert all(item["action"]["type"] == "uri" for item in route_headings)
    arrival_rows = [
        item
        for item in card["contents"]["body"]["contents"]
        if item["type"] == "box" and "action" in item
    ]
    assert len(arrival_rows) == 10


async def test_shuttle_entry_starts_with_directions_and_carries_ancillary_links():
    card, _ = await command("@公車/校巴 lang=en")
    actions = [item["action"] for item in card["quickReply"]["items"]]
    assert "direction=up" in actions[0]["data"] and "direction=down" in actions[1]["data"]
    assert [a["label"] for a in actions[2:]] == [
        "Shuttle notices",
        "Main campus routes",
        "Nanda shuttle map",
        "NTHUMods tracker",
        "Transport menu",
    ]
    assert actions[-1]["data"] == "v=1&a=transport.open&lang=en"


@pytest.mark.parametrize("parameter", ["direction", "route", "choose", "page"])
def test_city_rejects_removed_selection_params(parameter):
    with pytest.raises(ValueError):
        encode("transport.city", "zh", stop="north", **{parameter: "1"})


async def test_an_outage_is_stated_once_not_once_per_station(monkeypatch):
    """來源掛掉時，四個站各寫一次「無即時資訊」等於同一句話講五遍。"""
    monkeypatch.setattr(
        transport.nthuapi, "get", AsyncMock(side_effect=ValueError("API request failed: down"))
    )
    _, content = await command("@公車/交通YouBike")
    assert content.count("暫時無法取得資料，請稍後重試。") == 1
    assert "無即時資訊" not in content

    _, coach = await command("@公車/交通客運")
    assert coach.count("暫時無法取得資料，請稍後重試。") == 1
    assert "無即時資訊" not in coach

    _, city = await command("@公車/交通市公車 stop=nanda")
    assert city.count("暫時無法取得資料，請稍後重試。") == 1
    assert "無即時資訊" not in city


@pytest.mark.parametrize("payload", [None, {}, ["bad"]])
@pytest.mark.parametrize(
    "cmd",
    [
        "@公車/交通市公車 stop=nanda lang=en",
        "@公車/交通客運 lang=en",
        "@公車/交通YouBike lang=en",
    ],
)
async def test_invalid_transport_response_falls_back_to_unavailable(monkeypatch, cmd, payload):
    monkeypatch.setattr(transport.nthuapi, "get", AsyncMock(return_value=payload))
    _, content = await command(cmd)
    assert "Data is unavailable. Please try again later." in content


async def test_the_two_number_columns_sit_together_on_the_right(monkeypatch):
    """靠左的可借欄會被撐到卡片中央，和可還隔很遠。"""
    monkeypatch.setattr(transport.nthuapi, "get", AsyncMock(return_value=[]))
    card, _ = await command("@公車/交通YouBike")
    header = next(row for row in card["contents"]["body"]["contents"] if row["type"] == "box")[
        "contents"
    ]
    assert [cell["align"] for cell in header] == ["start", "end", "end"]
    assert [cell["flex"] for cell in header] == [6, 2, 2]


def _styles(message: dict) -> list[str]:
    return [
        item["backgroundColor"]
        for item in message["contents"]["body"]["contents"]
        if "action" in item
    ]


async def test_parallel_stop_choices_are_all_weighted_the_same():
    """四個站牌沒有主次之分，實心第一顆會讓人以為多數人選那個。"""
    card, content = await command("@公車/交通市公車")
    assert "新竹市公車" in content
    styles = _styles(card)
    assert len(styles) == 4
    assert len(set(styles)) == 1


async def test_a_real_default_still_gets_the_solid_button():
    """「今日接下來班次」確實是預設，強調它是對的。"""
    timetable, content = await command("@公車/校巴班表")
    assert "校巴班表" in content or "Shuttle" in content
    assert _styles(timetable)[0] != _styles(timetable)[1]


async def test_both_coach_directions_arrive_as_two_swipeable_cards(monkeypatch):
    """換方向原本要按一次按鈕再打一次 API；兩張卡一次給完，用滑的。"""
    fetch = AsyncMock(return_value=[])
    monkeypatch.setattr(transport.nthuapi, "get", fetch)
    card, _ = await command("@公車/交通客運")
    assert card["contents"]["type"] == "carousel"
    cards = card["contents"]["contents"]
    assert [c["header"]["contents"][1]["text"] for c in cards] == ["往臺北轉運站", "往新竹轉運站"]
    # 每張卡都帶著自己的標題 —— 滑到哪一張就只看得到那一張。
    assert {c["header"]["contents"][0]["text"] for c in cards} == {"豪泰 2011 主線"}
    assert all("此方向暫無站點資料" in str(c) for c in cards)
    fetch.assert_awaited_once_with("/transport/coaches", cache=False, params={"route": "2011"})

    labels = [item["action"]["label"] for item in card["quickReply"]["items"]]
    assert "切換方向" not in labels and "往新竹轉運站" not in labels


async def test_coach_lists_every_mainline_stop_in_route_order(monkeypatch):
    now = datetime.now(UTC).isoformat()

    def stop(direction, sequence, zh, en):
        return {
            "stop_uid": f"{direction}-{sequence}",
            "stop_sequence": sequence,
            "stop_name": zh,
            "stop_name_en": en,
            "status": "normal",
            "estimate_seconds": 60 * sequence,
            "source_updated_at": now,
            "is_fresh": True,
        }

    directions = [
        {
            "route_id": "2011",
            "direction": 1,
            "stops": [
                stop(1, 3, "最後站", "Last stop"),
                stop(1, 1, "起站", "First stop"),
                stop(1, 2, "中間站", "Middle stop"),
            ],
        },
        {
            "route_id": "2011",
            "direction": 0,
            "stops": [
                stop(0, 3, "回終點", "Return last"),
                stop(0, 1, "回起站", "Return first"),
                stop(0, 2, "回中站", "Return middle"),
            ],
        },
    ]
    fetch = AsyncMock(return_value=directions)
    monkeypatch.setattr(transport.nthuapi, "get", fetch)

    message, _ = await command("@公車/交通客運 lang=en direction=1")
    cards = message["contents"]["contents"]
    assert [c["header"]["contents"][1]["text"] for c in cards] == [
        "To Taipei Bus Station",
        "To Hsinchu Bus Station",
    ]
    stops = [
        [row["contents"][0]["text"] for row in card["body"]["contents"] if row["type"] == "box"]
        for card in cards
    ]
    assert stops == [
        ["First stop", "Middle stop", "Last stop"],
        ["Return first", "Return middle", "Return last"],
    ]
    fetch.assert_awaited_once_with("/transport/coaches", cache=False, params={"route": "2011"})

    reverse, _ = await command("@公車/交通客運 lang=zh direction=0")
    reverse_cards = reverse["contents"]["contents"]
    assert [c["header"]["contents"][1]["text"] for c in reverse_cards] == [
        "往新竹轉運站",
        "往臺北轉運站",
    ]
    zh_stops = [
        [row["contents"][0]["text"] for row in card["body"]["contents"] if row["type"] == "box"]
        for card in reverse_cards
    ]
    assert zh_stops == [
        ["回起站", "回中站", "回終點"],
        ["起站", "中間站", "最後站"],
    ]


async def test_every_card_wears_the_same_header_colour(monkeypatch):
    """表格卡原本把標題改成白底，全 bot 只有它們三張是這樣。"""
    monkeypatch.setattr(transport.nthuapi, "get", AsyncMock(return_value=[]))
    tint = FLEX_THEME["colors"]["tint"]
    tables = {"@公車/交通市公車 stop=nthu", "@公車/交通客運", "@公車/交通YouBike"}
    for cmd in {"@公車", "@公車/交通市公車"} | tables:
        message, _ = await command(cmd)
        container = message["contents"]
        cards = container["contents"] if container["type"] == "carousel" else [container]
        for card in cards:
            assert card["header"]["backgroundColor"] == tint, cmd
            # 只有標題染色：表格卡的內容仍是白底，選單卡維持淡紫底。
            body = card["styles"]["body"]["backgroundColor"]
            assert body == (
                FLEX_THEME["colors"]["surface"] if cmd in tables else FLEX_THEME["colors"]["menu"]
            ), cmd


def _footer_styles(message: dict) -> list[str]:
    return [item["backgroundColor"] for item in message["contents"]["footer"]["contents"]]


async def test_back_looks_the_same_on_every_transport_card():
    """非主要的返回與外部連結都沿用白底一般按鈕。"""
    timetable, _ = await command("@公車/校巴班表")
    stops, _ = await command("@公車/交通市公車")
    assert _footer_styles(timetable) == [FLEX_THEME["colors"]["surface"]]
    assert _footer_styles(stops) == [
        FLEX_THEME["colors"]["surface"],
        FLEX_THEME["colors"]["surface"],
    ]


async def test_the_official_site_is_not_the_main_action():
    """實心按鈕會把人推出 LINE —— 這張卡的主要動作是選一個站。"""
    stops, content = await command("@公車/交通市公車")
    footer = stops["contents"]["footer"]["contents"]
    labels = [item["action"]["label"] for item in footer]
    assert labels == ["官方動態", "返回"]
    assert footer[0]["action"]["uri"] == "https://id.hccg.gov.tw/BusStatus"
    assert footer[0]["contents"][0]["text"] == "官方動態 ↗"
    assert "https://id.hccg.gov.tw/BusStatus" in content
    assert FLEX_THEME["colors"]["brand"] not in _footer_styles(stops)


async def test_table_rows_have_room_above_and_below(monkeypatch):
    """同一號公車的兩個方向會連著出現，沒有留白時兩列會黏在分隔線上。"""
    monkeypatch.setattr(transport.nthuapi, "get", AsyncMock(return_value=[]))
    card, _ = await command("@公車/交通YouBike")
    rows = [row for row in card["contents"]["body"]["contents"] if row["type"] == "box"]
    assert card["contents"]["body"]["spacing"] == "none"
    assert rows, "表格至少要有標頭那一列"
    for row in rows:
        assert row["paddingTop"] == row["paddingBottom"] == FLEX_THEME["spacing"]["table_row"]


async def test_a_bus_that_has_not_left_says_when_it_will(monkeypatch):
    """「尚未發車」只說了現在沒車，沒說要等多久 —— API 在這個狀態會附發車時間。"""
    now = datetime.now(UTC)
    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(
            return_value=[
                {
                    "stop_id": "清華大學",
                    "arrivals": [
                        {
                            "route_name": "182",
                            "sub_route_uid": "182-0",
                            "direction": 0,
                            "destination": "北大橋",
                            "status": "not_departed",
                            "next_bus_time": (now + timedelta(minutes=25)).isoformat(),
                            "source_updated_at": now.isoformat(),
                            "is_fresh": True,
                        }
                    ],
                }
            ]
        ),
    )
    card, content = await command("@公車/交通市公車 stop=nthu")
    expected = (now + timedelta(minutes=25)).astimezone(transport.TZ).strftime("%H:%M")
    assert f"{expected} 發車" in content
    assert "尚未發車" not in content


@pytest.mark.parametrize(
    "value",
    [None, "not a time", "2026-12-10T08:00:00", (datetime.now(UTC) - timedelta(minutes=5))],
)
def test_an_unusable_departure_time_falls_back_to_the_status(value):
    """沒有時區、已經過去、或根本不是時間 —— 寧可說「尚未發車」也不要寫錯的時間。"""
    raw = value.isoformat() if isinstance(value, datetime) else value
    row = {"next_bus_time": raw} if raw is not None else {}
    assert next_bus_time(row, datetime.now(UTC)) is None


def test_departures_sort_after_live_estimates_but_keep_their_own_order():
    """發車時間是離開起點的時刻，不是到這一站的時刻，不能和即時估計直接比。"""
    now = datetime.now(UTC)

    def view(minutes):
        row = {
            "route_name": "1",
            "direction": 0,
            "status": "not_departed",
            "next_bus_time": (now + timedelta(minutes=minutes)).isoformat(),
            "source_updated_at": now.isoformat(),
            "is_fresh": True,
        }
        return bus_view(row, "zh", "city", now)["sort_key"]

    live = bus_view(
        {
            "route_name": "1",
            "direction": 0,
            "status": "normal",
            "estimate_seconds": 3000,
            "source_updated_at": now.isoformat(),
            "is_fresh": True,
        },
        "zh",
        "city",
        now,
    )["sort_key"]
    assert live < view(10) < view(40) < float("inf")


async def test_both_directions_of_a_route_sit_together(monkeypatch):
    """依時間排時，182 的兩個方向會被別的路線隔開，得在整張表裡找同一個號碼。"""
    now = datetime.now(UTC).isoformat()

    def arrival(route, direction, destination, seconds):
        return {
            "route_name": route,
            "sub_route_uid": f"{route}-{direction}",
            "direction": direction,
            "destination": destination,
            "status": "normal",
            "estimate_seconds": seconds,
            "source_updated_at": now,
            "is_fresh": True,
        }

    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(
            return_value=[
                {
                    "stop_id": "清華大學",
                    "arrivals": [
                        arrival("182", 0, "北大橋", 60),
                        arrival("2", 0, "火車站", 300),
                        arrival("182", 1, "高鐵新竹站", 900),
                    ],
                }
            ]
        ),
    )
    card, _ = await command("@公車/交通市公車 stop=nthu")
    # 182 的兩個方向在同一組底下，號碼只出現一次；路線之間仍照最快到的那班排。
    assert groups_of(card["contents"]) == [
        ("182", [["往北大橋", "即將到站"], ["往高鐵新竹站", "約 15 分"]]),
        ("2", [["往火車站", "約 5 分"]]),
    ]


def test_consecutive_runs_of_a_route_become_one_group():
    """分組只看相鄰 —— 排序已經把同路線收在一起，不必再掃全表。"""

    def view(title, heading):
        return {"title": title, "heading": heading, "primary": "約 1 分"}

    assert route_groups(
        [view("182", "往北大橋"), view("182", "往高鐵"), view("2", "往火車站")]
    ) == [
        ("182", [("往北大橋", "約 1 分"), ("往高鐵", "約 1 分")]),
        ("2", [("往火車站", "約 1 分")]),
    ]


async def test_coach_intro_uses_oldest_valid_stamp_in_either_direction(monkeypatch):
    clock = Mock()
    clock.now.return_value = NOW
    monkeypatch.setattr(transport, "datetime", clock)

    def stop(age):
        return {
            "stop_name": str(age),
            "status": "normal",
            "estimate_seconds": 250,
            "source_updated_at": (NOW - timedelta(seconds=age)).isoformat(),
            "is_fresh": True,
        }

    directions = [
        {"route_id": "2011", "direction": 1, "stops": [stop(0), stop(370)]},
        {"route_id": "2011", "direction": 0, "stops": [stop(65)]},
    ]
    monkeypatch.setattr(transport.nthuapi, "get", AsyncMock(return_value=directions))
    intro, card = await command_handler.process_message("@公車/交通客運", None)
    assert "最後更新時間：2026-12-06 20:58 · TDX" in intro.text
    assert intro.quick_reply is None and card.quick_reply
    assert "無即時資訊" in str(card.to_dict())


async def test_unusable_estimate_never_announces_a_success(monkeypatch):
    row = {
        "route_name": "83",
        "direction": 0,
        "status": "normal",
        "source_updated_at": datetime.now(UTC).isoformat(),
        "is_fresh": True,
    }
    monkeypatch.setattr(
        transport.nthuapi,
        "get",
        AsyncMock(return_value=[{"stop_id": "清大南大校區", "arrivals": [row]}]),
    )
    (card,) = await command_handler.process_message("@公車/交通市公車 stop=nanda", None)
    assert "無即時資訊" in str(card.to_dict())
