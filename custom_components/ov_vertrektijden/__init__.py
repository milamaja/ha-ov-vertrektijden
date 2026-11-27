"""OV Vertrektijden: live public transport departures per stop, from NDOV Loket."""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from aiohttp import web

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import HomeAssistantView
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, STOP_CHECK_DELAY, STOP_CHECK_INTERVAL, SUBENTRY_AREA, SUBENTRY_STATION, SUBENTRY_STOP
from .coordinator import OVConfigEntry, StopCoordinator
from .stopdata import changed, refreshed
from .stops import StopList, StopListError

PLATFORMS: list[Platform] = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_URL = f"/{DOMAIN}/ov-vertrektijden-card.js"
CARD_FILE = Path(__file__).parent / "frontend" / "ov-vertrektijden-card.js"

_LOGGER = logging.getLogger(__name__)


class OVCardView(HomeAssistantView):
    """Serve the dashboard card without long-lived browser caching."""

    url = CARD_URL
    name = f"{DOMAIN}:card"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def get(self, request: web.Request) -> web.Response:
        body = await self._hass.async_add_executor_job(CARD_FILE.read_bytes)
        return web.Response(body=body, content_type="text/javascript", headers={"Cache-Control": "no-cache"})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the departures card and load it in the frontend."""
    body = await hass.async_add_executor_job(CARD_FILE.read_bytes)
    # A new build gets a new URL, so browsers never run a stale copy.
    url = f"{CARD_URL}?v={hashlib.sha1(body).hexdigest()[:10]}"
    hass.http.register_view(OVCardView(hass))
    # Loaded by the start page in up-to-date browsers...
    add_extra_js_url(hass, url)
    # ...and as a dashboard resource, which dashboards fetch live, so clients
    # holding a cached start page (the companion apps) load the card too.
    await _async_ensure_resource(hass, url)
    return True


def _storage_resources(hass: HomeAssistant):
    """The dashboard resource collection, or None in YAML resource mode."""
    data = hass.data.get(LOVELACE_DATA)
    mode = getattr(data, "resource_mode", getattr(data, "mode", None)) if data else None
    if data is None or mode != "storage":
        return None
    return data.resources


async def _async_ensure_resource(hass: HomeAssistant, url: str) -> None:
    resources = _storage_resources(hass)
    if resources is None:
        _LOGGER.debug("Dashboard resources are in YAML mode; add %s yourself", url)
        return
    try:
        await resources.async_get_info()  # loads the collection
        for item in resources.async_items():
            if item.get("url", "").split("?")[0] == CARD_URL:
                if item["url"] != url:
                    await resources.async_update_item(item["id"], {"res_type": "module", "url": url})
                return
        await resources.async_create_item({"res_type": "module", "url": url})
    except Exception as err:  # noqa: BLE001 - the card still loads via the start page
        _LOGGER.warning("Could not register the departures card as a dashboard resource: %s", err)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the dashboard resource together with the integration."""
    resources = _storage_resources(hass)
    if resources is None:
        return
    try:
        await resources.async_get_info()
        for item in resources.async_items():
            if item.get("url", "").split("?")[0] == CARD_URL:
                await resources.async_delete_item(item["id"])
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not remove the departures card resource: %s", err)


async def async_setup_entry(hass: HomeAssistant, entry: OVConfigEntry) -> bool:
    """Start a coordinator for every stop, area and train station."""
    coordinators: dict[str, StopCoordinator] = {}
    for subentry_id, subentry in entry.subentries.items():
        if subentry.subentry_type not in (SUBENTRY_STOP, SUBENTRY_AREA, SUBENTRY_STATION):
            continue
        coordinator = StopCoordinator(hass, entry, subentry)
        # One stop that fails to load must not hold up the others: its sensor
        # starts unavailable and the coordinator keeps trying.
        await coordinator.async_refresh()
        coordinators[subentry_id] = coordinator
    entry.runtime_data = coordinators
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Keep the saved stops up to date with the stop register and the timetable.
    @callback
    def _check(_now=None) -> None:
        entry.async_create_background_task(hass, _async_check_stops(hass, entry), f"{DOMAIN} stop check")

    entry.async_on_unload(async_call_later(hass, STOP_CHECK_DELAY, _check))
    entry.async_on_unload(async_track_time_interval(hass, _check, STOP_CHECK_INTERVAL))
    return True


async def _async_check_stops(hass: HomeAssistant, entry: OVConfigEntry) -> None:
    """Rebuild the stop list when needed and update every saved stop, station and area.

    New platforms, stop codes or kinds of transport are taken over; kinds of transport
    that were switched off stay off, and so do stops unticked in an area.
    """
    stop_list = StopList.get(hass)
    try:
        await stop_list.async_check()
        stops = await stop_list.async_stops()
    except StopListError as err:
        _LOGGER.warning("Could not check the stop list: %s", err)
        return
    lang = "nl" if (hass.config.language or "").lower().startswith("nl") else "en"
    for subentry in list(entry.subentries.values()):
        if subentry.subentry_type not in (SUBENTRY_STOP, SUBENTRY_AREA, SUBENTRY_STATION):
            continue
        new = refreshed(subentry.subentry_type, dict(subentry.data), subentry.unique_id, stops, lang)
        if new is None:
            _LOGGER.warning("%s is no longer in the stop register; keeping its saved data", subentry.title)
        elif changed(subentry.data, new):
            _LOGGER.info("%s: updated from the stop register (platforms, stop codes or transport)", subentry.title)
            hass.config_entries.async_update_subentry(entry, subentry, data=new)


async def _async_reload(hass: HomeAssistant, entry: OVConfigEntry) -> None:
    """A stop or area was added, changed or removed: start again with the current ones.

    Scheduled rather than awaited, so several changes at once lead to one reload.
    """
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: OVConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
