"""Config flow: add a stop or station (found by name or near home), or an area (all stops around a location).

The first setup adds the first one; more are added as subentries. Every stop shows
all its kinds of transport unless some are switched off. Trains need an NS API key,
asked for the first time a stop with trains is added.
"""
from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    LocationSelector,
    LocationSelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import DeparturesError, InvalidApiKey, async_fetch_ns
from .const import (
    CONF_API_KEY,
    CONF_ENABLED_MODES,
    CONF_EXCLUDED,
    CONF_LOCATION,
    CONF_MODES,
    CONF_NAME,
    CONF_RADIUS,
    CONF_SEARCH,
    CONF_STATIONS,
    CONF_STOP,
    CONF_STOP_NAME,
    CONF_STOPS,
    CONF_UIC,
    DEFAULT_AREA_RADIUS_M,
    DOMAIN,
    MAX_AREA_STOPS,
    NAME,
    NEARBY_RADIUS_KM,
    NS_TEST_UIC,
    SEARCH_RESULTS,
    SUBENTRY_AREA,
    SUBENTRY_STATION,
    SUBENTRY_STOP,
)
from .stopdata import area_data, entry_title, refreshed, stop_data
from .stops import (
    KEY,
    LAT,
    LON,
    MODES,
    UIC,
    StopList,
    StopListError,
    distance_km,
    nearby,
    ordered_modes,
    platforms,
    search,
)

MODE_WORDS = {
    "en": {"train": "train", "bus": "bus", "tram": "tram", "metro": "metro", "ferry": "ferry"},
    "nl": {"train": "trein", "bus": "bus", "tram": "tram", "metro": "metro", "ferry": "veerboot"},
}
PLATFORM_WORDS = {"en": ("platform", "platforms"), "nl": ("perron", "perrons")}

SEARCH_SCHEMA = vol.Schema({vol.Optional(CONF_SEARCH): TextSelector()})
KEY_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
# Where the free NS API key comes from (translations may not hold URLs themselves).
PORTAL = {"portal_url": "https://apiportal.ns.nl"}
# Without a search, a train station is looked for within this distance of home.
NEARBY_STATIONS_KM = 15.0


def _modes_selector(modes: list[str]) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(options=modes, multiple=True, mode=SelectSelectorMode.LIST, translation_key="mode")
    )


async def _async_check_key(flow, api_key: str, uic: str) -> str | None:
    """Fetch the departures of a station with the key; return an error key or None."""
    try:
        await async_fetch_ns(async_get_clientsession(flow.hass), uic, api_key)
    except InvalidApiKey:
        return "invalid_api_key"
    except DeparturesError:
        return "cannot_connect"
    return None


class _Steps:
    """The steps to add a stop, station or area, shared by the first setup and the subentries."""

    _query = ""
    _trains_only = False
    _area: dict[str, Any] | None = None
    _results: dict[str, list[Any]]
    _after_load = "pick"
    _load_task: asyncio.Task[bool] | None = None
    _api_key: str | None = None
    # The stop, station or area being added: kind, title, data, unique id.
    _pending: tuple[str, str, dict[str, Any], str | None] | None = None

    # A stop or station ---------------------------------------------------------

    async def async_step_stop(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            self._query = (user_input.get(CONF_SEARCH) or "").strip()
            self._after_load = "pick"
            return await self.async_step_load()
        return self.async_show_form(
            step_id="stop",
            data_schema=self.add_suggested_values_to_schema(SEARCH_SCHEMA, {CONF_SEARCH: self._query}),
        )

    async def async_step_station(self, user_input: dict[str, Any] | None = None):
        """Like a stop, but only stations with trains are listed."""
        self._trains_only = True
        if user_input is not None:
            self._query = (user_input.get(CONF_SEARCH) or "").strip()
            self._after_load = "pick"
            return await self.async_step_load()
        return self.async_show_form(
            step_id="station",
            data_schema=self.add_suggested_values_to_schema(SEARCH_SCHEMA, {CONF_SEARCH: self._query}),
        )

    async def async_step_pick(self, user_input: dict[str, Any] | None = None):
        if user_input is not None and (stop := getattr(self, "_results", {}).get(user_input[CONF_STOP])):
            return await self._async_offer(SUBENTRY_STATION if self._trains_only else SUBENTRY_STOP, stop)
        try:
            stops = await StopList.get(self.hass).async_stops()
        except StopListError:
            return self.async_abort(reason="cannot_connect")
        lat, lon = self.hass.config.latitude, self.hass.config.longitude
        if self._trains_only:
            stops = [s for s in stops if s[UIC]]
        if self._query:
            found = search(stops, self._query, lat, lon, SEARCH_RESULTS)
        else:
            radius = NEARBY_STATIONS_KM if self._trains_only else NEARBY_RADIUS_KM
            found = nearby(stops, lat, lon, radius, SEARCH_RESULTS)
        if not found:
            return self.async_show_form(
                step_id="station" if self._trains_only else "stop",
                data_schema=self.add_suggested_values_to_schema(SEARCH_SCHEMA, {CONF_SEARCH: self._query}),
                errors={"base": "no_station" if self._trains_only else "no_results" if self._query else "nothing_nearby"},
            )
        self._results = {stop[KEY]: stop for stop in found}
        options = [SelectOptionDict(value=stop[KEY], label=self._label(stop, lat, lon)) for stop in found]
        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema(
                {vol.Required(CONF_STOP): SelectSelector(SelectSelectorConfig(options=options, mode=SelectSelectorMode.LIST))}
            ),
        )

    async def _async_offer(self, kind: str, stop: list[Any]):
        """A stop was chosen: ask which kinds of transport when it has more than one."""
        unique_id = f"train:{stop[UIC]}" if kind == SUBENTRY_STATION else stop[KEY]
        self._pending = (kind, self._title(stop), self._stop_data(stop), unique_id)
        if len(stop[MODES]) > 1:
            return await self.async_step_modes()
        return await self.async_step_api_key()

    async def async_step_modes(self, user_input: dict[str, Any] | None = None):
        assert self._pending
        kind, title, data, unique_id = self._pending
        if user_input is not None:
            chosen = ordered_modes(user_input.get(CONF_ENABLED_MODES) or [])
            if chosen:
                data[CONF_ENABLED_MODES] = chosen
                return await self.async_step_api_key()
        schema = vol.Schema(
            {vol.Required(CONF_ENABLED_MODES, default=data.get(CONF_ENABLED_MODES) or data[CONF_MODES]): _modes_selector(data[CONF_MODES])}
        )
        return self.async_show_form(
            step_id="modes",
            data_schema=schema,
            errors={"base": "no_modes_chosen"} if user_input is not None else None,
            description_placeholders={"name": title},
        )

    # The NS key ------------------------------------------------------------------

    def _saved_api_key(self) -> str | None:
        """The NS key the integration already has (none during the first setup)."""
        return None

    def _needs_key(self, data: dict[str, Any]) -> bool:
        has_trains = bool(data.get(CONF_UIC) or data.get(CONF_STATIONS))
        modes = data.get(CONF_ENABLED_MODES) or data.get(CONF_MODES, [])
        return has_trains and "train" in modes and not (self._api_key or self._saved_api_key())

    async def async_step_api_key(self, user_input: dict[str, Any] | None = None):
        """Trains need an NS key; without one, the stop shows its other transport."""
        assert self._pending
        kind, title, data, unique_id = self._pending
        if not self._needs_key(data):
            return await self._async_add(kind, title, data, unique_id)
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = (user_input.get(CONF_API_KEY) or "").strip()
            if not api_key:
                remaining = [m for m in (data.get(CONF_ENABLED_MODES) or data[CONF_MODES]) if m != "train"]
                if not remaining:
                    errors["base"] = "key_required"
                else:
                    data[CONF_ENABLED_MODES] = remaining
                    return await self._async_add(kind, title, data, unique_id)
            else:
                uic = data.get(CONF_UIC) or data[CONF_STATIONS][0][0]
                if not (error := await _async_check_key(self, api_key, uic)):
                    self._api_key = api_key
                    return await self._async_add(kind, title, data, unique_id)
                errors["base"] = error
        return self.async_show_form(
            step_id="api_key",
            data_schema=vol.Schema({vol.Optional(CONF_API_KEY): KEY_SELECTOR}),
            errors=errors,
            description_placeholders={**PORTAL, "name": title},
        )

    # An area ---------------------------------------------------------------------

    def _area_schema(self) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME): TextSelector(),
                vol.Required(CONF_LOCATION): LocationSelector(LocationSelectorConfig(radius=True, icon="mdi:bus-clock")),
            }
        )

    def _area_defaults(self) -> dict[str, Any]:
        """Home and 1 km for a new area."""
        return {
            CONF_NAME: self.hass.config.location_name,
            CONF_LOCATION: {
                "latitude": self.hass.config.latitude,
                "longitude": self.hass.config.longitude,
                "radius": DEFAULT_AREA_RADIUS_M,
            },
        }

    async def async_step_area(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            location = user_input[CONF_LOCATION]
            self._area = {
                CONF_NAME: user_input[CONF_NAME].strip() or self.hass.config.location_name,
                "latitude": location["latitude"],
                "longitude": location["longitude"],
                CONF_RADIUS: int(location.get("radius") or DEFAULT_AREA_RADIUS_M),
            }
            self._after_load = "area_stops"
            return await self.async_step_load()
        return self.async_show_form(
            step_id="area", data_schema=self.add_suggested_values_to_schema(self._area_schema(), self._area_defaults())
        )

    async def async_step_area_stops(self, user_input: dict[str, Any] | None = None):
        """Confirm the stops in the area and the kinds of transport (all ticked)."""
        area = self._area or {}
        try:
            stops = await StopList.get(self.hass).async_stops()
        except StopListError:
            return self.async_abort(reason="cannot_connect")
        lat, lon, radius_km = area["latitude"], area["longitude"], area[CONF_RADIUS] / 1000
        found = nearby(stops, lat, lon, radius_km, MAX_AREA_STOPS)
        if not found:
            return self.async_show_form(
                step_id="area",
                data_schema=self.add_suggested_values_to_schema(
                    self._area_schema(),
                    {CONF_NAME: area[CONF_NAME], CONF_LOCATION: {"latitude": lat, "longitude": lon, "radius": area[CONF_RADIUS]}},
                ),
                errors={"base": "nothing_in_area"},
            )
        modes = ordered_modes({m for s in found for m in s[MODES]})
        if user_input is not None:
            ticked = set(user_input.get(CONF_STOPS) or [])
            chosen = [s for s in found if s[KEY] in ticked]
            enabled = ordered_modes(user_input.get(CONF_ENABLED_MODES) or [])
            if chosen and enabled:
                # Unticked stops stay out; stops that come later in the range are added.
                excluded = [s[KEY] for s in found if s[KEY] not in ticked]
                data = area_data(area, chosen, excluded, self._lang())
                data[CONF_ENABLED_MODES] = [m for m in enabled if m in data[CONF_MODES]] or data[CONF_MODES]
                self._pending = (SUBENTRY_AREA, area[CONF_NAME], data, None)
                return await self.async_step_api_key()
        previous = self._reconfigure_data() if self.source == SOURCE_RECONFIGURE else {}
        excluded = set(previous.get(CONF_EXCLUDED, []))
        options = [SelectOptionDict(value=stop[KEY], label=self._label(stop, lat, lon)) for stop in found]
        schema = vol.Schema(
            {
                vol.Required(CONF_STOPS, default=[stop[KEY] for stop in found if stop[KEY] not in excluded]): SelectSelector(
                    SelectSelectorConfig(options=options, multiple=True, mode=SelectSelectorMode.LIST)
                ),
                vol.Required(
                    CONF_ENABLED_MODES,
                    default=[m for m in previous.get(CONF_ENABLED_MODES, modes) if m in modes] or modes,
                ): _modes_selector(modes),
            }
        )
        return self.async_show_form(
            step_id="area_stops",
            data_schema=schema,
            errors={"base": "no_stops_chosen"} if user_input is not None else None,
            description_placeholders={"name": area[CONF_NAME]},
        )

    # Shared -----------------------------------------------------------------------

    async def async_step_load(self, user_input: dict[str, Any] | None = None):
        """Build the stop list first when it is missing or a week old (about a minute)."""
        if self._load_task is None:
            if await StopList.get(self.hass).async_is_fresh():
                return await getattr(self, f"async_step_{self._after_load}")()
            self._load_task = self.hass.async_create_task(self._async_load())
        if not self._load_task.done():
            return self.async_show_progress(
                step_id="load", progress_action="load_stops", progress_task=self._load_task
            )
        loaded = self._load_task.result()
        self._load_task = None
        return self.async_show_progress_done(next_step_id=self._after_load if loaded else "load_failed")

    async def _async_load(self) -> bool:
        try:
            await StopList.get(self.hass).async_stops()
        except StopListError:
            return False
        return True

    async def async_step_load_failed(self, user_input: dict[str, Any] | None = None):
        return self.async_abort(reason="cannot_connect")

    def _reconfigure_data(self) -> dict[str, Any]:
        return {}

    def _lang(self) -> str:
        return "nl" if (self.hass.config.language or "").lower().startswith("nl") else "en"

    def _km(self, km: float) -> str:
        return f"{km:.1f} km".replace(".", "," if self._lang() == "nl" else ".")

    def _title(self, stop: list[Any]) -> str:
        return entry_title(stop, self._lang())

    def _label(self, stop: list[Any], lat: float, lon: float) -> str:
        """For example "Utrecht, CS Jaarbeurszijde · bus · 15 platforms · 0.8 km"."""
        lang = self._lang()
        parts = [self._title(stop)]
        if modes := [MODE_WORDS[lang].get(m, m) for m in stop[MODES]]:
            parts.append(", ".join(modes))
        if count := len(platforms(stop)):
            one, many = PLATFORM_WORDS[lang]
            parts.append(f"{count} {one if count == 1 else many}")
        parts.append(self._km(distance_km(lat, lon, stop[LAT], stop[LON])))
        return " · ".join(parts)

    def _stop_data(self, stop: list[Any]) -> dict[str, Any]:
        return stop_data(stop, self._lang())

    async def _async_add(self, kind: str, title: str, data: dict[str, Any], unique_id: str | None):
        raise NotImplementedError


class OVVertrektijdenConfigFlow(_Steps, ConfigFlow, domain=DOMAIN):
    """Set up the integration together with its first stop, station or area."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="user", menu_options=["stop", "station", "area"])

    async def _async_add(self, kind: str, title: str, data: dict[str, Any], unique_id: str | None) -> ConfigFlowResult:
        return self.async_create_entry(
            title=NAME,
            data={},
            options={CONF_API_KEY: self._api_key} if self._api_key else {},
            subentries=[{"subentry_type": kind, "data": data, "title": title, "unique_id": unique_id}],
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return OVVertrektijdenOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_STOP: StopSubentryFlow, SUBENTRY_STATION: StationSubentryFlow, SUBENTRY_AREA: AreaSubentryFlow}


class OVVertrektijdenOptionsFlow(OptionsFlow):
    """The NS API key (only needed for trains)."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = (user_input.get(CONF_API_KEY) or "").strip()
            if not api_key:
                return self.async_create_entry(data={})
            if not (error := await _async_check_key(self, api_key, NS_TEST_UIC)):
                return self.async_create_entry(data={CONF_API_KEY: api_key})
            errors["base"] = error
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Optional(CONF_API_KEY): KEY_SELECTOR}), dict(self.config_entry.options)
            ),
            errors=errors,
            description_placeholders=PORTAL,
        )


class _SubentryAdd(_Steps, ConfigSubentryFlow):
    def _saved_api_key(self) -> str | None:
        return self._get_entry().options.get(CONF_API_KEY)

    def _reconfigure_data(self) -> dict[str, Any]:
        return dict(self._get_reconfigure_subentry().data)

    async def _async_add(self, kind: str, title: str, data: dict[str, Any], unique_id: str | None) -> SubentryFlowResult:
        entry = self._get_entry()
        if self._api_key and self._api_key != entry.options.get(CONF_API_KEY):
            # A key entered while adding a stop with trains belongs to the integration.
            self.hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_API_KEY: self._api_key})
        if self.source == SOURCE_RECONFIGURE:
            subentry = self._get_reconfigure_subentry()
            # Keep the name the stop already has (it may have been renamed).
            return self.async_update_and_abort(entry, subentry, title=subentry.title if kind != SUBENTRY_AREA else title, data=data)
        if unique_id and any(sub.unique_id == unique_id for sub in entry.subentries.values()):
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(title=title, data=data, unique_id=unique_id)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Change a stop or station: its kinds of transport, with its platforms refreshed."""
        self._after_load = "refresh"
        return await self.async_step_load()

    async def async_step_refresh(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        try:
            stops = await StopList.get(self.hass).async_stops()
        except StopListError:
            return self.async_abort(reason="cannot_connect")
        data = refreshed(subentry.subentry_type, dict(subentry.data), subentry.unique_id, stops, self._lang())
        if data is None:
            return self.async_abort(reason="stop_gone")
        self._pending = (subentry.subentry_type, subentry.title, data, subentry.unique_id)
        return await self.async_step_modes()


class StopSubentryFlow(_SubentryAdd):
    """Add another stop (or station: the search finds those too)."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_stop(user_input)


class StationSubentryFlow(_SubentryAdd):
    """Add a train station, with the buses and trams that stop there."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_station(user_input)


class AreaSubentryFlow(_SubentryAdd):
    """Add an area (all stops within a radius around a location), or change one."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_area(user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self.async_step_area(user_input)

    def _area_defaults(self) -> dict[str, Any]:
        """The area's own name, location and range when it is being changed."""
        if self.source != SOURCE_RECONFIGURE:
            return super()._area_defaults()
        data = self._get_reconfigure_subentry().data
        return {
            CONF_NAME: data.get(CONF_STOP_NAME, ""),
            CONF_LOCATION: {
                "latitude": data["latitude"],
                "longitude": data["longitude"],
                "radius": data.get(CONF_RADIUS, DEFAULT_AREA_RADIUS_M),
            },
        }
