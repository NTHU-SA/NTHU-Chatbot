"""TDX client for off-campus transport."""

import asyncio
import os
from datetime import datetime, timedelta
from time import monotonic
from typing import Any

import httpx
from cachetools import TTLCache

from log import logger

HOST = "https://tdx.transportdata.tw"
TOKEN_URL = f"{HOST}/auth/realms/TDXConnect/protocol/openid-connect/token"
API_URL = f"{HOST}/api/basic/v2"
CITY = "Hsinchu"
FRESHNESS = timedelta(minutes=5)
DATA_CACHE_SECONDS = 60
BUS_PATHS = {"city": f"City/{CITY}", "coach": "InterCity/2011"}


class TransportUnavailable(Exception):
    pass


def next_bus_time(row: dict, now: datetime) -> datetime | None:
    """TDX 在 StopStatus=1 時附的下一班**到達本站**的時間。

    官方定義是「下一班公車到達時間」，不是從起點發車的時間。

    沒有、壞掉或已經過去的一律回 None —— 寧可退回「尚未發車」，也不要寫一個
    已經過了的時間。
    """
    try:
        stamp = datetime.fromisoformat(row.get("NextBusTime"))
    except TypeError, ValueError:
        return None
    return stamp if stamp.tzinfo and stamp >= now else None


def source_time(row: dict, now: datetime) -> datetime | None:
    value = row.get("SrcUpdateTime") or row.get("UpdateTime")
    try:
        stamp = datetime.fromisoformat(value)
    except TypeError, ValueError:
        return None
    if stamp.tzinfo and -timedelta(minutes=1) <= now - stamp <= FRESHNESS:
        return stamp
    return None


def _route_key(row: dict) -> tuple:
    return row.get("RouteUID"), row.get("SubRouteUID"), row.get("Direction")


def _stop_name(row: dict) -> str | None:
    return (row.get("StopName") or {}).get("Zh_tw")


def _stop_key(row: dict) -> tuple:
    return _route_key(row), _stop_name(row)


class TdxClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport
        self._tokens = TTLCache(maxsize=1, ttl=3600)
        self._data = TTLCache(maxsize=128, ttl=DATA_CACHE_SECONDS, timer=monotonic)
        self._pending: dict[tuple, asyncio.Task[list[dict]]] = {}
        self._token_lock = asyncio.Lock()

    async def _token(self, http: httpx.AsyncClient) -> str:
        async with self._token_lock:
            cached = self._tokens.get("tdx")
            if cached and monotonic() < cached[1]:
                return cached[0]
            client_id = os.getenv("TDX_CLIENT_ID", "").strip()
            client_secret = os.getenv("TDX_CLIENT_SECRET", "").strip()
            if not client_id or not client_secret:
                raise TransportUnavailable("credentials")
            response = await http.post(
                TOKEN_URL,
                data={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
            )
            response.raise_for_status()
            data = response.json()
            token, ttl = data["access_token"], data["expires_in"]
            if not isinstance(token, str) or not token or type(ttl) is not int or ttl <= 0:
                raise ValueError("Invalid TDX token")
            self._tokens["tdx"] = (token, monotonic() + max(0, ttl - 30))
            return token

    async def _get(
        self, operation: str, path: str, params: dict[str, Any] | None = None
    ) -> list[dict]:
        # Cache raw rows only. Language, arrival countdowns and freshness are per reply.
        key = path, tuple(sorted((params or {}).items()))
        cached = self._data.get(key)
        if cached is not None:
            return cached

        def completed(task):
            self._pending.pop(key)
            if not task.cancelled() and task.exception() is None:
                self._data[key] = task.result()

        task = self._pending.get(key)
        if task is None:
            task = asyncio.create_task(self._fetch(operation, path, params))
            self._pending[key] = task
            task.add_done_callback(completed)
        # Cancelling one webhook must not cancel another caller's request.
        return await asyncio.shield(task)

    async def _fetch(self, operation: str, path: str, params: dict[str, Any] | None) -> list[dict]:
        started = monotonic()
        status = None
        try:
            async with (
                asyncio.timeout(5),
                httpx.AsyncClient(transport=self._transport, timeout=3) as http,
            ):
                token = await self._token(http)
                response = await http.get(
                    f"{API_URL}/{path}",
                    params={"$format": "JSON", **(params or {})},
                    headers={"Authorization": f"Bearer {token}"},
                )
                status = response.status_code
                if status == 401:
                    cached = self._tokens.get("tdx")
                    if cached and cached[0] == token:
                        self._tokens.pop("tdx", None)
                response.raise_for_status()
                rows = response.json()
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise ValueError("Invalid TDX data")
        except (
            httpx.HTTPError,
            TimeoutError,
            KeyError,
            ValueError,
            TypeError,
            TransportUnavailable,
        ) as error:
            if isinstance(error, httpx.HTTPStatusError):
                status = error.response.status_code
            logger.warning(
                "TDX operation={} status={} error={} duration_ms={:.0f}",
                operation,
                status,
                type(error).__name__,
                (monotonic() - started) * 1000,
            )
            raise TransportUnavailable from error
        logger.info(
            "TDX operation={} status={} duration_ms={:.0f}",
            operation,
            status,
            (monotonic() - started) * 1000,
        )
        return rows

    async def _route_metadata(self, kind: str) -> dict:
        try:
            routes = await self._get("route_metadata", f"Bus/Route/{BUS_PATHS[kind]}")
        except TransportUnavailable:
            # City destinations are optional. Coaches need the directory to exclude branches.
            if kind == "city":
                return {}
            raise
        metadata = {}
        for route in routes:
            for sub in route.get("SubRoutes") or []:
                key = route.get("RouteUID"), sub.get("SubRouteUID"), sub.get("Direction")
                if None in key:
                    continue
                if kind == "coach" and any(
                    (entry.get(field) or {}).get("Zh_tw") != "2011"
                    for entry, field in ((route, "RouteName"), (sub, "SubRouteName"))
                ):
                    continue
                # Route endpoints are valid only for the base route, not its branches.
                destination = {}
                if sub.get("SubRouteName") == route.get("RouteName") and key[2] in (0, 1):
                    prefix = "Destination" if key[2] == 0 else "Departure"
                    destination = {
                        lang: route.get(prefix + "StopName" + suffix)
                        for lang, suffix in (("Zh_tw", "Zh"), ("En", "En"))
                    }
                metadata[key] = destination
        return metadata

    async def _stops_of_route(self, kind: str) -> list[dict]:
        routes = await self._get("route_stops", f"Bus/StopOfRoute/{BUS_PATHS[kind]}")
        stops = []
        for route in routes:
            for sub in route.get("SubRoutes") or [route]:
                key = route.get("RouteUID"), sub.get("SubRouteUID"), sub.get("Direction")
                if None in key:
                    continue
                for stop in sub.get("Stops") or []:
                    stops.append(
                        stop
                        | {
                            "RouteUID": key[0],
                            "SubRouteUID": key[1],
                            "Direction": key[2],
                        }
                    )
        return stops

    async def bus_arrivals(self, kind: str, route: str, stops: tuple[str, ...]) -> list[dict]:
        path = BUS_PATHS[kind]
        if kind == "city" and route:
            path += f"/{route}"
        # The stop names come from the built-in menu, never from raw LINE input.
        filter_ = " or ".join(f"StopName/Zh_tw eq '{stop}'" for stop in stops)
        try:
            async with asyncio.TaskGroup() as tasks:
                eta = tasks.create_task(
                    self._get(
                        kind,
                        f"Bus/EstimatedTimeOfArrival/{path}",
                        {"$filter": filter_} if stops else None,
                    )
                )
                directory = tasks.create_task(self._route_metadata(kind))
                stop_list = (
                    tasks.create_task(self._stops_of_route(kind)) if kind == "coach" else None
                )
        except* TransportUnavailable as errors:
            raise TransportUnavailable from errors

        routes = directory.result()
        route_stops = [
            stop
            for stop in (stop_list.result() if stop_list else [])
            if _route_key(stop) in routes and (not stops or _stop_name(stop) in stops)
        ]
        stop_metadata = {_stop_key(stop): stop for stop in route_stops}
        result = []
        for row in eta.result():
            if stops and _stop_name(row) not in stops:
                continue
            key = _route_key(row)
            if kind == "coach" and key not in routes:
                continue
            if route and route != (row.get("RouteName") or {}).get("Zh_tw"):
                continue
            metadata = stop_metadata.get(_stop_key(row), {})
            arrival = metadata | row
            # ETA may supply only the Chinese name. Keep the English name from StopOfRoute.
            if metadata:
                arrival["StopName"] = (metadata.get("StopName") or {}) | (row.get("StopName") or {})
            arrival["DestinationStopName"] = row.get("DestinationStopName") or routes.get(key, {})
            result.append(arrival)
        if route_stops:
            live_stops = {_stop_key(row) for row in result}
            result.extend(stop for stop in route_stops if _stop_key(stop) not in live_stops)
        return result

    async def bikes(self) -> tuple[list[dict], list[dict]]:
        try:
            async with asyncio.TaskGroup() as tasks:
                stations = tasks.create_task(
                    self._get("bike_stations", f"Bike/Station/City/{CITY}")
                )
                counts = tasks.create_task(self._get("bike_live", f"Bike/Availability/City/{CITY}"))
        except* TransportUnavailable as errors:
            raise TransportUnavailable from errors
        return stations.result(), counts.result()
