"""Constants for OV Vertrektijden."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "ov_vertrektijden"
NAME = "OV Vertrektijden"
VERSION = "1.0.1"

SUBENTRY_STOP = "stop"
SUBENTRY_AREA = "area"
SUBENTRY_STATION = "station"

CONF_STOP = "stop"
CONF_STOPS = "stops"
CONF_STATIONS = "stations"
CONF_STOP_KEYS = "stop_keys"
CONF_EXCLUDED = "excluded"
CONF_NAME = "name"
CONF_LOCATION = "location"
CONF_RADIUS = "radius"
CONF_UIC = "uic"
CONF_API_KEY = "api_key"
CONF_SEARCH = "search"
CONF_QUAYS = "quays"
CONF_TOWN = "town"
CONF_STOP_NAME = "stop_name"
CONF_MODES = "modes"
CONF_ENABLED_MODES = "enabled_modes"

# The transport modes, in the order they are shown.
MODES_ORDER = ["train", "bus", "tram", "metro", "ferry"]

# Stops, platforms and coordinates: the Central Stop Register (CHB) from NDOV Loket.
CHB_INDEX_URL = "https://data.ndovloket.nl/haltes/"
# Departures: NDOV Loket's real-time KV78Turbo data, served per stop by OVapi.
OVAPI_URL = "http://v0.ovapi.nl"
# Train departures: the NS Reisinformatie API (free key from the NS API portal, product Ns-App).
NS_DEPARTURES_URL = "https://gateway.apiportal.ns.nl/reisinformatie-api/api/v2/departures"
# A station used to check a new key (Utrecht Centraal).
NS_TEST_UIC = "8400621"
USER_AGENT = f"HomeAssistant-OVVertrektijden/{VERSION} (+https://github.com/milamaja/ha-ov-vertrektijden)"

UPDATE_INTERVAL = timedelta(seconds=60)
# The stop list is rebuilt when it is older than this, or when OVapi's list of stop
# codes changed (a new timetable); checked once a day and while adding a stop.
STOP_LIST_MAX_AGE = timedelta(days=7)
STOP_CHECK_INTERVAL = timedelta(days=1)
# The first check after Home Assistant starts (not at once: starting is busy enough).
STOP_CHECK_DELAY = timedelta(minutes=10)
# Departures kept per stop (the card shows as many as it is set to).
MAX_DEPARTURES = 20
SEARCH_RESULTS = 30
NEARBY_RADIUS_KM = 2.0
# An area: all stops within a radius around a location.
DEFAULT_AREA_RADIUS_M = 1000
MAX_AREA_STOPS = 25

ATTRIBUTION = "Data: NDOV Loket (CC0), real-time via OVapi"
NS_ATTRIBUTION = "Data: NS Reisinformatie API"
