"""Departures: buses, trams, metros and ferries from NDOV Loket's real-time data (KV78Turbo,
per stop from OVapi), and trains from the NS Reisinformatie API."""
from __future__ import annotations

from datetime import datetime, timedelta, tzinfo
from typing import Any

import aiohttp

from .const import MAX_DEPARTURES, NS_DEPARTURES_URL, OVAPI_URL, USER_AGENT

# OVapi's transport types, in the card's words.
TRANSPORT = {"BUS": "bus", "TRAM": "tram", "METRO": "metro", "BOAT": "ferry", "TRAIN": "train"}
# Trip states that come from a vehicle on its way (not only the timetable).
REALTIME = {"DRIVING", "ARRIVED", "OFFROUTE"}


class DeparturesError(Exception):
    """The departures could not be fetched."""


class InvalidApiKey(DeparturesError):
    """The NS API refused the key."""


async def async_fetch(session: aiohttp.ClientSession, codes: list[str]) -> dict[str, Any]:
    """The raw OVapi answer for these timing point codes."""
    url = f"{OVAPI_URL}/tpc/{','.join(codes)}"
    try:
        async with session.get(
            url, headers={"User-Agent": USER_AGENT}, timeout=aiohttp.ClientTimeout(total=30)
        ) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise DeparturesError(str(err) or type(err).__name__) from err
    if not isinstance(data, dict):
        raise DeparturesError("unexpected answer from OVapi")
    return data


def _time(value: str | None, tz: tzinfo) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=tz)
    except ValueError:
        return None


def departures(data: dict[str, Any], quays: list[list[Any]], now: datetime, tz: tzinfo) -> list[dict[str, Any]]:
    """The coming departures, soonest first, with platform, delay and cancellations.

    quays: [timing point code, platform] pairs for one stop, or for an area
    [timing point code, platform, stop name, distance in km] for all its stops.
    A pass names the stop it calls at (UserStopCode); that decides the platform
    (and the stop), else the code asked for. In an area a bus that calls at
    several of its stops is listed once, at the stop nearest the area's centre.
    """
    info = {q[0]: q for q in quays}
    area = any(len(q) > 2 for q in quays)
    seen: set[tuple[Any, ...]] = set()
    # Per departure: (time, rank, trip, departure); rank = (distance, time).
    found: list[tuple[datetime, tuple[float, datetime], tuple[Any, ...], dict[str, Any]]] = []
    for tpc, stop in data.items():
        if not isinstance(stop, dict):
            continue
        for key, p in (stop.get("Passes") or {}).items():
            # The key names the trip (the same at every stop); a pass is a trip at a stop.
            if not isinstance(p, dict) or (call := (key, p.get("UserStopCode"), p.get("UserStopOrderNumber"))) in seen:
                continue
            seen.add(call)
            # Trips that end here do not leave from this stop.
            if p.get("JourneyStopType") == "LAST":
                continue
            status = p.get("TripStopStatus") or ""
            if status == "PASSED":
                continue
            planned = _time(p.get("TargetDepartureTime") or p.get("TargetArrivalTime"), tz)
            expected = _time(p.get("ExpectedDepartureTime") or p.get("ExpectedArrivalTime"), tz) or planned
            if planned is None or expected is None:
                continue
            cancelled = status == "CANCEL"
            when = planned if cancelled else expected
            # A bus at the stop may still be waiting; others are gone a minute after their time.
            grace = timedelta(minutes=5) if status == "ARRIVED" else timedelta(minutes=1)
            if when < now - grace:
                continue
            quay = info.get(str(p.get("UserStopCode") or "")) or info.get(tpc) or [tpc, ""]
            departure = {
                "line": str(p.get("LinePublicNumber") or p.get("LinePlanningNumber") or ""),
                "destination": p.get("DestinationName50") or "",
                "type": TRANSPORT.get(str(p.get("TransportType") or "").upper(), "bus"),
                "operator": p.get("OperatorCode") or "",
                "planned": planned.isoformat(),
                "expected": expected.isoformat(),
                "delay": round((expected - planned).total_seconds() / 60),
                "cancelled": cancelled,
                "realtime": status in REALTIME,
                "platform": quay[1] or None,
            }
            if area:
                departure["stop"] = quay[2] if len(quay) > 2 else ""
            trip = (key,) if area else call
            found.append((when, (quay[3] if len(quay) > 3 else 99.0, when), trip, departure))
    if area:
        # A bus that calls at several stops of the area: keep the nearest stop.
        best: dict[tuple[Any, ...], tuple[float, datetime]] = {}
        for _when, rank, trip, _d in found:
            if trip not in best or rank < best[trip]:
                best[trip] = rank
        found = [f for f in found if best[f[2]] == f[1]]
    found.sort(key=lambda f: (f[0], f[3]["line"]))
    return [f[3] for f in found[:MAX_DEPARTURES]]


NS_TIME = "%Y-%m-%dT%H:%M:%S%z"


async def async_fetch_ns(session: aiohttp.ClientSession, uic: str, api_key: str) -> dict[str, Any]:
    """The NS departures of a station (by UIC code)."""
    try:
        async with session.get(
            NS_DEPARTURES_URL,
            params={"uicCode": uic, "maxJourneys": "40"},
            headers={"Ocp-Apim-Subscription-Key": api_key, "User-Agent": USER_AGENT},
            timeout=aiohttp.ClientTimeout(total=30),
        ) as resp:
            if resp.status in (401, 403):
                raise InvalidApiKey("the NS API refused the key")
            resp.raise_for_status()
            data = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise DeparturesError(str(err) or type(err).__name__) from err
    if not isinstance(data, dict):
        raise DeparturesError("unexpected answer from the NS API")
    return data


def _ns_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, NS_TIME)
    except ValueError:
        return None


def ns_departures(data: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """The coming train departures in the same shape as the other departures.

    line = the train's line number (IC36, S66, ...; NS shows it first since the
    timetable of 13 December 2026), or the train type (IC, SPR, ...) for a train
    without one; category = the train type; platform = the track (the changed one
    when it changed, with platform_changed set).
    """
    result: list[tuple[datetime, dict[str, Any]]] = []
    for d in (data.get("payload") or {}).get("departures") or []:
        if not isinstance(d, dict):
            continue
        planned = _ns_time(d.get("plannedDateTime"))
        if planned is None:
            continue
        actual = _ns_time(d.get("actualDateTime"))
        expected = actual or planned
        cancelled = bool(d.get("cancelled"))
        when = planned if cancelled else expected
        if when < now - timedelta(minutes=1):
            continue
        product = d.get("product") or {}
        planned_track = d.get("plannedTrack") or ""
        track = d.get("actualTrack") or planned_track
        category = d.get("trainCategory") or product.get("categoryCode") or ""
        result.append((when, {
            "line": product.get("lineNumber") or category,
            "category": category,
            "destination": d.get("direction") or "",
            "type": "train",
            "operator": product.get("operatorName") or product.get("operatorCode") or "",
            "planned": planned.isoformat(),
            "expected": expected.isoformat(),
            "delay": round((expected - planned).total_seconds() / 60),
            "cancelled": cancelled,
            "realtime": actual is not None,
            "platform": track or None,
            "platform_changed": bool(planned_track and track != planned_track),
            # The train number and day: the same train at another station.
            "trip": f"{product.get('number') or d.get('name') or ''}_{planned.date()}",
        }))
    result.sort(key=lambda r: r[0])
    return [d for _when, d in result[:MAX_DEPARTURES]]
