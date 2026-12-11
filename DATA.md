# Data sources and their licences

No third-party data is committed. Scripts download it into `data/` (git-ignored). Anything you publish that contains derived
data (e.g. `runs/*/replay.json`, `web/replay.js`) must follow the source licence below.

| Source | Used for | Licence / terms | Notes |
|---|---|---|---|
| [OurAirports](https://ourairports.com/data/) | Airports, runways, frequencies | Public domain | |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) via Overpass | Taxiways, stands, gates, terminals | **ODbL 1.0** (share-alike) | Derived databases must stay ODbL; show "© OpenStreetMap contributors" |
| [aviationweather.gov](https://aviationweather.gov/) | METAR | US Government work | |
| [adsb.lol history](https://github.com/adsblol) (`globe_history_2026`, one day: `v2026.12.09-planes-readsb-prod-0.tar.aa/.ab`, 3.59 GB) | Real traffic (v0.4): `python3 -m atmsim.adsb extract` keeps the airliner legs through ZLA, ZOA and ZAB (`data/adsblol/WEST_2026.12.09.json.gz`, 18 MB); v0.5: `--region CONUS`, all 20 Centers (`CONUS_2026.12.09.json.gz`, 58 MB) | **ODbL 1.0** | Same share-alike rules as OSM; the raw day, the extract and `web/enroute_run_real.js` are never committed. Show "ADS-B data © adsb.lol contributors, ODbL" |
| [OpenSky Network](https://opensky-network.org/) | Real traffic (alternative) | Research / non-commercial terms | Check their terms before redistributing |
| FAA Aeronautical Data Delivery Service (ArcGIS open data: Boundary_Airspace, ATS_Route, DesignatedPoints, NavaidComponents, Special_Use_Airspace) | ARTCC boundaries, airways, fixes, navaids, SUA for ZLA (E1) and ZOA, ZAB (v0.3: `python3 fetch_enroute.py ZOA`, `... ZAB`; v0.5: the other 17 Centers of the lower 48) | US Government work | Not for navigation; endpoint quota 6000 request units/min |
| [OpenAP](https://openap.dev) (Sun, Hoekstra, Ellerbroek 2020, TU Delft) | Fuel-flow table `atmsim/fuel_openap.json` (kg/h by type, altitude, airspeed, phase), generated offline by `atmsim/fuel.py` | Library LGPL-3.0; the committed table is numeric model output | OpenAP is an optional tool, never imported by the simulator; cite Sun et al., "OpenAP: An open-source aircraft performance model for air transportation studies and simulations", Aerospace 7(8), 2020 |
| [FAA NASR 28-day subscription](https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/) | Same data, authoritative cycle files (later) | US Government work | Not for navigation |
| FAA CIFP | SIDs, STARs, approaches (E1+) | US Government work | Not for navigation |
| [OpenFreeMap](https://openfreemap.org) vector tiles (OpenMapTiles schema, OpenStreetMap data) | Basemap of the home page live map, loaded by the visitor's browser at runtime (v0.6 UI) | Free public instance, no key; OSM data **ODbL 1.0** | Nothing downloaded or committed; MapLibre shows the required attribution |
| [Natural Earth](https://www.naturalearthdata.com/) admin-1, 1:50m | US state outlines (E1) | Public domain | |
| NOAA GFS | Winds aloft (E1+) | US Government work | |

Libraries considered (not vendored):

| Library | Licence | Use |
|---|---|---|
| [OpenAP](https://github.com/TUDelft-CNS-ATM/openap) | LGPL-3.0 | Aircraft performance and fuel; import as an optional dependency, do not copy its code into this repo |
| [BlueSky](https://github.com/TUDelft-CNS-ATM/bluesky) | MIT | Reference simulator / possible adapter |

Vendored: [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js) 6.22.0 (BSD-3-Clause) in `web/vendor/maplibre/`, dist files
unmodified from the npm package (sha512 checked), for the home page map.
| EUROCONTROL BADA | Proprietary licence | Not used |
