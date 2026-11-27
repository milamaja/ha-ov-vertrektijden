"""Per stop or area: a sensor with the next departure, and the coming departures as attributes."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    ATTRIBUTION,
    CONF_MODES,
    CONF_QUAYS,
    CONF_RADIUS,
    CONF_STOP_NAME,
    CONF_STOPS,
    CONF_TOWN,
    DOMAIN,
    NS_ATTRIBUTION,
    SUBENTRY_AREA,
)
from .coordinator import OVConfigEntry, StopCoordinator
from .stops import natural_key


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OVConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    for subentry_id, coordinator in entry.runtime_data.items():
        async_add_entities([DeparturesSensor(coordinator)], config_subentry_id=subentry_id)


class DeparturesSensor(CoordinatorEntity[StopCoordinator], SensorEntity):
    """The time of the next departure; the departures list feeds the card."""

    _attr_has_entity_name = True
    _attr_translation_key = "departures"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_attribution = ATTRIBUTION
    # Changes every minute and is only for the card: keep it out of the history.
    _unrecorded_attributes = frozenset(
        {"departures", "platforms", "stop_name", "town", "area", "stops", "radius", "modes", "train"}
    )

    def __init__(self, coordinator: StopCoordinator) -> None:
        super().__init__(coordinator)
        subentry = coordinator.subentry
        self._area = coordinator.area
        modes = ", ".join(subentry.data.get(CONF_MODES, []))
        self._attr_unique_id = f"{subentry.subentry_id}-departures"
        if coordinator.stations and "train" in coordinator.modes:
            self._attr_attribution = f"{ATTRIBUTION}; {NS_ATTRIBUTION}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            name=subentry.title,
            manufacturer="NDOV Loket",
            model=f"{modes} · {subentry.data.get(CONF_RADIUS)} m" if self._area else modes or None,
            entry_type=DeviceEntryType.SERVICE,
        )
        # An area shows the stop of each departure instead of a platform column.
        self._platforms = [] if self._area else sorted(
            {q[1] for q in subentry.data.get(CONF_QUAYS, []) if q[1]}, key=natural_key
        )

    @property
    def native_value(self) -> datetime | None:
        for departure in self.coordinator.data or []:
            if not departure["cancelled"]:
                return dt_util.parse_datetime(departure["expected"])
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.subentry.data
        platforms = self._platforms
        if not self._area and self.coordinator.stations:
            # A station's tracks are not in the stop register: take them from the departures.
            tracks = {d["platform"] for d in self.coordinator.data or [] if d.get("platform")}
            platforms = sorted(set(platforms) | tracks, key=natural_key)
        attributes: dict[str, Any] = {
            "stop_name": data.get(CONF_STOP_NAME, self.coordinator.subentry.title),
            "town": data.get(CONF_TOWN, ""),
            "platforms": platforms,
            "modes": self.coordinator.modes,
        }
        if self.coordinator.modes == ["train"]:
            attributes["train"] = True
        if self._area:
            attributes.update(area=True, radius=data.get(CONF_RADIUS), stops=data.get(CONF_STOPS, []))
        attributes["departures"] = self.coordinator.data or []
        return attributes
