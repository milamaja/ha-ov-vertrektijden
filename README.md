# OV Vertrektijden for Home Assistant

A Home Assistant integration that shows the coming departures of Dutch public transport, live: the line, where it goes, the platform or track it leaves from, delays and cancellations. Add a stop, a station or all stops around a location (such as your home); each gets a tile for your dashboard, and you can put as many tiles on a screen as you like.

The data comes from [NDOV Loket](https://ndovloket.nl), the national open data point for Dutch public transport: the stops and their platforms from its Central Stop Register (CHB), and the live bus, tram, metro and ferry times from its real-time feed (KV78Turbo), which [OVapi](https://ovapi.nl) serves per stop. No API key needed for those. Train times come from the [NS API](https://apiportal.ns.nl), which needs a free key.

<img src="https://raw.githubusercontent.com/milamaja/ha-ov-vertrektijden/main/images/tiles.png" width="100%" alt="Three departure tiles: Utrecht CS Jaarbeurszijde with bus platforms, Utrecht Centraal station with trains, buses and trams, and an area around Utrecht centre with the stop of each bus">

OV Vertrektijden is an independent project. It is not made by, endorsed by, or affiliated with NDOV Loket, OVapi, NS or any transport operator.

## What you get

You can add:

- **A stop or station.** Stops with the same name that lie close together count as one stop, with all their platforms: Utrecht CS Jaarbeurszijde, for example, is one stop with platforms C1 to C10 and D1 to D5. A train station includes the buses, trams and metros that stop there (the stops the Central Stop Register puts in the same place, and stops named after the station within 250 m, such as Haarlem Station Achterzijde): Utrecht Centraal has trains, buses and trams.
- **An area:** all stops within a range around a location you choose on a map, such as your home. A bus or train that calls at several of these stops is shown once, at the stop nearest the location, and every departure shows which stop it leaves from.

Every stop, station and area shows all its kinds of transport (train, bus, tram, metro, ferry) unless you switch some off: when adding it, or later with **Change**.

For each of them you get:

- A **Departures** sensor with the time of the next departure. Its `departures` attribute lists the coming departures (up to 20, about the next 90 minutes) with line (for trains the NS line number such as IC36 or S66, or the train type for a train without one), train type (`category`, trains only), destination, transport type, operator, planned and expected time, delay in minutes, whether the trip is cancelled, whether the time is live, the platform or track (and for trains whether the track changed), and in an area the stop.
- An **OV Vertrektijden card** for your dashboard. It shows the line, the destination, the platform or track (only where there are platforms), or in an area the stop, and the departure time. A delayed departure shows the planned time struck through next to the expected time in red; a changed track is shown in red; a cancelled departure is struck through. The card is installed together with the integration, no separate download, and is set up with the visual card editor: choose the stop, a title if you like, and how many departures to show.
- Its own integration icon (Home Assistant 2026.3 and newer).

## Installation

### Marketplace

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=milamaja&repository=ha-ov-vertrektijden&category=integration)

The button opens this repository in the Marketplace of your Home Assistant (it uses [My Home Assistant](https://www.home-assistant.io/integrations/my/), which is on by default). Or add it by hand:

1. Go to **Settings, Marketplace** and select **Add from link** (top right).
2. Enter `milamaja/ha-ov-vertrektijden` and select **Add**. If you have not connected GitHub to the Marketplace yet, it asks you to do that first.
3. Open **OV Vertrektijden** and install it. When Home Assistant needs a restart, the Marketplace tells you.

### Manual

1. Copy the folder `custom_components/ov_vertrektijden` into the `custom_components` folder of your Home Assistant configuration directory.
2. Restart Home Assistant.

## Configuration

[![Open your Home Assistant instance and start setting up OV Vertrektijden.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ov_vertrektijden)

1. Go to **Settings, Devices & services, Add integration** and choose **OV Vertrektijden**.
2. Choose what to add first: a stop or station, a train station, or all stops around a location.
3. For a stop or station: search by name, with the town if you like (for example `Utrecht Jaarbeurszijde` or `Amersfoort station`), or leave the field empty to see the stops near your home. Choose it from the list; the list shows the town, the kinds of transport, the number of platforms and the distance from your home. When it has more than one kind of transport, tick the ones to show.
4. For an area: choose the location and the range on the map (default: your home and 1 km), give it a name, and untick the stops or kinds of transport you do not want.

The first time, the integration loads the list of all stops from NDOV Loket. That takes about a minute; the list is kept and refreshed at most once a week, only when you add or change a stop.

To add more, open the integration and select **Add stop or station**, **Add train station** or **Add area**. To change the kinds of transport (or an area's location and range), use **Change** in the menu next to it; this also refreshes its platforms from the stop register. To remove one, use **Delete** in the same menu.

### Trains: NS API key

Train times need a free key from NS. It is asked for the first time you add a station with trains (leave it empty to show the station without trains), and can be changed later with **Configure** on the integration's page. To get one:

1. Sign up at the [NS API portal](https://apiportal.ns.nl).
2. Open **Products**, choose **Ns-App** and subscribe (free).
3. In your profile, under **Subscriptions**, copy the **Primary key**.

## Dashboard card

Add the **OV Vertrektijden** card from the card picker and choose the stop. Options:

| Option | Description |
| --- | --- |
| `entity` | The Departures sensor of the stop (required). |
| `name` | A title. Default: the name of the stop. |
| `count` | How many departures to show, 1 to 20. Default: 6. |

In YAML:

```yaml
type: custom:ov-vertrektijden-card
entity: sensor.utrecht_cs_jaarbeurszijde_departures
count: 8
```

The card follows your theme (light or dark) and your language (Dutch or English). In a narrow tile, a delayed departure shows only the expected time, in red.

<img src="https://raw.githubusercontent.com/milamaja/ha-ov-vertrektijden/main/images/tiles-dark.png" width="100%" alt="The same three tiles with a dark theme">

## How it works

- Every minute the integration asks OVapi for the departures of the stop's platforms (one request per stop), and the NS API for the trains of its station. Departures that have left, trips that end at the stop, and trips that have already passed are left out.
- The platform of a departure comes from the Central Stop Register: the live data names the stop by the platform's own code or by an operator's stop code, and the register's passenger stop assignment export links those to the platform. A train's track comes from NS.
- The stop list is made from the Central Stop Register exports of NDOV Loket (about 15 MB) and the list of stops OVapi has live data for. Stops without live data are left out; railway stations are kept for the trains.
- Transport types are shown on the card in colours: trains in NS yellow, bus in your theme's primary colour, tram orange, metro red, ferry teal. They can be changed with the theme variables `--ov-train`, `--ov-bus`, `--ov-tram`, `--ov-metro` and `--ov-ferry`.

## Limitations

- Netherlands only.
- Trains need an NS API key (free).
- How far ahead departures are known depends on the operators: usually about 90 minutes for buses, trams and metros.
- OVapi is a free service run on a best-effort basis. If it is down, buses, trams and metros are missing until it is back (trains still show); when all sources fail, the sensor becomes unavailable.

## Attribution

Public transport data: [NDOV Loket](https://ndovloket.nl), available under CC0. Live bus, tram, metro and ferry times are served by [OVapi](https://ovapi.nl). Train times: NS Reisinformatie API. NS is a name of Nederlandse Spoorwegen and is used here only to identify the data source.

## License

MIT, see [LICENSE](LICENSE).
