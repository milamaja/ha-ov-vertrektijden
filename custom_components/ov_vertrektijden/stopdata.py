"""The saved data of a stop, station or area, made from the stop list.

Used when one is added, when it is changed, and by the daily check that keeps the
saved stops up to date with the stop register (new platforms, new stop codes, a new
timetable).
"""
from __future__ import annotations

from typing import Any

from .const import (
    CONF_ENABLED_MODES,
    CONF_EXCLUDED,
    CONF_MODES,
    CONF_NAME,
    CONF_QUAYS,
    CONF_RADIUS,
    CONF_STATIONS,
    CONF_STOP_KEYS,
    CONF_STOP_NAME,
    CONF_STOPS,
    CONF_TOWN,
    CONF_UIC,
    MAX_AREA_STOPS,
    SUBENTRY_AREA,
)
from .stops import KEY, LAT, LON, MODES, NAME, QUAYS, TOWN, UIC, distance_km, nearby, ordered_modes, stop_title


def entry_title(stop: list[Any], lang: str) -> str:
    """A station: "Station Utrecht Centraal" in Dutch, "Utrecht Centraal station" in English; a stop: "Utrecht, CS Jaarbeurszijde"."""
    if stop[UIC]:
        return f"Station {stop[NAME]}" if lang == "nl" else f"{stop[NAME]} station"
    return stop_title(stop)


def stop_data(stop: list[Any], lang: str) -> dict[str, Any]:
    return {
        CONF_STOP_NAME: entry_title(stop, lang) if stop[UIC] else stop[NAME],
        CONF_TOWN: stop[TOWN],
        CONF_MODES: list(stop[MODES]),
        CONF_ENABLED_MODES: list(stop[MODES]),
        CONF_QUAYS: [list(q) for q in stop[QUAYS]],
        CONF_UIC: stop[UIC],
        "key": stop[KEY],
        "latitude": stop[LAT],
        "longitude": stop[LON],
    }


def area_data(area: dict[str, Any], stops: list[list[Any]], excluded: list[str], lang: str) -> dict[str, Any]:
    """An area with its stops; every quay carries its stop's name and distance."""
    lat, lon = area["latitude"], area["longitude"]
    quays: dict[str, list[Any]] = {}
    stations = []
    for stop in stops:
        km = round(distance_km(lat, lon, stop[LAT], stop[LON]), 3)
        name = entry_title(stop, lang) if stop[UIC] else stop[NAME]
        if stop[UIC]:
            stations.append([stop[UIC], name, km])
        for code, side in stop[QUAYS]:
            # A quay can be in a stop and in its station: keep the nearest.
            if code not in quays or km < quays[code][3]:
                quays[code] = [code, side, name, km]
    return {
        CONF_STOP_NAME: area[CONF_NAME],
        "latitude": lat,
        "longitude": lon,
        CONF_RADIUS: area[CONF_RADIUS],
        CONF_MODES: ordered_modes({m for stop in stops for m in stop[MODES]}),
        CONF_STOPS: [entry_title(stop, lang) for stop in stops],
        CONF_STOP_KEYS: [stop[KEY] for stop in stops],
        CONF_EXCLUDED: list(excluded),
        CONF_STATIONS: stations,
        CONF_QUAYS: list(quays.values()),
    }


def keep_choices(new: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    """Keep the kinds of transport that were switched off; new kinds start switched on."""
    previous = old.get(CONF_ENABLED_MODES)
    if previous:
        old_modes = old.get(CONF_MODES, [])
        new[CONF_ENABLED_MODES] = [m for m in new[CONF_MODES] if m in previous or m not in old_modes] or new[CONF_MODES]
    return new


def refreshed(kind: str, data: dict[str, Any], unique_id: str | None, stops: list[list[Any]], lang: str) -> dict[str, Any] | None:
    """The data of a saved stop, station or area made again from the current stop list.

    None when it is not in the stop list any more (the saved data is then kept).
    """
    if kind == SUBENTRY_AREA:
        area = {
            CONF_NAME: data.get(CONF_STOP_NAME, ""),
            "latitude": data["latitude"],
            "longitude": data["longitude"],
            CONF_RADIUS: data[CONF_RADIUS],
        }
        excluded = set(data.get(CONF_EXCLUDED, []))
        found = nearby(stops, area["latitude"], area["longitude"], area[CONF_RADIUS] / 1000, MAX_AREA_STOPS)
        chosen = [s for s in found if s[KEY] not in excluded]
        if not chosen:
            return None
        return keep_choices(area_data(area, chosen, sorted(excluded), lang), data)
    key = data.get("key") or unique_id or ""
    if key.startswith("train:"):
        stop = next((s for s in stops if s[UIC] == key[6:]), None)
    else:
        stop = next((s for s in stops if s[KEY] == key), None)
    if stop is None:
        return None
    new = stop_data(stop, lang)
    # Keep the name it was saved with.
    new[CONF_STOP_NAME] = data.get(CONF_STOP_NAME, new[CONF_STOP_NAME])
    return keep_choices(new, data)


def changed(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """Whether the refresh changes what the stop shows."""
    fields = (CONF_QUAYS, CONF_UIC, CONF_STATIONS, CONF_MODES, CONF_ENABLED_MODES, "key", CONF_STOP_KEYS)
    return any(old.get(f) != new.get(f) for f in fields)
