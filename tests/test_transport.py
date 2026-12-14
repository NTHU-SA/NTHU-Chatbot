from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs

import httpx
import pytest

from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import encode
from src.infrastructure.transport.tdx import TdxClient, TransportUnavailable, next_bus_time
from src.modules.bus import bus, transport
from src.modules.bus.arrivals import bus_view, route_groups
from templates.messages.flex_theme import FLEX_THEME

NOW = datetime(2026, 12, 6, 13, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def transport_enabled(monkeypatch):
    monkeypatch.setenv("TRANSPORT_ENABLED", "true")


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


async def test_menu_registers_normal_command_and_preserves_language(monkeypatch):
    menu, _ = await command("@公車")
    assert (
        menu["contents"]["body"]["contents"][0]["action"]["data"]
        == "v=1&a=transport.shuttle&lang=zh"
    )
    menu, content = await command("@transport")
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
    monkeypatch.setenv("TRANSPORT_ENABLED", "false")
    menu, _ = await command("@公車")
    assert menu["altText"] == "校園公車"
    _, content = await command("@transport/city")
    assert "currently unavailable" in content


async def test_city_table_uses_queried_routes_and_links_both_directions(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    tdx = AsyncMock()
    monkeypatch.setattr(transport, "tdx", tdx)
    tdx.bus_arrivals.return_value = [
        {"RouteName": {"Zh_tw": "83A"}, "Direction": 0, "StopStatus": 1, "UpdateTime": fresh},
        {"RouteName": {"Zh_tw": "83A"}, "Direction": 1, "StopStatus": 3, "UpdateTime": fresh},
    ]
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
    assert body[0]["action"]["uri"].endswith("6A750B42032B2AEC987084E5CA5A3A7F")
    assert [cell["text"] for cell in body[1]["contents"]] == ["Outbound", "Not departed"]
    assert body[1]["action"]["uri"].endswith("6A750B42032B2AEC987084E5CA5A3A7F")
    assert body[2]["action"]["uri"].endswith("507959224FCF2F028BB5E646DF28B6BB")
    assert "footer" not in card
    tdx.bus_arrivals.assert_awaited_once_with("city", "", ("清大南大校區",))


@pytest.mark.parametrize(
    ("age", "seconds", "status", "expected"),
    [
        (0, 0, 0, "Arriving"),
        (60, 180, 0, "2 min"),
        (360, 120, 0, "No live estimate"),
        (180, 60, 0, "No live estimate"),
        (0, 0, 1, "Not departed"),
        (0, None, 2, "Does not stop here"),
        (0, None, 3, "Last bus has passed"),
        (0, None, 4, "No service today"),
        (360, None, 3, "No live estimate"),
    ],
)
def test_bus_estimates_and_status(age, seconds, status, expected):
    row = {
        "SrcUpdateTime": (NOW - timedelta(seconds=age)).isoformat(),
        "UpdateTime": NOW.isoformat(),
        "StopStatus": status,
        "EstimateTime": seconds,
        "Direction": 1,
        "RouteName": {"Zh_tw": "2011"},
    }
    view = bus_view(row, "en", "coach", NOW)
    assert (view["title"], view["heading"]) == ("2011", "To Taipei")
    assert view["primary"] == expected


async def test_coach_falls_back_to_official_stops_and_tickets(monkeypatch):
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(side_effect=TransportUnavailable))
    message, content = await command("@公車/交通客運 lang=en")
    assert message["contents"]["type"] == "bubble"
    assert "TDX data is temporarily unavailable" in content
    assert "To Taipei" not in content
    assert "https://www.howtai.com.tw/en/station" in content
    assert "https://www.howtai.com.tw/en/price" in content


async def test_tdx_routes_share_bus_card_language_and_controls(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    monkeypatch.setattr(
        transport.tdx,
        "bus_arrivals",
        AsyncMock(
            return_value=[
                {
                    "RouteName": {"Zh_tw": "83"},
                    "Direction": 0,
                    "StopStatus": 0,
                    "EstimateTime": 120,
                    "SrcUpdateTime": fresh,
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


async def test_bike_station_join_zero_counts_and_missing_data(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    monkeypatch.setattr(
        transport.tdx,
        "bikes",
        AsyncMock(
            return_value=(
                [
                    {"StationUID": "ABC", "StationName": {"Zh_tw": "YouBike2.0_清華大學(北校門)"}},
                    {"StationUID": "GHI", "StationName": {"Zh_tw": "清華大學(小吃部)"}},
                    {"StationUID": "DEF", "StationName": {"Zh_tw": "清華大學(南大校區)"}},
                ],
                [
                    {
                        "StationUID": "ABC",
                        "AvailableRentBikes": 0,
                        "AvailableReturnBikes": 5,
                        "ServiceStatus": 1,
                        "UpdateTime": fresh,
                    },
                    {
                        "StationUID": "GHI",
                        "AvailableRentBikes": 12,
                        "AvailableReturnBikes": 3,
                        "ServiceStatus": 1,
                        "UpdateTime": fresh,
                    },
                    {"StationUID": "DEF", "ServiceStatus": 2, "UpdateTime": fresh},
                ],
            )
        ),
    )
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
    assert rows[3][1:] == ["—", "—"]
    assert rows[4][1:] == ["—", "—"]
    assert "Station out of service" in result
    assert "No live availability" in result
    assert "Station map" in result
    assert "Delta Building" in result
    assert "NTHU stations" in result  # 校名在標題，不在每一列


@pytest.mark.parametrize(
    ("query", "url"),
    (
        ("@公車/交通YouBike", "https://nthumods.com/zh/youbike"),
        ("@公車/交通YouBike lang=en", "https://nthumods.com/en/youbike"),
    ),
)
async def test_bike_menu_links_to_localized_nthumods_page(monkeypatch, query, url):
    monkeypatch.setattr(transport.tdx, "bikes", AsyncMock(return_value=([], [])))
    message, _ = await command(query)
    actions = {item["action"]["label"]: item["action"] for item in message["quickReply"]["items"]}
    assert actions["NTHUMods YouBike"]["uri"] == url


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


async def test_tdx_caches_token_and_both_bike_feeds(monkeypatch):
    monkeypatch.setenv("TDX_CLIENT_ID", "dummy-id")
    monkeypatch.setenv("TDX_CLIENT_SECRET", "dummy-secret")
    requests = []

    def reply(request):
        requests.append(request)
        if request.method == "POST":
            assert "grant_type=client_credentials" in request.content.decode()
            return httpx.Response(200, json={"access_token": "dummy", "expires_in": 300})
        assert request.headers["authorization"] == "Bearer dummy"
        return httpx.Response(200, json=[])

    client = TdxClient(httpx.MockTransport(reply))
    assert await client.bikes() == ([], [])
    assert await client.bikes() == ([], [])
    await client.bus_arrivals("city", "83", ("清大南大校區",))
    await client.bus_arrivals("coach", "", ())
    paths = [request.url.path for request in requests]
    assert sum(request.method == "POST" for request in requests) == 1
    assert paths.count("/api/basic/v2/Bike/Station/City/Hsinchu") == 1
    assert paths.count("/api/basic/v2/Bike/Availability/City/Hsinchu") == 1
    arrivals = [request for request in requests if "/EstimatedTimeOfArrival/" in request.url.path]
    assert [r.url.path for r in arrivals] == [
        "/api/basic/v2/Bus/EstimatedTimeOfArrival/City/Hsinchu/83",
        "/api/basic/v2/Bus/EstimatedTimeOfArrival/InterCity/2011",
    ]
    assert arrivals[0].url.params["$filter"] == "StopName/Zh_tw eq '清大南大校區'"
    assert "$filter" not in arrivals[1].url.params


async def test_parallel_tdx_bike_failure_uses_single_domain_error(monkeypatch):
    monkeypatch.delenv("TDX_CLIENT_ID", raising=False)
    with pytest.raises(TransportUnavailable):
        await TdxClient().bikes()


@pytest.mark.parametrize(
    ("direction", "names"),
    [("1", ["新竹轉運站", "馬偕醫院", "清華大學"]), ("0", ["臺北轉運站", "清華大學", "馬偕醫院"])],
)
async def test_coach_mainline_fixture_filters_ids_before_next_arrival(
    monkeypatch, direction, names
):
    """Synthetic TDX Route and ETA payloads. IDs deliberately do not encode line names."""
    now = datetime.now(UTC)
    routes = [
        {
            "RouteUID": "parent",
            "RouteName": {"Zh_tw": "2011"},
            "SubRoutes": [
                {"SubRouteUID": uid, "SubRouteName": {"Zh_tw": name}, "Direction": d}
                for d in (0, 1)
                for uid, name in (("A", "2011B"), ("Z", "2011"), ("B", "2011C"))
            ],
        }
    ]
    route_stops = [
        {
            "RouteUID": "parent",
            "SubRoutes": [
                {
                    "SubRouteUID": "Z",
                    "Direction": d,
                    "Stops": [
                        {
                            "StopUID": f"{d}-{index}",
                            "StopSequence": index,
                            "StopName": {"Zh_tw": name, "En": f"Stop {index}"},
                        }
                        for index, name in enumerate(names, start=1)
                    ],
                }
                for d in (0, 1)
            ],
        }
    ]

    def eta(uid, stop, seconds, d):
        return {
            "RouteUID": "parent",
            "SubRouteUID": uid,
            "Direction": d,
            "StopName": {"Zh_tw": stop},
            "StopStatus": 0,
            "EstimateTime": seconds,
            "UpdateTime": now.isoformat(),
        }

    rows = [
        eta("A", names[1], 0, int(direction)),
        eta("B", names[1], 0, int(direction)),
        eta("Z", names[1], 0, 1 - int(direction)),
        eta("Z", names[0], 500, int(direction)),
        eta("Z", names[0], 0, int(direction)),
        eta("Z", names[2], 120, int(direction)),
    ]
    client = TdxClient()

    async def query(kind, path, params=None):
        if kind == "route_metadata":
            return routes
        if kind == "route_stops":
            return route_stops
        assert params is None
        return rows

    fetch = AsyncMock(side_effect=query)
    monkeypatch.setattr(client, "_get", fetch)
    monkeypatch.setattr(transport, "tdx", client)
    message, _ = await command(f"@公車/交通客運 direction={direction}")
    leading = message["contents"]["contents"][0]
    cells = [
        [c["text"] for c in r["contents"]]
        for r in leading["body"]["contents"]
        if r["type"] == "box"
    ]
    assert cells == [[names[0], "即將到站"], [names[1], "無即時資訊"], [names[2], "約 2 分"]]
    # 兩個方向一次問完，換方向不必再打一次 TDX。
    assert fetch.await_count == 3
    assert len(message["contents"]["contents"]) == 2
    _, english = await command(f"@transport/coach direction={direction}")
    assert all(f"Stop {i}" in english for i in (1, 2, 3))


async def test_stale_bike_history_reports_stale_data(monkeypatch):
    stale = (datetime.now(UTC) - timedelta(minutes=6)).isoformat()
    monkeypatch.setattr(
        transport.tdx,
        "bikes",
        AsyncMock(
            return_value=(
                [{"StationUID": "S", "StationName": {"Zh_tw": "清華大學(台達館)"}}],
                [
                    {
                        "StationUID": "S",
                        "ServiceStatus": 1,
                        "UpdateTime": stale,
                        "AvailableRentBikes": 0,
                        "AvailableReturnBikes": 0,
                    }
                ],
            )
        ),
    )
    _, content = await command("@公車/交通YouBike lang=en")
    assert "Stale data" in content
    assert "North Gate" in content
    assert "Snack Bar" in content


async def test_coach_metadata_only_feed_is_logged_empty(monkeypatch):
    monkeypatch.setattr(
        transport.tdx,
        "bus_arrivals",
        AsyncMock(
            return_value=[
                {
                    "Direction": 1,
                    "StopUID": "stop-1",
                    "StopSequence": 1,
                    "StopName": {"Zh_tw": "清華大學"},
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
            "RouteName": {"Zh_tw": number},
            "DestinationStopName": {"En": "Science Park"},
            "Direction": 0,
            "EstimateTime": seconds,
            "StopStatus": 0,
            "UpdateTime": now,
        }

    rows = [arrival(str(n), n * 60) for n in range(10, 0, -1)] + [arrival("10", 0)]
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(return_value=rows))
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
    """來源掛掉時，三個站各寫一次「無即時資訊」等於同一句話講四遍。"""
    monkeypatch.setattr(transport.tdx, "bikes", AsyncMock(side_effect=TransportUnavailable))
    _, content = await command("@公車/交通YouBike")
    assert content.count("暫時無法取得資料") == 1
    assert "無即時資訊" not in content

    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(side_effect=TransportUnavailable))
    _, coach = await command("@公車/交通客運")
    assert coach.count("暫時無法從 TDX 取得資料") == 1
    assert "無即時資訊" not in coach


async def test_the_two_number_columns_sit_together_on_the_right(monkeypatch):
    """靠左的可借欄會被撐到卡片中央，和可還隔很遠。"""
    monkeypatch.setattr(transport.tdx, "bikes", AsyncMock(return_value=([], [])))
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
    """換方向原本要按一次按鈕再打一次 TDX；兩張卡一次給完，用滑的。"""
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(return_value=[]))
    card, _ = await command("@公車/交通客運")
    assert card["contents"]["type"] == "carousel"
    cards = card["contents"]["contents"]
    assert [c["header"]["contents"][1]["text"] for c in cards] == ["往臺北轉運站", "往新竹轉運站"]
    # 每張卡都帶著自己的標題 —— 滑到哪一張就只看得到那一張。
    assert {c["header"]["contents"][0]["text"] for c in cards} == {"豪泰 2011 主線"}
    assert all("此方向暫無站點資料" in str(c) for c in cards)
    transport.tdx.bus_arrivals.assert_awaited_once()

    labels = [item["action"]["label"] for item in card["quickReply"]["items"]]
    assert "切換方向" not in labels and "往新竹轉運站" not in labels


async def test_coach_lists_every_mainline_stop_in_route_order(monkeypatch):
    now = datetime.now(UTC).isoformat()
    rows = [
        {
            "Direction": direction,
            "StopUID": f"{direction}-{sequence}",
            "StopSequence": sequence,
            "StopName": {"Zh_tw": zh, "En": en},
            "StopStatus": 0,
            "EstimateTime": 60 * sequence,
            "SrcUpdateTime": now,
        }
        for direction in (0, 1)
        for sequence, zh, en in [
            (3, "最後站", "Last stop"),
            (1, "起站", "First stop"),
            (2, "中間站", "Middle stop"),
        ]
    ]
    fetch = AsyncMock(return_value=rows)
    monkeypatch.setattr(transport.tdx, "bus_arrivals", fetch)

    message, _ = await command("@公車/交通客運 lang=en direction=1")

    cards = message["contents"]["contents"]
    stops = [
        [row["contents"][0]["text"] for row in card["body"]["contents"] if row["type"] == "box"]
        for card in cards
    ]
    assert stops == [
        ["First stop", "Middle stop", "Last stop"],
        ["First stop", "Middle stop", "Last stop"],
    ]
    fetch.assert_awaited_once_with("coach", "", ())


async def test_every_card_wears_the_same_header_colour(monkeypatch):
    """表格卡原本把標題改成白底，全 bot 只有它們三張是這樣。"""
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(return_value=[]))
    monkeypatch.setattr(transport.tdx, "bikes", AsyncMock(return_value=([], [])))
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
    monkeypatch.setattr(transport.tdx, "bikes", AsyncMock(return_value=([], [])))
    card, _ = await command("@公車/交通YouBike")
    rows = [row for row in card["contents"]["body"]["contents"] if row["type"] == "box"]
    assert card["contents"]["body"]["spacing"] == "none"
    assert rows, "表格至少要有標頭那一列"
    for row in rows:
        assert row["paddingTop"] == row["paddingBottom"] == FLEX_THEME["spacing"]["table_row"]


async def test_a_bus_that_has_not_left_says_when_it_will_get_here(monkeypatch):
    """「尚未發車」只說了現在沒車，沒說要等多久 —— TDX 在這個狀態會附到站時間。"""
    now = datetime.now(UTC)
    monkeypatch.setattr(
        transport.tdx,
        "bus_arrivals",
        AsyncMock(
            return_value=[
                {
                    "RouteName": {"Zh_tw": "182"},
                    "SubRouteUID": "182-0",
                    "Direction": 0,
                    "DestinationStopName": {"Zh_tw": "北大橋"},
                    "StopStatus": 1,
                    "NextBusTime": (now + timedelta(minutes=25)).isoformat(),
                    "SrcUpdateTime": now.isoformat(),
                    "UpdateTime": now.isoformat(),
                }
            ]
        ),
    )
    card, content = await command("@公車/交通市公車 stop=nthu")
    expected = (now + timedelta(minutes=25)).astimezone(transport.TZ).strftime("%H:%M")
    assert f"{expected} 到站" in content
    assert "尚未發車" not in content


@pytest.mark.parametrize(
    "value",
    [None, "not a time", "2026-12-10T08:00:00", (datetime.now(UTC) - timedelta(minutes=5))],
)
def test_an_unusable_arrival_time_falls_back_to_the_status(value):
    """沒有時區、已經過去、或根本不是時間 —— 寧可說「尚未發車」也不要寫錯的時間。"""
    raw = value.isoformat() if isinstance(value, datetime) else value
    row = {"NextBusTime": raw} if raw is not None else {}
    assert next_bus_time(row, datetime.now(UTC)) is None


def test_a_scheduled_arrival_sorts_by_when_it_gets_here():
    """NextBusTime 是「下一班到達本站」的時刻，和即時估計同一把尺。

    原本把它整批加一天推到最後，是把它誤讀成「從起點發車」的時間。
    """
    now = datetime.now(UTC)

    def scheduled(minutes):
        return bus_view(
            {
                "RouteName": {"Zh_tw": "1"},
                "Direction": 0,
                "StopStatus": 1,
                "NextBusTime": (now + timedelta(minutes=minutes)).isoformat(),
                "SrcUpdateTime": now.isoformat(),
            },
            "zh",
            "city",
            now,
        )["sort_key"]

    live = bus_view(
        {
            "RouteName": {"Zh_tw": "1"},
            "Direction": 0,
            "StopStatus": 0,
            "EstimateTime": 2400,
            "SrcUpdateTime": now.isoformat(),
        },
        "zh",
        "city",
        now,
    )["sort_key"]
    # 40 分後的即時估計夾在 12 分與 55 分的班次中間，不再被推到全部後面。
    assert scheduled(12) < live < scheduled(55) < float("inf")


async def test_both_directions_of_a_route_sit_together(monkeypatch):
    """依時間排時，182 的兩個方向會被別的路線隔開，得在整張表裡找同一個號碼。"""
    now = datetime.now(UTC).isoformat()

    def arrival(route, direction, destination, seconds):
        return {
            "RouteName": {"Zh_tw": route},
            "SubRouteUID": f"{route}-{direction}",
            "Direction": direction,
            "DestinationStopName": {"Zh_tw": destination},
            "StopStatus": 0,
            "EstimateTime": seconds,
            "SrcUpdateTime": now,
            "UpdateTime": now,
        }

    monkeypatch.setattr(
        transport.tdx,
        "bus_arrivals",
        AsyncMock(
            return_value=[
                arrival("182", 0, "北大橋", 60),
                arrival("2", 0, "火車站", 300),
                arrival("182", 1, "高鐵新竹站", 900),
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
    rows = [
        {
            "StopName": {"Zh_tw": str(age)},
            "Direction": direction,
            "StopStatus": 0,
            "EstimateTime": 250,
            "SrcUpdateTime": (NOW - timedelta(seconds=age)).isoformat(),
        }
        for direction, age in [(1, 0), (0, 65), (1, 370)]
    ]
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(return_value=rows))
    intro, card = await command_handler.process_message("@公車/交通客運", None)
    assert "最後更新時間：2026-12-06 20:58 · TDX" in intro.text
    assert intro.quick_reply is None and card.quick_reply
    assert "無即時資訊" in str(card.to_dict())


async def test_unusable_estimate_never_announces_a_success(monkeypatch):
    row = {
        "RouteName": {"Zh_tw": "83"},
        "Direction": 0,
        "StopStatus": 0,
        "UpdateTime": datetime.now(UTC).isoformat(),
    }
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(return_value=[row]))
    (card,) = await command_handler.process_message("@公車/交通市公車 stop=nanda", None)
    assert "無即時資訊" in str(card.to_dict())


@pytest.mark.parametrize(
    "lang, origin, rest", [("zh", "發車", "到站"), ("en", "Departs", "Arrives")]
)
def test_the_first_stop_departs_and_the_rest_arrive(lang, origin, rest):
    """車不會「到達」自己的起點 —— 寫到站會讓人以為還要再等它開過來。"""
    now = datetime.now(UTC)

    def row(name, sequence, minutes):
        return {
            "RouteName": {"Zh_tw": "2011"},
            "Direction": 1,
            "StopName": {"Zh_tw": name, "En": name},
            "StopUID": name,
            "StopSequence": sequence,
            "StopStatus": 1,
            "NextBusTime": (now + timedelta(minutes=minutes)).isoformat(),
            "SrcUpdateTime": now.isoformat(),
        }

    # 故意亂序餵進去：起點要由 StopSequence 決定，不是由輸入順序決定。
    stops = transport.coach_stop_rows(
        [row("馬偕醫院", 2, 26), row("新竹轉運站", 1, 20), row("清華大學", 3, 33)], 1, lang, now
    )
    assert [name for name, _ in stops] == ["新竹轉運站", "馬偕醫院", "清華大學"]
    verbs = [origin if origin in view["primary"] else rest for _, view in stops]
    assert verbs == [origin, rest, rest]


def test_a_live_estimate_at_the_origin_is_still_an_estimate():
    """起點只改「尚未發車」那一種狀態；車已經在跑時仍然是倒數。"""
    now = datetime.now(UTC)
    view = bus_view(
        {
            "RouteName": {"Zh_tw": "2011"},
            "Direction": 1,
            "StopStatus": 0,
            "EstimateTime": 300,
            "SrcUpdateTime": now.isoformat(),
        },
        "zh",
        "coach",
        now,
        at_origin=True,
    )
    assert view["primary"] == "約 5 分"
