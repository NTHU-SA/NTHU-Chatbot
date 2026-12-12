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
METADATA_CACHE_SECONDS = 30


class TransportUnavailable(Exception):
    pass


def next_bus_time(row: dict, now: datetime) -> datetime | None:
    """TDX 在 StopStatus=1 時附的下一班發車時間。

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


class TdxClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport
        self._tokens = TTLCache(maxsize=1, ttl=3600)
        self._stations = TTLCache(maxsize=1, ttl=METADATA_CACHE_SECONDS)
        self._routes = TTLCache(maxsize=2, ttl=METADATA_CACHE_SECONDS)
        self._route_stops = TTLCache(maxsize=2, ttl=METADATA_CACHE_SECONDS)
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

    async def _route_metadata(self, kind):
        if kind not in self._routes:
            path = "InterCity/2011" if kind == "coach" else f"City/{CITY}"
            routes = await self._get("route_metadata", f"Bus/Route/{path}")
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
            self._routes[kind] = metadata
        return self._routes[kind]

    async def _stops_of_route(self, kind: str) -> list[dict]:
        if kind not in self._route_stops:
            path = "InterCity/2011" if kind == "coach" else f"City/{CITY}"
            routes = await self._get("route_stops", f"Bus/StopOfRoute/{path}")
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
            self._route_stops[kind] = stops
        return self._route_stops[kind]

    async def bus_arrivals(self, kind: str, route: str, stops: tuple[str, ...]) -> list[dict]:
        path = "InterCity/2011" if kind == "coach" else f"City/{CITY}"
        if kind == "city" and route:
            path += f"/{route}"
        # The stop names come from the built-in menu, never from raw LINE input.
        filter_ = " or ".join(f"StopName/Zh_tw eq '{stop}'" for stop in stops)
        rows, routes = await asyncio.gather(
            self._get(
                kind,
                f"Bus/EstimatedTimeOfArrival/{path}",
                {"$filter": filter_} if stops else None,
            ),
            self._route_metadata(kind),
            return_exceptions=True,
        )
        if isinstance(rows, BaseException):
            raise rows
        if isinstance(routes, TransportUnavailable) and kind == "city":
            routes = {}
        if isinstance(routes, BaseException):
            raise routes
        route_stops = []
        if kind == "coach":
            route_stops = [
                stop
                for stop in await self._stops_of_route(kind)
                if (
                    stop.get("RouteUID"),
                    stop.get("SubRouteUID"),
                    stop.get("Direction"),
                )
                in routes
                and (not stops or (stop.get("StopName") or {}).get("Zh_tw") in stops)
            ]
        stop_metadata = {
            (stop.get("Direction"), (stop.get("StopName") or {}).get("Zh_tw")): stop
            for stop in route_stops
        }
        result = []
        for row in rows:
            if stops and (row.get("StopName") or {}).get("Zh_tw") not in stops:
                continue
            key = row.get("RouteUID"), row.get("SubRouteUID"), row.get("Direction")
            if kind == "coach" and key not in routes:
                continue
            if route and route != (row.get("RouteName") or {}).get("Zh_tw"):
                continue
            metadata = stop_metadata.get(
                (row.get("Direction"), (row.get("StopName") or {}).get("Zh_tw")),
                {},
            )
            result.append(
                metadata
                | row
                | {"DestinationStopName": row.get("DestinationStopName") or routes.get(key, {})}
            )
        if kind == "coach":
            live_stops = {
                (
                    row.get("Direction"),
                    (row.get("StopName") or {}).get("Zh_tw"),
                )
                for row in result
            }
            for stop in route_stops:
                if (
                    stop.get("Direction"),
                    (stop.get("StopName") or {}).get("Zh_tw"),
                ) in live_stops:
                    continue
                result.append(stop)
        return result

    async def bikes(self) -> tuple[list[dict], list[dict]]:
        cached = self._stations.get(CITY)
        if cached is not None:
            return cached, await self._get("bike_live", f"Bike/Availability/City/{CITY}")
        try:
            async with asyncio.TaskGroup() as tasks:
                stations = tasks.create_task(
                    self._get("bike_stations", f"Bike/Station/City/{CITY}")
                )
                counts = tasks.create_task(self._get("bike_live", f"Bike/Availability/City/{CITY}"))
        except* TransportUnavailable as errors:
            raise TransportUnavailable from errors
        self._stations[CITY] = stations.result()
        return stations.result(), counts.result()
