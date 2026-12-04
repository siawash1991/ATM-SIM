"""Download real data for one airport (default KSAN). Stdlib only; re-run is idempotent.
Sources: OurAirports (public domain), OSM aeroway via Overpass (ODbL), aviationweather.gov METAR (public).
Data is NOT committed: ODbL share-alike -> publish this script, not the files."""
import csv, io, json, sys, urllib.parse, urllib.request
from pathlib import Path

ICAO = sys.argv[1] if len(sys.argv) > 1 else "KSAN"
OUT = Path(__file__).parent / "data"; OUT.mkdir(exist_ok=True)
UA = {"User-Agent": "atm-sim-research/0.1"}

def get(url, data=None, tries=4):
    import time
    for i in range(tries):   # Overpass returns 502/504 under load
        try: return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=UA), timeout=120).read()
        except Exception as e:
            if i == tries - 1: raise
            time.sleep(5 * (i + 1))

# 1) OurAirports: airport reference point + runway ends
rows = csv.DictReader(io.StringIO(get("https://davidmegginson.github.io/ourairports-data/airports.csv").decode()))
apt = next(r for r in rows if r["ident"] == ICAO)
(OUT / f"{ICAO}_airport.json").write_text(json.dumps(
    {k: apt[k] for k in ("ident", "name", "latitude_deg", "longitude_deg", "elevation_ft")}, indent=1))
rwy = [r for r in csv.DictReader(io.StringIO(get("https://davidmegginson.github.io/ourairports-data/runways.csv").decode()))
       if r["airport_ident"] == ICAO]
(OUT / f"{ICAO}_runways.json").write_text(json.dumps(rwy, indent=1))
print("runways:", [(r["le_ident"], r["he_ident"], r["length_ft"]) for r in rwy])

fr = [r for r in csv.DictReader(io.StringIO(get("https://davidmegginson.github.io/ourairports-data/airport-frequencies.csv").decode()))
      if r["airport_ident"] == ICAO]
(OUT / f"{ICAO}_freqs.json").write_text(json.dumps([{k: r[k] for k in ("type", "description", "frequency_mhz")} for r in fr], indent=1))
print("freqs:", [(r["type"], r["frequency_mhz"]) for r in fr])

# 2) OSM aeroway features within 4.5 km of the ARP (geometry + node ids for connectivity)
lat, lon = apt["latitude_deg"], apt["longitude_deg"]
q = f'[out:json][timeout:90];(way["aeroway"](around:4500,{lat},{lon});node["aeroway"](around:4500,{lat},{lon}););out geom;'
(OUT / f"{ICAO}_osm.json").write_bytes(get("https://overpass-api.de/api/interpreter", urllib.parse.urlencode({"data": q}).encode()))

# 3) Latest METAR (wind -> active runway)
(OUT / f"{ICAO}_metar.json").write_bytes(get(f"https://aviationweather.gov/api/data/metar?ids={ICAO}&format=json&hours=3"))
print("ok ->", OUT)
