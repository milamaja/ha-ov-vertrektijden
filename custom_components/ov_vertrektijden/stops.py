"""The stop list: every stop and station with departures, from NDOV Loket's Central Stop Register (CHB).

The CHB export (about 14 MB, gzipped XML) holds every stop place with its quays:
names, town, coordinates (RD) and the platform letter (stopsidecode) where a stop
has platforms. The real-time data names a quay by a timing point code: the quay's
number, or an operator's own stop code, which the CHB's passenger stop assignment
export links to the quay. Only codes that OVapi serves are kept.

Entries in the list:
- stops: stop places with the same name in the same town that lie close together
  (such as the separate bus platforms of one station) count as one stop;
- stations: a railway station (UIC code, for the NS departures) together with the
  bus, tram and metro stops that the CHB puts in the same place, and the stops
  named after the station that it puts in no place (such as "Haarlem Station
  Achterzijde" behind the station).

The list is built only while a stop is being added, and kept for a week.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
import gzip
import hashlib
import io
import logging
import math
import re
import unicodedata
import xml.etree.ElementTree as ET
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CHB_INDEX_URL, DOMAIN, MODES_ORDER, OVAPI_URL, STOP_LIST_MAX_AGE, USER_AGENT

_LOGGER = logging.getLogger(__name__)

NS = "{http://bison.connekt.nl/tmi8/chb/msg}"
STORAGE_VERSION = 1
# Stop places of one stop may lie this far apart (a station's bus platforms).
MERGE_DISTANCE_KM = 0.5
# A stop named "Station ..." in no CHB place belongs to a railway station this close by.
STATION_STOP_DISTANCE_KM = 0.25

# One entry in the list: [key, name, town, latitude, longitude, modes, quays, UIC code], where
# quays is a list of [timing point code, platform] (platform "" when there is none) and the
# UIC code is "" for a stop without trains.
KEY, NAME, TOWN, LAT, LON, MODES, QUAYS, UIC = range(8)
# Bumped when the stored list changes shape; an older list is rebuilt.
LIST_FORMAT = 4
# The CHB's transport modes in our words.
CHB_MODES = {"rail": "train"}


class StopListError(Exception):
    """The stop list could not be loaded."""


def rd_to_wgs84(x: float, y: float) -> tuple[float, float]:
    """Dutch RD coordinates to latitude and longitude (approximation, about 1 m)."""
    dx, dy = (x - 155000) * 1e-5, (y - 463000) * 1e-5
    k = (
        (0, 1, 3235.65389), (2, 0, -32.58297), (0, 2, -0.24750), (2, 1, -0.84978),
        (0, 3, -0.06550), (2, 2, -0.01709), (1, 0, -0.00738), (4, 0, 0.00530),
        (2, 3, -0.00039), (4, 1, 0.00033), (1, 1, -0.00012),
    )
    l = (
        (1, 0, 5260.52916), (1, 1, 105.94684), (1, 2, 2.45656), (3, 0, -0.81885),
        (1, 3, 0.05594), (3, 1, -0.05607), (0, 1, 0.01199), (3, 2, -0.00256),
        (1, 4, 0.00128), (0, 2, 0.00022), (2, 0, -0.00022), (5, 0, 0.00026),
    )
    lat = 52.15517440 + sum(c * dx**p * dy**q for p, q, c in k) / 3600
    lon = 5.38720621 + sum(c * dx**p * dy**q for p, q, c in l) / 3600
    return lat, lon


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def _norm(text: str) -> str:
    """Lower case, without accents and punctuation, for searching."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def ordered_modes(modes: set[str] | list[str]) -> list[str]:
    """Transport modes in a fixed order: train, bus, tram, metro, ferry."""
    return sorted(set(modes), key=lambda m: MODES_ORDER.index(m) if m in MODES_ORDER else len(MODES_ORDER))


def parse_assignments(psa_gz: bytes) -> dict[str, set[str]]:
    """Quay number -> the operators' own stop codes for it (passenger stop assignment export)."""
    result: dict[str, set[str]] = {}
    for _event, el in ET.iterparse(gzip.GzipFile(fileobj=io.BytesIO(psa_gz)), events=("end",)):
        if el.tag != "quay":
            continue
        number = (el.findtext("quaycode") or "").rpartition(":")[2]
        codes = {u.findtext("userstopcode") or "" for u in el.iter("userstopcodedata")} - {""}
        if number:
            result[number] = codes
        el.clear()
    return result


def _location(el: ET.Element | None) -> tuple[float, float] | None:
    if el is None:
        return None
    try:
        return rd_to_wgs84(float(el.findtext(NS + "rd-x") or ""), float(el.findtext(NS + "rd-y") or ""))
    except ValueError:
        return None


def build_stop_list(chb_gz: bytes, psa_gz: bytes, served: set[str]) -> list[list[Any]]:
    """Parse the CHB exports into the stop list (runs in the executor, ~30 s)."""
    assignments = parse_assignments(psa_gz)
    places: list[dict[str, Any]] = []
    rails: list[dict[str, Any]] = []
    for _event, el in ET.iterparse(gzip.GzipFile(fileobj=io.BytesIO(chb_gz)), events=("end",)):
        if el.tag != NS + "stopplace":
            continue
        name_el = el.find(NS + "stopplacename")
        name = (name_el.findtext(NS + "publicname") if name_el is not None else None) or ""
        town = (name_el.findtext(NS + "town") if name_el is not None else None) or ""
        common = {"code": el.findtext(NS + "stopplacecode") or "", "place": el.get("placecode") or "", "name": name, "town": town}
        if el.findtext(NS + "stopplacetype") == "railStation":
            uic = el.findtext(NS + "uiccode") or ""
            status = el.findtext(f"{NS}stopplacestatusdata/{NS}stopplacestatus")
            if name and uic.startswith("84") and status != "expired" and (loc := _location(el.find(NS + "stopplacelocation"))):
                rails.append({**common, "uic": uic, "lat": loc[0], "lon": loc[1]})
            el.clear()
            continue
        quays: list[list[str]] = []
        modes: set[str] = set()
        points = []
        for quay in el.iter(NS + "quay"):
            number = (quay.findtext(NS + "quaycode") or "").rpartition(":")[2]
            codes = sorted(({number} | assignments.get(number, set())) & served)
            if not codes:
                continue
            side = quay.findtext(f".//{NS}stopsidecode") or ""
            quays.extend([code, side] for code in codes)
            modes.update(CHB_MODES.get(m.text, m.text) for m in quay.iter(NS + "transportmode") if m.text)
            if loc := _location(quay.find(NS + "quaylocationdata")):
                points.append(loc)
        if quays and points and name:
            places.append({
                **common,
                "lat": sum(p[0] for p in points) / len(points),
                "lon": sum(p[1] for p in points) / len(points),
                "modes": modes,
                "quays": quays,
            })
        el.clear()

    entries: list[list[Any]] = []
    # Stops: same name and town, one stop per cluster of places close together.
    by_name: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for place in places:
        by_name.setdefault((_norm(place["town"]), _norm(place["name"])), []).append(place)
    for group in by_name.values():
        clusters: list[list[dict[str, Any]]] = []
        for place in group:
            for cluster in clusters:
                if distance_km(cluster[0]["lat"], cluster[0]["lon"], place["lat"], place["lon"]) <= MERGE_DISTANCE_KM:
                    cluster.append(place)
                    break
            else:
                clusters.append([place])
        for cluster in clusters:
            first = min(cluster, key=lambda p: p["code"])
            entries.append(_entry(
                first["code"], first["name"], first["town"],
                sum(p["lat"] for p in cluster) / len(cluster), sum(p["lon"] for p in cluster) / len(cluster),
                {m for p in cluster for m in p["modes"]}, [q for p in cluster for q in p["quays"]], "",
            ))
    # Stations: a railway station with the stops in its place, and the stops named
    # "Station ..." in no place close by in the same town.
    by_place: dict[str, list[dict[str, Any]]] = {}
    unplaced: list[dict[str, Any]] = []
    for place in places:
        if place["place"]:
            by_place.setdefault(place["place"], []).append(place)
        elif "station" in _norm(place["name"]).split():
            unplaced.append(place)
    for rail in rails:
        members = list(by_place.get(rail["place"], [])) if rail["place"] else []
        members += [
            p for p in unplaced
            if _norm(p["town"]) == _norm(rail["town"])
            and distance_km(rail["lat"], rail["lon"], p["lat"], p["lon"]) <= STATION_STOP_DISTANCE_KM
        ]
        entries.append(_entry(
            rail["place"] or rail["code"], rail["name"], rail["town"], rail["lat"], rail["lon"],
            {"train"} | {m for p in members for m in p["modes"]}, [q for p in members for q in p["quays"]], rail["uic"],
        ))
    entries.sort(key=lambda s: (s[TOWN], s[NAME]))
    return entries


def _entry(key, name, town, lat, lon, modes, quays, uic) -> list[Any]:
    unique = sorted({tuple(q) for q in quays}, key=lambda q: (natural_key(q[1]), q[0]))
    return [key, name, town, round(lat, 6), round(lon, 6), ordered_modes(modes), [list(q) for q in unique], uic]


def stop_title(stop: list[Any]) -> str:
    """For example "Utrecht, CS Jaarbeurszijde"."""
    name, town = stop[NAME], stop[TOWN]
    if not town or _norm(name).startswith(_norm(town)):
        return name
    return f"{town}, {name}"


def platforms(stop: list[Any]) -> list[str]:
    """The platform letters of a stop, in a natural order (C2 before C10)."""
    sides = {q[1] for q in stop[QUAYS] if q[1]}
    return sorted(sides, key=natural_key)


def natural_key(text: str) -> list[tuple[int, int | str]]:
    """Sort key that puts C2 before C10."""
    return [(0, int(p)) if p.isdigit() else (1, p) for p in re.findall(r"\d+|\D+", text)]


# Words people type for what the register calls otherwise (normalised).
ALIASES = {"cs": "centraal station", "s hertogenbosch": "den bosch", "s gravenhage": "den haag"}


def _haystack(stop: list[Any]) -> str:
    text = f"{_norm(stop[TOWN])} {_norm(stop[NAME])}"
    if stop[UIC]:
        text += " station"
    for short, long in ALIASES.items():
        if re.search(rf"(^| ){short}( |$)", text):
            text += f" {long}"
    return text


def search(stops: list[list[Any]], query: str, latitude: float, longitude: float, limit: int) -> list[list[Any]]:
    """Stops whose town and name hold every word of the query, best and nearest first."""
    words = _norm(query).split()
    found = []
    for stop in stops:
        haystack = _haystack(stop)
        if all(w in haystack for w in words):
            starts = sum(1 for w in words if re.search(rf"(^| ){re.escape(w)}", haystack))
            found.append((-starts, distance_km(latitude, longitude, stop[LAT], stop[LON]), stop))
    found.sort(key=lambda f: (f[0], f[1]))
    return [stop for *_rank, stop in found[:limit]]


def nearby(stops: list[list[Any]], latitude: float, longitude: float, radius_km: float, limit: int) -> list[list[Any]]:
    """The stops nearest to a point, within the radius."""
    near = [(distance_km(latitude, longitude, s[LAT], s[LON]), s) for s in stops]
    near = sorted((d, s) for d, s in near if d <= radius_km)
    return [s for _d, s in near[:limit]]


class StopList:
    """Loads, builds and keeps the stop list (one per Home Assistant)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.stops")
        self._data: dict[str, Any] | None = None
        self._lock = asyncio.Lock()

    @classmethod
    def get(cls, hass: HomeAssistant) -> StopList:
        key = f"{DOMAIN}_stop_list"
        if key not in hass.data:
            hass.data[key] = cls(hass)
        return hass.data[key]

    def _fresh(self) -> bool:
        if not self._data or self._data.get("format") != LIST_FORMAT:
            return False
        built = dt_util.parse_datetime(self._data.get("built", ""))
        return built is not None and dt_util.utcnow() - built < STOP_LIST_MAX_AGE

    async def async_is_fresh(self) -> bool:
        """Whether the stop list can be used without building it first."""
        if self._data is None:
            self._data = await self._store.async_load() or {}
        return self._fresh()

    async def async_stops(self) -> list[list[Any]]:
        """The stop list, built first when it is missing or older than a week."""
        async with self._lock:
            if not await self.async_is_fresh():
                try:
                    self._data = await self._async_build()
                except (aiohttp.ClientError, TimeoutError, ValueError, ET.ParseError, OSError) as err:
                    if self._data and self._data.get("stops"):
                        _LOGGER.warning("Could not update the stop list, using the old one: %s", err)
                    else:
                        raise StopListError(str(err)) from err
                else:
                    await self._store.async_save(self._data)
            return self._data["stops"]

    async def async_check(self) -> bool:
        """The daily check: rebuild when the list is a week old or OVapi's stop codes changed.

        Returns whether the list was rebuilt.
        """
        async with self._lock:
            await self.async_is_fresh()
            if self._fresh():
                try:
                    served = await self._async_served()
                except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                    raise StopListError(str(err)) from err
                if _digest(served) == self._data.get("served"):
                    return False
                _LOGGER.info("The stop codes of OVapi changed (a new timetable?): rebuilding the stop list")
            try:
                self._data = await self._async_build()
            except (aiohttp.ClientError, TimeoutError, ValueError, ET.ParseError, OSError) as err:
                raise StopListError(str(err)) from err
            await self._store.async_save(self._data)
            return True

    async def async_stations(self) -> list[list[Any]]:
        """The entries with trains (railway stations, with the stops in their place)."""
        return [s for s in await self.async_stops() if s[UIC]]

    async def async_find(self, key: str) -> list[Any] | None:
        """One entry by its key, or a station by its UIC code (key "train:<uic>")."""
        stops = await self.async_stops()
        if key.startswith("train:"):
            return next((s for s in stops if s[UIC] == key[6:]), None)
        return next((s for s in stops if s[KEY] == key), None)

    async def _async_build(self) -> dict[str, Any]:
        session = async_get_clientsession(self.hass)
        headers = {"User-Agent": USER_AGENT}
        # A stalled download fails within half a minute instead of holding up the flow.
        timeout = aiohttp.ClientTimeout(total=180, sock_connect=20, sock_read=30)
        async with session.get(CHB_INDEX_URL, headers=headers, timeout=timeout) as resp:
            resp.raise_for_status()
            listing = await resp.text()
        exports = sorted(set(re.findall(r"(?<![A-Za-z])ExportCHB_\d{4}-\d{2}-\d{2}\.xml\.gz", listing)))
        assignments = sorted(set(re.findall(r"PassengerStopAssignmentExportCHB_\d{4}-\d{2}-\d{2}\.xml\.gz", listing)))
        if not exports or not assignments:
            raise ValueError("no CHB export found on NDOV Loket")
        async with session.get(CHB_INDEX_URL + exports[-1], headers=headers, timeout=timeout) as resp:
            resp.raise_for_status()
            chb = await resp.read()
        async with session.get(CHB_INDEX_URL + assignments[-1], headers=headers, timeout=timeout) as resp:
            resp.raise_for_status()
            psa = await resp.read()
        served = await self._async_served()
        started = datetime.now()
        stops = await self.hass.async_add_executor_job(build_stop_list, chb, psa, served)
        _LOGGER.info(
            "Stop list built from %s: %d stops and stations (%d with trains) in %.0f s",
            exports[-1], len(stops), sum(1 for s in stops if s[UIC]), (datetime.now() - started).total_seconds(),
        )
        return {
            "format": LIST_FORMAT,
            "built": dt_util.utcnow().isoformat(),
            "source": exports[-1],
            "served": _digest(served),
            "stops": stops,
        }

    async def _async_served(self) -> set[str]:
        """The stop codes OVapi has live data for (about 0.5 MB)."""
        session = async_get_clientsession(self.hass)
        async with session.get(
            f"{OVAPI_URL}/tpc/",
            headers={"User-Agent": USER_AGENT},
            timeout=aiohttp.ClientTimeout(total=120, sock_connect=20, sock_read=30),
        ) as resp:
            resp.raise_for_status()
            data = await resp.json(content_type=None)
        if not isinstance(data, dict) or not data:
            raise ValueError("OVapi returned no stop codes")
        return set(data)


def _digest(codes: set[str]) -> str:
    return hashlib.sha1(",".join(sorted(codes)).encode()).hexdigest()
