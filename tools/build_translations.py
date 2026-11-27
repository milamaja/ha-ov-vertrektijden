#!/usr/bin/env python3
"""Write strings.json and translations/en.json + nl.json from the texts below.

The steps are shared by the first setup and the subentries (stop, station, area),
so the texts are kept once here.

    python tools/build_translations.py
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "ov_vertrektijden"

T = {
    "en": {
        "menu_title": "OV Vertrektijden",
        "menu_description": "Show the departures of a stop, a station or all stops around a location (such as your home). You can add more later.",
        "menu": {"stop": "A stop or station", "station": "A train station", "area": "All stops around a location"},
        "stop": ("Find a stop or station", "Search by name, with the town if you like (for example: Utrecht Jaarbeurszijde or Amersfoort station). Leave the field empty to see the stops near your home.", {"search": "Stop or station"}),
        "station": ("Find a train station", "Search a railway station by name, or leave the field empty to see the stations near your home. The buses and trams that stop at the station are included.", {"search": "Station"}),
        "pick": ("Choose the stop", "Stops with the same name that lie close together count as one stop, with all their platforms. A station includes the buses and trams that stop there.", {"stop": "Stop or station"}),
        "modes": ("Kinds of transport", "Departures from {name} are shown for the kinds of transport ticked here. Untick the ones you do not want to see.", {"enabled_modes": "Show"}),
        "api_key": ("NS API key", "Train times come from NS and need a free API key: sign up at the NS API portal ({portal_url}), subscribe to the product Ns-App, and copy the primary key from your profile. Leave the field empty to show {name} without trains.", {"api_key": "NS API key"}),
        "area": ("Stops around a location", "Choose the location and the range on the map. The departures of all stops in the range are shown together.", {"name": "Name", "location": "Location and range"}),
        "area_stops": ("Stops in {name}", "These stops lie in the range. Untick the ones you do not use. A bus or train that calls at several of them is shown once, at the stop nearest the location.", {"stops": "Stops", "enabled_modes": "Show"}),
        "progress": "Loading the list of all stops from NDOV Loket. This takes about a minute and is needed at most once a week.",
        "errors": {
            "no_results": "No stop found with these words. Try fewer or other words.",
            "nothing_nearby": "There are no stops within 2 km of your home. Search by name instead.",
            "no_station": "No railway station found. Try other words.",
            "nothing_in_area": "There are no stops in this range. Make the range larger or move the location.",
            "no_stops_chosen": "Tick at least one stop.",
            "no_modes_chosen": "Tick at least one kind of transport.",
            "invalid_api_key": "NS did not accept this API key. Copy the primary key of your Ns-App subscription.",
            "cannot_connect": "The NS API could not be reached. Try again later.",
            "key_required": "This station only has trains, so it needs an NS API key.",
        },
        "aborts": {
            "already_configured": "This stop has already been added.",
            "cannot_connect": "The list of stops could not be loaded from NDOV Loket. Try again later.",
            "stop_gone": "This stop is no longer in the stop register of NDOV Loket.",
            "reconfigure_successful": "The changes have been saved.",
        },
        "single_instance_allowed": "OV Vertrektijden is already set up. Add more stops, stations or areas on its page.",
        "sub": {
            "stop": ("Add stop or station", "Change", "Stop"),
            "station": ("Add train station", "Change", "Train station"),
            "area": ("Add area", "Change", "Area"),
        },
        "options": ("NS API key", "Only needed for trains. The key is free: sign up at the NS API portal ({portal_url}), subscribe to the product Ns-App, and copy the primary key from your profile. Leave the field empty to remove the key.", {"api_key": "NS API key"}),
        "modes_words": {"train": "Train", "bus": "Bus", "tram": "Tram", "metro": "Metro", "ferry": "Ferry"},
        "sensor": "Departures",
    },
    "nl": {
        "menu_title": "OV Vertrektijden",
        "menu_description": "Toon de vertrektijden van een halte, een station of alle haltes rond een locatie (zoals je huis). Later kun je er meer toevoegen.",
        "menu": {"stop": "Een halte of station", "station": "Een treinstation", "area": "Alle haltes rond een locatie"},
        "stop": ("Halte of station zoeken", "Zoek op naam, eventueel met de plaats erbij (bijvoorbeeld: Utrecht Jaarbeurszijde of station Amersfoort). Laat het veld leeg om de haltes bij je huis te zien.", {"search": "Halte of station"}),
        "station": ("Treinstation zoeken", "Zoek een treinstation op naam, of laat het veld leeg om de stations bij je huis te zien. De bussen en trams die bij het station stoppen, komen erbij.", {"search": "Station"}),
        "pick": ("Kies de halte", "Haltes met dezelfde naam die dicht bij elkaar liggen tellen als één halte, met al hun perrons. Een station bevat ook de bussen en trams die daar stoppen.", {"stop": "Halte of station"}),
        "modes": ("Vervoer", "Van {name} worden de vertrektijden getoond van het vervoer dat hier is aangevinkt. Vink uit wat je niet wilt zien.", {"enabled_modes": "Tonen"}),
        "api_key": ("NS API-sleutel", "De treintijden komen van NS en hebben een gratis API-sleutel nodig: meld je aan op het NS API-portaal ({portal_url}), neem het product Ns-App en kopieer de primary key uit je profiel. Laat het veld leeg om {name} zonder treinen te tonen.", {"api_key": "NS API-sleutel"}),
        "area": ("Haltes rond een locatie", "Kies de locatie en het bereik op de kaart. De vertrektijden van alle haltes binnen het bereik worden samen getoond.", {"name": "Naam", "location": "Locatie en bereik"}),
        "area_stops": ("Haltes in {name}", "Deze haltes liggen binnen het bereik. Vink de haltes uit die je niet gebruikt. Een bus of trein die bij meerdere ervan stopt, wordt één keer getoond, bij de halte die het dichtst bij de locatie ligt.", {"stops": "Haltes", "enabled_modes": "Tonen"}),
        "progress": "De lijst met alle haltes wordt opgehaald bij NDOV Loket. Dit duurt ongeveer een minuut en is hooguit eens per week nodig.",
        "errors": {
            "no_results": "Geen halte gevonden met deze woorden. Probeer minder of andere woorden.",
            "nothing_nearby": "Er zijn geen haltes binnen 2 km van je huis. Zoek dan op naam.",
            "no_station": "Geen treinstation gevonden. Probeer andere woorden.",
            "nothing_in_area": "Er liggen geen haltes binnen dit bereik. Maak het bereik groter of verplaats de locatie.",
            "no_stops_chosen": "Vink minstens één halte aan.",
            "no_modes_chosen": "Vink minstens één soort vervoer aan.",
            "invalid_api_key": "NS accepteert deze API-sleutel niet. Kopieer de primary key van je Ns-App-abonnement.",
            "cannot_connect": "De NS API is niet bereikbaar. Probeer het later opnieuw.",
            "key_required": "Bij dit station stoppen alleen treinen, dus is een NS API-sleutel nodig.",
        },
        "aborts": {
            "already_configured": "Deze halte is al toegevoegd.",
            "cannot_connect": "De lijst met haltes kon niet worden opgehaald bij NDOV Loket. Probeer het later opnieuw.",
            "stop_gone": "Deze halte staat niet meer in het haltebestand van NDOV Loket.",
            "reconfigure_successful": "De wijzigingen zijn opgeslagen.",
        },
        "single_instance_allowed": "OV Vertrektijden is al ingesteld. Voeg meer haltes, stations of gebieden toe op de pagina van de integratie.",
        "sub": {
            "stop": ("Halte of station toevoegen", "Wijzigen", "Halte"),
            "station": ("Treinstation toevoegen", "Wijzigen", "Treinstation"),
            "area": ("Gebied toevoegen", "Wijzigen", "Gebied"),
        },
        "options": ("NS API-sleutel", "Alleen nodig voor treinen. De sleutel is gratis: meld je aan op het NS API-portaal ({portal_url}), neem het product Ns-App en kopieer de primary key uit je profiel. Laat het veld leeg om de sleutel te verwijderen.", {"api_key": "NS API-sleutel"}),
        "modes_words": {"train": "Trein", "bus": "Bus", "tram": "Tram", "metro": "Metro", "ferry": "Veerboot"},
        "sensor": "Vertrektijden",
    },
}

STEPS = ("stop", "station", "pick", "modes", "api_key", "area", "area_stops")


def step(t, name):
    title, description, data = t[name]
    return {"title": title, "description": description, "data": data}


def flow(t, *, main: bool):
    out = {"step": {}}
    if main:
        out["step"]["user"] = {"title": t["menu_title"], "description": t["menu_description"], "menu_options": t["menu"]}
    for name in STEPS:
        out["step"][name] = step(t, name)
    out["progress"] = {"load_stops": t["progress"]}
    out["error"] = dict(t["errors"])
    out["abort"] = dict(t["aborts"])
    if main:
        del out["abort"]["reconfigure_successful"], out["abort"]["stop_gone"]
        out["abort"]["single_instance_allowed"] = t["single_instance_allowed"]
    return out


def build(lang):
    t = T[lang]
    subs = {}
    for kind, (add, change, entry_type) in t["sub"].items():
        subs[kind] = {"initiate_flow": {"user": add, "reconfigure": change}, "entry_type": entry_type, **flow(t, main=False)}
    title, description, data = t["options"]
    return {
        "config": flow(t, main=True),
        "config_subentries": subs,
        "options": {
            "step": {"init": {"title": title, "description": description, "data": data}},
            "error": {k: t["errors"][k] for k in ("invalid_api_key", "cannot_connect")},
        },
        "selector": {"mode": {"options": t["modes_words"]}},
        "entity": {"sensor": {"departures": {"name": t["sensor"]}}},
    }


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


write(ROOT / "strings.json", build("en"))
write(ROOT / "translations" / "en.json", build("en"))
write(ROOT / "translations" / "nl.json", build("nl"))
print("strings.json, translations/en.json, translations/nl.json written")
