"""Download en-route data for one ARTCC (default ZLA, Los Angeles Center). Stdlib only; idempotent.
Sources: FAA Aeronautical Data Delivery Service open data (ArcGIS, US Government work, not for navigation),
Natural Earth admin-1 (public domain), OurAirports (public domain)."""
import csv, io, json, sys, time, urllib.parse, urllib.request
from pathlib import Path

ARTCC = sys.argv[1] if len(sys.argv) > 1 else "ZLA"
OUT = Path(__file__).parent / "data"; OUT.mkdir(exist_ok=True)
FAA = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/arcgis/rest/services"
UA = {"User-Agent": "atm-sim-research/0.1"}

def get(url, tries=4):
    for i in range(tries):
        try: return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120).read()
        except Exception:
            if i == tries - 1: raise
            time.sleep(5 * (i + 1))

def query(layer, where="1=1", fields="*", bbox=None, simplify=None):
    """All features of an FAA layer as GeoJSON features, paging past maxRecordCount."""
    feats, off = [], 0
    while True:
        p = dict(where=where, outFields=fields, outSR=4326, f="geojson", resultOffset=off, resultRecordCount=1000)
        if bbox: p.update(geometry=",".join(map(str, bbox)), geometryType="esriGeometryEnvelope", inSR=4326, spatialRel="esriSpatialRelIntersects")
        if simplify: p["maxAllowableOffset"] = simplify
        d = json.loads(get(f"{FAA}/{layer}/FeatureServer/0/query?" + urllib.parse.urlencode(p)))
        if "error" in d:          # 429: per-minute request-unit quota; wait it out
            print(" ", layer, d["error"].get("message"), "- waiting 65 s"); time.sleep(65); continue
        feats += d["features"]; off += len(d["features"])
        if not d["features"] or not (d.get("exceededTransferLimit") or d.get("properties", {}).get("exceededTransferLimit")): return feats

def save(name, feats):
    (OUT / f"{ARTCC}_{name}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    print(f"{name}: {len(feats)}")

# 1) all ARTCC boundaries (context) and the bbox of ours, padded 1 deg
arts = query("Boundary_Airspace", "TYPE_CODE='ARTCC'", "IDENT,NAME,LOCAL_TYPE", simplify=0.01)
save("artcc", arts)
pts = [c for f in arts if f["properties"]["IDENT"] == ARTCC for ring in f["geometry"]["coordinates"] for c in (ring if isinstance(ring[0][0], (int, float)) else ring[0])]
bbox = (min(p[0] for p in pts) - 1, min(p[1] for p in pts) - 1, max(p[0] for p in pts) + 1, max(p[1] for p in pts) + 1)

# 2) airways, fixes, navaids, special use airspace inside the bbox
save("routes", query("ATS_Route", fields="IDENT,TYPE_CODE,LEVEL_,STARTPT_ID,ENDPT_ID,MEA_E_VAL,MAA_VAL,STATUS", bbox=bbox))
save("fixes", query("DesignatedPoints", fields="IDENT,TYPE_CODE,LATITUDE,LONGITUDE", bbox=bbox))
save("navaids", query("NavaidComponents", fields="IDENT,NAME,NAV_TYPE,LATITUDE,LONGITUDE", bbox=bbox))
save("sua", query("Special_Use_Airspace", fields="NAME,TYPE_CODE,UPPER_VAL,UPPER_UOM,UPPER_CODE,LOWER_VAL,LOWER_UOM,LOWER_CODE,TIMESOFUSE",
                  bbox=bbox, simplify=0.002))

# 3) US state outlines (Natural Earth 1:50m, public domain)
ne = json.loads(get("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_1_states_provinces.geojson"))
save("states", [f for f in ne["features"] if f["properties"].get("adm0_a3") == "USA"])

# 4) large/medium airports inside the bbox (OurAirports)
rows = csv.DictReader(io.StringIO(get("https://davidmegginson.github.io/ourairports-data/airports.csv").decode()))
apts = [{k: r[k] for k in ("ident", "name", "type", "latitude_deg", "longitude_deg", "elevation_ft")} for r in rows
        if r["type"] in ("large_airport", "medium_airport") and r["ident"].startswith("K")
        and bbox[0] <= float(r["longitude_deg"]) <= bbox[2] and bbox[1] <= float(r["latitude_deg"]) <= bbox[3]]
(OUT / f"{ARTCC}_airports.json").write_text(json.dumps(apts)); print("airports:", len(apts))
