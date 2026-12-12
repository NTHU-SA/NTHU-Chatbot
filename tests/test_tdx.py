"""TDX cache behaviour with a monotonic clock and no external requests."""

import asyncio
from collections import Counter
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import httpx
import pytest

from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import decode, encode
from src.infrastructure.transport import tdx
from src.modules.bus import transport


@pytest.fixture
def clock(monkeypatch):
    timer = Mock(return_value=0)
    monkeypatch.setattr(tdx, "monotonic", timer)
    monkeypatch.setenv("TDX_CLIENT_ID", "test")
    monkeypatch.setenv("TDX_CLIENT_SECRET", "test")
    return timer


def client_for(reply):
    async def handle(request):
        if request.method == "POST":
            return httpx.Response(200, json={"access_token": "test", "expires_in": 300})
        return await reply(request)

    return tdx.TdxClient(httpx.MockTransport(handle))


async def test_all_feeds_expire_at_one_minute_even_for_empty_results(clock):
    calls = Counter()

    async def reply(request):
        calls[request.url.path] += 1
        return httpx.Response(200, json=[])

    client = client_for(reply)

    async def query():
        return await asyncio.gather(
            client.bikes(),
            client.bus_arrivals("city", "83", ("北校門",)),
            client.bus_arrivals("coach", "", ()),
        )

    await asyncio.gather(query(), query(), query())
    assert len(calls) == 7  # Two bike feeds, two ETAs, two directories, coach stops.
    assert set(calls.values()) == {1}
    clock.return_value = 59.99
    await query()
    assert set(calls.values()) == {1}
    clock.return_value = 60
    await query()
    assert set(calls.values()) == {2}


async def test_cache_distinguishes_route_and_stop_filter(clock):
    calls = []

    async def reply(request):
        if "/EstimatedTimeOfArrival/" in request.url.path:
            calls.append((request.url.path.split("/")[-1], request.url.params["$filter"]))
        return httpx.Response(200, json=[])

    client = client_for(reply)
    for route, stop in [("83", "北校門"), ("83", "清華大學"), ("1", "清華大學"), ("83", "北校門")]:
        await client.bus_arrivals("city", route, (stop,))
    assert calls == [
        ("83", "StopName/Zh_tw eq '北校門'"),
        ("83", "StopName/Zh_tw eq '清華大學'"),
        ("1", "StopName/Zh_tw eq '清華大學'"),
    ]


@pytest.mark.parametrize("status,body", [(429, []), (503, []), (200, {}), (200, [None])])
async def test_failed_feed_retries_without_refetching_successful_feed(clock, status, body):
    calls = Counter()

    async def reply(request):
        feed = request.url.path.split("/")[-3]
        calls[feed] += 1
        if feed == "Availability" and calls[feed] == 1:
            return httpx.Response(status, json=body)
        return httpx.Response(200, json=[{"StationUID": "1"}])

    client = client_for(reply)
    with pytest.raises(tdx.TransportUnavailable):
        await client.bikes()
    stations, counts = await client.bikes()
    assert stations == counts == [{"StationUID": "1"}]
    assert calls == {"Station": 1, "Availability": 2}


async def test_cancelling_one_caller_does_not_cancel_shared_requests(clock):
    started, release = asyncio.Event(), asyncio.Event()
    calls = []

    async def reply(request):
        calls.append(request.url.path)
        if len(calls) == 2:
            started.set()
        await release.wait()
        return httpx.Response(200, json=[])

    client = client_for(reply)
    async with asyncio.timeout(3):
        first = asyncio.create_task(client.bikes())
        second = asyncio.create_task(client.bikes())
        await started.wait()
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        release.set()
        assert await second == ([], [])
    assert len(calls) == 2


async def test_shared_rows_are_localized_and_aged_for_each_reply(clock, monkeypatch):
    start = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)
    requests = []

    async def reply(request):
        requests.append(request.url.path)
        if "/Route/" in request.url.path:
            return httpx.Response(200, json=[])
        return httpx.Response(
            200,
            json=[
                {
                    "RouteName": {"Zh_tw": "83"},
                    "StopName": {"Zh_tw": "北校門"},
                    "DestinationStopName": {"Zh_tw": "南大校區", "En": "Nanda"},
                    "Direction": 0,
                    "StopStatus": 0,
                    "EstimateTime": 130,
                    "SrcUpdateTime": start.isoformat(),
                }
            ],
        )

    monkeypatch.setenv("TRANSPORT_ENABLED", "true")
    monkeypatch.setattr(transport, "tdx", client_for(reply))
    now = Mock()
    monkeypatch.setattr(transport, "datetime", now)
    now.now.return_value = start
    zh_intro, zh = await command_handler.process_message("@公車/交通市公車 stop=north", None)
    assert "約 3 分" in str(zh.to_dict()) and "往南大校區" in str(zh.to_dict())
    clock.return_value = 30
    now.now.return_value = start + timedelta(seconds=30)
    en = decode(encode("transport.city", "en", stop="north"))
    en_intro, card = await command_handler.process_message(en, None)
    assert "最後更新時間：2026-12-10 08:00" in zh_intro.text
    assert "Last updated 2026-12-10 08:00" in en_intro.text
    assert "2 min" in str(card.to_dict()) and "To Nanda" in str(card.to_dict())
    assert len(requests) == 2


async def test_directory_outage_only_blocks_coaches(clock):
    async def reply(request):
        if "/Route/" in request.url.path:
            return httpx.Response(503)
        return httpx.Response(200, json=[{"StopName": {"Zh_tw": "清華大學"}}])

    client = client_for(reply)
    (arrival,) = await client.bus_arrivals("city", "", ("清華大學",))
    assert arrival["DestinationStopName"] == {}
    with pytest.raises(tdx.TransportUnavailable):
        await client.bus_arrivals("coach", "", ())
