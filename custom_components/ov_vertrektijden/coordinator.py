"""One coordinator per stop, station or area: its departures, refreshed every minute.

Buses, trams, metros and ferries come from OVapi (NDOV Loket's real-time data),
trains from the NS API (when the integration has a key). Only the transport
modes switched on for the stop are kept.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import DeparturesError, InvalidApiKey, async_fetch, async_fetch_ns, departures, ns_departures
from .const import (
    CONF_API_KEY,
    CONF_ENABLED_MODES,
    CONF_MODES,
    CONF_QUAYS,
    CONF_STATIONS,
    CONF_STOP_NAME,
    CONF_UIC,
    DOMAIN,
    MAX_DEPARTURES,
    SUBENTRY_AREA,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

# Departure times in the real-time data are Dutch local time.
TIME_ZONE = "Europe/Amsterdam"

type OVConfigEntry = ConfigEntry[dict[str, StopCoordinator]]


def stations_of(subentry: ConfigSubentry) -> list[list[Any]]:
    """The railway stations of a stop or area: [UIC code, name, distance in km]."""
    if CONF_STATIONS in subentry.data:
        return subentry.data[CONF_STATIONS]
    if uic := subentry.data.get(CONF_UIC):
        return [[uic, subentry.data.get(CONF_STOP_NAME, subentry.title), 0.0]]
    return []


def enabled_modes(subentry: ConfigSubentry) -> list[str]:
    """The transport modes shown for a stop (all its modes unless some were switched off)."""
    return subentry.data.get(CONF_ENABLED_MODES) or subentry.data.get(CONF_MODES, [])


class StopCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """The departures of one stop, station or area (a config subentry)."""

    def __init__(self, hass: HomeAssistant, entry: OVConfigEntry, subentry: ConfigSubentry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {subentry.title}",
            update_interval=UPDATE_INTERVAL,
        )
        self.subentry = subentry
        self.area = subentry.subentry_type == SUBENTRY_AREA
        self.quays: list[list[Any]] = subentry.data.get(CONF_QUAYS, [])
        self.stations = stations_of(subentry)
        self.modes = enabled_modes(subentry)
        self._session = async_get_clientsession(hass)
        self._partial_errors: list[str] = []

    async def _async_update_data(self) -> list[dict[str, Any]]:
        tz = await dt_util.async_get_time_zone(TIME_ZONE)
        now = dt_util.now(tz)
        found: list[dict[str, Any]] = []
        errors: list[str] = []
        sources = 0

        # Buses, trams, metros and ferries (and the few trains OVapi has, when NS is not used).
        if self.quays and any(m != "train" for m in self.modes):
            sources += 1
            try:
                data = await async_fetch(self._session, [q[0] for q in self.quays])
            except DeparturesError as err:
                errors.append(f"OVapi: {err}")
            else:
                use_ns = bool(self.stations)
                found += [
                    d for d in departures(data, self.quays, now, tz)
                    if d["type"] in self.modes and not (use_ns and d["type"] == "train")
                ]

        # Trains from NS.
        if self.stations and "train" in self.modes:
            api_key = self.config_entry.options.get(CONF_API_KEY)
            if not api_key:
                errors.append("no NS API key (enter one under Configure)")
                sources += 1
            trains: dict[str, tuple[float, dict[str, Any]]] = {}
            for uic, name, km in self.stations if api_key else []:
                sources += 1
                try:
                    data = await async_fetch_ns(self._session, uic, api_key)
                except InvalidApiKey:
                    errors.append("the NS API refused the key")
                    break
                except DeparturesError as err:
                    errors.append(f"NS: {err}")
                    continue
                for d in ns_departures(data, now):
                    trip = d.pop("trip")
                    if self.area:
                        d["stop"] = name
                    # A train that calls at several stations of an area: keep the nearest.
                    if trip not in trains or km < trains[trip][0]:
                        trains[trip] = (km, d)
            found += [d for _km, d in trains.values()]

        if errors and len(errors) >= sources:
            raise UpdateFailed(f"Could not fetch the departures of {self.subentry.title}: {'; '.join(errors)}")
        # One source failing (the rest still shown): say so once, not every minute.
        if errors != self._partial_errors:
            for error in errors:
                _LOGGER.warning("%s: showing what is available; %s", self.subentry.title, error)
            self._partial_errors = errors
        found.sort(key=lambda d: (d["planned"] if d["cancelled"] else d["expected"], d["line"]))
        return found[:MAX_DEPARTURES]
