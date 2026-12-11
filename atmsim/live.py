"""Live map data (home page, v0.6 UI phase 1): the US real-traffic replay in longitude/latitude for web/index.html.

Reads what `python3 -m atmsim.adsb run --region CONUS` already wrote to web/ (the run index and one brain's part file) and the
FAA Center outlines in data/, and writes
  web/live.json          flights (callsign, type, origin, destination), frames every 120 s as lon/lat over the busy part of
                         the run (the loop the page replays), open positions over time, fuel of this brain and of B0, headline numbers
  web/live_instr.json    every instruction said (time, flight, position, radio text), loaded when a flight is opened
  web/live_centers.json  the 20 Center outlines (GeoJSON) and a mask that dims the rest of the world
Both hold FAA and ADS-B (ODbL) derived data: git-ignored, built locally, deployed.

    python3 -m atmsim.live [--brain B3]

ponytail: one brain, one file (about 1-2 MB gzipped); chunk it by time if a longer replay makes it heavy."""
import json, math
from pathlib import Path
from .enroute import REGIONS, R_NM

ROOT = Path(__file__).resolve().parent.parent
WEB, DATA = ROOT / "web", ROOT / "data"


def js(path):
    """The JSON object inside a web/*.js file (`window.X={...};` or `Object.assign(X.B3,{...});`)."""
    s = path.read_text(); return json.loads(s[s.index("{", s.index("=") + 1 if s.startswith("window.") else s.index(",")):s.rindex("}") + 1])


def centers():
    """ARTCC_H outlines of the CONUS Centers, and the projection centre EnRoute("CONUS") uses (same rings, same order)."""
    ids = REGIONS["CONUS"]
    arts = json.loads((DATA / f"{ids[0]}_artcc.geojson").read_text())["features"]
    owns = {i: [f for f in arts if f["properties"]["IDENT"] == i and f["properties"]["LOCAL_TYPE"] == "ARTCC_H"] for i in ids}
    outer = lambda g: g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
    ring = [c for o in owns.values() for c in outer(o[0]["geometry"])]
    lat0, lon0 = sum(c[1] for c in ring) / len(ring), sum(c[0] for c in ring) / len(ring)
    return owns, lat0, lon0


def inverse(lat0, lon0):
    """xy (NM, azimuthal equidistant around lat0/lon0, as EnRoute.xy) -> (lon, lat)."""
    p1 = math.radians(lat0)
    def ll(x, y):
        c = math.hypot(x, y) / R_NM
        if c < 1e-12: return lon0, lat0
        az = math.atan2(x, y)
        lat = math.asin(math.sin(p1) * math.cos(c) + math.cos(p1) * math.sin(c) * math.cos(az))
        lon = lon0 + math.degrees(math.atan2(math.sin(az) * math.sin(c) * math.cos(p1), math.cos(c) - math.sin(p1) * math.sin(lat)))
        return round((lon + 180) % 360 - 180, 3), round(math.degrees(lat), 3)
    return ll


def build(brain="B3"):
    owns, lat0, lon0 = centers(); ll = inverse(lat0, lon0)
    idx = js(WEB / "enroute_run_real_conus.js"); run = js(WEB / idx[brain]["part"])
    fl, cs_i, instr = [], {}, []
    for e in run["events"]:
        if e["type"] == "spawn":
            cs_i[e["cs"]] = len(fl); fl.append([e["cs"], e.get("actype", ""), e.get("orig", ""), e.get("dest", ""), e.get("rfl", 0)])
    units = sorted({r[7] for fr in run["frames"] for r in fr[1:]}); u_i = {u: k for k, u in enumerate(units)}
    frames = [[fr[0]] + [[cs_i[r[0]], *ll(r[1], r[2]), r[3], r[4], r[5], r[6], u_i[r[7]]] for r in fr[1:] if r[0] in cs_i]
              for fr in run["frames"]]
    for e in run["events"]:
        if e["type"] == "instr" and e["cs"] in cs_i: instr.append([e["t"], cs_i[e["cs"]], e["role"], e["text"]])
    count = [len(f) - 1 for f in frames]; busy = [f[0] for f, n in zip(frames, count) if n >= 0.55 * max(count)]
    loop = [busy[0], busy[-1]]; frames = [f for f in frames if loop[0] <= f[0] <= loop[1]]   # the sky fills up from empty: replay the busy part
    m, real = idx[brain]["metrics"], idx["REAL"]["metrics"]
    per = lambda x: 1000 * x["fuel_t"] / x["flights"]
    out = dict(brain=brain, day=real["day"], start_s=real["start_s"], step=frames[1][0] - frames[0][0], loop=loop,
               head=dict(flights=m["flights"], losses=m["losses"], sua=m["sua_infringements"], centers=len(owns),
                         positions=m.get("sup_max_positions", 0), fuel_vs_real=round(100 * (per(m) / per(real) - 1), 1)),
               cap=idx[brain]["cap"], units=units, flights=fl, frames=frames, positions=idx[brain]["positions"],
               fuel=idx[brain]["fuel"], fuel_b0=idx["B0"]["fuel"])
    (WEB / "live.json").write_text(json.dumps(out, separators=(",", ":")))
    (WEB / "live_instr.json").write_text(json.dumps(instr, separators=(",", ":"))); out["n_instr"] = len(instr)
    names = {f["properties"]["IDENT"]: f["properties"]["NAME"].title() + " Center" for o in owns.values() for f in o}
    feats = [dict(type="Feature", properties=dict(id=i, name=names[i]), geometry=f["geometry"]) for i, o in owns.items() for f in o]
    holes = [outer for i, o in owns.items() for f in o for outer in ([f["geometry"]["coordinates"][0]] if f["geometry"]["type"] == "Polygon"
                                                                        else [p[0] for p in f["geometry"]["coordinates"]])]
    mask = dict(type="Feature", properties=dict(mask=1), geometry=dict(type="Polygon", coordinates=[[[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]]] + holes))
    (WEB / "live_centers.json").write_text(json.dumps(dict(type="FeatureCollection", features=feats + [mask]), separators=(",", ":")))
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--brain", default="B3")
    o = build(ap.parse_args().brain)
    print(f"{len(o['flights'])} flights, {len(o['frames'])} frames, {o['n_instr']} instructions, loop {o['loop']} s; "
          f"web/live.json {(WEB / 'live.json').stat().st_size / 1e6:.1f} MB")
