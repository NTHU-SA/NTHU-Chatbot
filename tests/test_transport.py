from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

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
    assert menu["contents"]["body"]["contents"][0]["action"]["data"] == "@公車/動態公車查詢"
    menu, content = await command("@公車/transport")
    assert menu["altText"] == "Transport and shuttle menu"
    assert "Campus shuttle" in content
    assert "Hsinchu city buses" in content
    assert "lang=en" in content
    assert "繁體中文" in content
    actions = [
        item["action"]
        for item in (
            *menu["contents"]["body"]["contents"],
            *menu["contents"]["footer"]["contents"],
        )
        if "action" in item
    ]
    assert all(len(action["label"]) <= 20 for action in actions)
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
    assert "route=83 direction=all" in content
    assert message["contents"]["type"] == "bubble"
    card = message["contents"]
    assert card["header"]["contents"][0]["text"] == "83"
    assert card["body"]["contents"][0]["text"] == "Last bus has passed"
    assert card["body"]["contents"][0]["size"] == "xxl"
    assert "footer" not in card
    tdx.bus_arrivals.assert_awaited_once_with("city", "83", ("清大南大校區",))


@pytest.mark.parametrize(
    ("age", "seconds", "status", "expected"),
    [
        (0, 0, 0, "Arriving"),
        (60, 180, 0, "About 2 min"),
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
    assert card["body"]["contents"][0]["text"] == "About 2 min"
    assert card["body"]["contents"][0]["size"] == "xxl"
    assert card["body"]["contents"][1]["text"] == "Live estimate"
    assert "Nanda Campus · Outbound" in str(card)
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
    cards = message["contents"]["contents"]
    assert message["contents"]["type"] == "carousel"
    assert len(cards) == 3
    assert [card["header"]["contents"][0]["text"] for card in cards] == [
        "NTHU North Gate",
        "NTHU Delta Building",
        "NTHU Nanda Campus",
    ]
    assert "0" in str(cards[0]) and "5" in str(cards[0])
    assert "bikes" in str(cards[0]) and "docks" in str(cards[0])
    assert "Station out of service" in result
    assert "No live availability" in result
    assert "Station map" in result
    assert "NTHU Delta Building" in result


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
    assert paths[-2:] == [
        "/api/basic/v2/Bus/EstimatedTimeOfArrival/City/Hsinchu/83",
        "/api/basic/v2/Bus/EstimatedTimeOfArrival/InterCity/2011",
    ]
    assert requests[-2].url.params["$filter"] == "StopName/Zh_tw eq '清大南大校區'"


async def test_parallel_tdx_bike_failure_uses_single_domain_error(monkeypatch):
    monkeypatch.delenv("TDX_CLIENT_ID", raising=False)
    with pytest.raises(TransportUnavailable):
        await TdxClient().bikes()
