from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from urllib.parse import parse_qs

import httpx
import pytest

from src.app.handlers.command_handler import command_handler
from src.infrastructure.transport.tdx import TdxClient, TransportUnavailable
from src.modules.bus import bus, transport

NOW = datetime(2026, 12, 6, 13, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def transport_enabled(monkeypatch):
    monkeypatch.setenv("TRANSPORT_ENABLED", "true")


async def command(text):
    messages = await command_handler.process_message(text, "test")
    assert isinstance(messages, list)
    message = messages[0].to_dict()
    return message, str(message)


async def test_menu_registers_normal_command_and_preserves_language(monkeypatch):
    menu, _ = await command("@公車")
    assert (
        menu["contents"]["body"]["contents"][0]["action"]["data"]
        == "v=1&a=transport.shuttle&lang=zh"
    )
    menu, content = await command("@公車/transport")
    assert menu["altText"] == "Transport"
    actions = [item["action"] for item in menu["contents"]["body"]["contents"]]
    assert [a["label"] for a in actions] == [
        "Campus Shuttle",
        "Hsinchu City Bus",
        "Howtai 2011",
        "YouBike",
    ]
    assert all("lang=en" in a["data"] and "displayText" not in a for a in actions)
    monkeypatch.setenv("TRANSPORT_ENABLED", "false")
    _, content = await command("@公車")
    assert "@公車/交通" not in content
    _, content = await command("@公車/transport")
    assert "currently unavailable" in content


async def test_city_stop_route_direction_and_current_status(monkeypatch):
    fresh = datetime.now(UTC).isoformat()
    tdx = AsyncMock()
    monkeypatch.setattr(transport, "tdx", tdx)
    tdx.bus_arrivals.return_value = [
        {"RouteName": {"Zh_tw": "83"}, "Direction": 0, "StopStatus": 1, "UpdateTime": fresh},
        {"RouteName": {"Zh_tw": "83"}, "Direction": 1, "StopStatus": 3, "UpdateTime": fresh},
    ]
    message, content = await command("@公車/交通市公車 lang=en stop=nanda route=83 direction=1")
    assert "Last bus has passed" in content
    assert "Not departed" not in content
    assert "Switch direction" in content
    refresh, switch, *_ = [
        parse_qs(item["action"].get("data", "")) for item in message["quickReply"]["items"]
    ]
    assert refresh == {
        "v": ["1"],
        "a": ["transport.city"],
        "lang": ["en"],
        "stop": ["nanda"],
        "route": ["83"],
        "direction": ["1"],
    }
    assert switch == refresh | {"direction": ["all"]}
    card = message["contents"]
    assert card["header"]["contents"][0]["text"] == "Nanda Campus"
    assert [cell["text"] for cell in card["body"]["contents"][0]["contents"]] == [
        "83",
        "Inbound",
        "Last bus has passed",
    ]
    assert "footer" not in card
    tdx.bus_arrivals.assert_awaited_once_with("city", "83", ("清大南大校區",))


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
    label, value, _ = transport.bus_row(row, "en", "coach", NOW)
    assert label == "2011 · To Taipei"
    assert value == expected


async def test_coach_falls_back_to_official_stops_and_tickets(monkeypatch):
    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(side_effect=TransportUnavailable))
    _, content = await command("@公車/交通客運 lang=en stop=nthu")
    assert "To Taipei" in content
    assert "Data is unavailable" in content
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
    message, content = await command("@公車/交通市公車 lang=en stop=nanda route=83")
    assert content.count("83") >= 2
    card = message["contents"]
    assert [cell["text"] for cell in card["body"]["contents"][0]["contents"]] == [
        "83",
        "Outbound",
        "2 min",
    ]
    assert [item["action"]["label"] for item in message["quickReply"]["items"]][:3] == [
        "Refresh",
        "Switch direction",
        "Choose route",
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
                    {"StationUID": "DEF", "ServiceStatus": 2, "UpdateTime": fresh},
                ],
            )
        ),
    )
    message, result = await command("@公車/交通YouBike lang=en stop=all")
    assert message["contents"]["type"] == "bubble"
    rows = [
        [cell["text"] for cell in row["contents"]]
        for row in message["contents"]["body"]["contents"]
        if row["type"] == "box"
    ]
    assert rows[0] == ["Station", "Bikes", "Docks"]
    assert rows[1] == ["North Gate", "0", "5"]
    assert rows[2][1:] == ["—", "—"]
    assert "Station out of service" in result
    assert "No live availability" in result
    assert "Station map" in result
    assert "Delta Building" in result
    assert "NTHU stations" in result  # 校名在標題，不在每一列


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
        "@公車/交通校車 lang=en route=main stop=north day=weekend", "test"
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


async def test_tdx_caches_token_and_station_metadata_only(monkeypatch):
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
    await client.bus_arrivals("coach", "", ("清華大學",))
    paths = [request.url.path for request in requests]
    assert sum(request.method == "POST" for request in requests) == 1
    assert paths.count("/api/basic/v2/Bike/Station/City/Hsinchu") == 1
    assert paths.count("/api/basic/v2/Bike/Availability/City/Hsinchu") == 2
    arrivals = [request for request in requests if "/EstimatedTimeOfArrival/" in request.url.path]
    assert [r.url.path for r in arrivals] == [
        "/api/basic/v2/Bus/EstimatedTimeOfArrival/City/Hsinchu/83",
        "/api/basic/v2/Bus/EstimatedTimeOfArrival/InterCity/2011",
    ]
    assert arrivals[0].url.params["$filter"] == "StopName/Zh_tw eq '清大南大校區'"


async def test_parallel_tdx_bike_failure_uses_single_domain_error(monkeypatch):
    monkeypatch.delenv("TDX_CLIENT_ID", raising=False)
    with pytest.raises(TransportUnavailable):
        await TdxClient().bikes()


@pytest.mark.parametrize(
    ("direction", "names"),
    [("1", ["新竹轉運站", "馬偕醫院", "清華大學"]), ("0", ["清華大學", "馬偕醫院", "新竹轉運站"])],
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
        assert all(n in params["$filter"] for n in names)
        return rows

    fetch = AsyncMock(side_effect=query)
    monkeypatch.setattr(client, "_get", fetch)
    monkeypatch.setattr(transport, "tdx", client)
    message, _ = await command(f"@公車/交通客運 stop=mackay direction={direction}")
    cells = [
        [c["text"] for c in r["contents"]]
        for r in message["contents"]["body"]["contents"]
        if r["type"] == "box"
    ]
    assert cells == [[names[0], "即將到站"], [names[1], "無即時資訊"], [names[2], "約 2 分"]]
    assert fetch.await_count == 2


async def test_stale_bike_history_keeps_single_station(monkeypatch):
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
    _, content = await command("@公車/交通YouBike stop=delta lang=en")
    assert "Stale data" in content and "North Gate" not in content


async def test_city_compares_next_arrivals_and_links_to_remaining_routes(monkeypatch):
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
    rows = [row for row in card["contents"]["body"]["contents"] if row["type"] == "box"]
    assert len(rows) == 8
    assert [c["text"] for c in rows[0]["contents"]] == ["10", "To Science Park", "Arriving"]
    assert rows[1]["contents"][0]["text"] == "1"
    picker = card["quickReply"]["items"][2]["action"]["data"]
    from src.app.handlers.postbacks import decode

    choices, _ = await command(decode(picker))
    next_page = choices["contents"]["body"]["contents"][-1]["action"]
    assert next_page["label"] == "Next page"
    remaining, _ = await command(decode(next_page["data"]))
    assert "9" in [b["action"]["label"] for b in remaining["contents"]["body"]["contents"]]


async def test_shuttle_entry_starts_with_directions_and_carries_ancillary_links():
    card, _ = await command("@公車/接駁車 lang=en")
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


async def test_an_outage_is_stated_once_not_once_per_station(monkeypatch):
    """來源掛掉時，三個站各寫一次「無即時資訊」等於同一句話講四遍。"""
    monkeypatch.setattr(transport.tdx, "bikes", AsyncMock(side_effect=TransportUnavailable))
    _, content = await command("@公車/交通YouBike")
    assert content.count("暫時無法取得資料") == 1
    assert "無即時資訊" not in content

    monkeypatch.setattr(transport.tdx, "bus_arrivals", AsyncMock(side_effect=TransportUnavailable))
    _, coach = await command("@公車/交通客運")
    assert coach.count("暫時無法取得資料") == 1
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
