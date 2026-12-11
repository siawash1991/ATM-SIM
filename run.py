"""Run a scenario headless: python3 run.py [--name demo] [--seed 0] [--readback-error 0.0] [--enroute runs/er_b1_s0]
Writes runs/<name>/{events.jsonl,metrics.json,replay.json} and web/replay.js (open web/approach.html).
--enroute: the arrivals are the flights a Center run (python3 -m atmsim.ersim) handed off to this airport's TRACON."""
import argparse, json, re
from pathlib import Path
from atmsim.world import World, NM
from atmsim.sim import Sim
from atmsim.agents import Approach, Tower, Ground, Ramp

ROOT = Path(__file__).parent
# Synthetic arrival stream for Phase 0 (real ADS-B replay arrives in Phase 1). cat: H/M/L wake category.
FLIGHTS = [
    dict(cs="SWA1234", call="Southwest 1234", actype="B738", cat="M", vapp=135, dist_nm=24, offset_nm=2.0, alt=9000, spd=250, at=0),
    dict(cs="UAL789", call="United 789", actype="B789", cat="H", vapp=145, dist_nm=24, offset_nm=-1.0, alt=9000, spd=250, at=80),
    dict(cs="DAL456", call="Delta 456", actype="A321", cat="M", vapp=138, dist_nm=24, offset_nm=1.0, alt=9000, spd=250, at=170),
]

AIRLINE = {"SWA": "Southwest", "UAL": "United", "AAL": "American", "DAL": "Delta", "ASA": "Alaska", "SKW": "SkyWest", "JBU": "JetBlue", "NKS": "Spirit"}
VAPP = {"B738": ("M", 135), "A321": ("M", 138), "E175": ("M", 125), "B789": ("H", 145)}

def from_enroute(run_dir, icao="KSAN"):
    """Center -> TRACON hand-offs of one en-route run as Phase 0 arrivals. Times stay on the Center clock (t0 = first hand-off)."""
    ev = [json.loads(l) for l in (Path(run_dir) / "events.jsonl").read_text().splitlines()]
    hand = [e for e in ev if e["type"] == "handoff_tracon" and e["dest"] == icao]
    t0 = hand[0]["t"] if hand else 0
    return t0, [dict(cs=e["cs"], call=f"{AIRLINE.get(e['cs'][:3], e['cs'][:3])} {e['cs'][3:]}", actype=e["actype"], cat=VAPP[e["actype"]][0],
                     vapp=VAPP[e["actype"]][1], xy_nm=e["rel_nm"], alt=round(e["alt"], -2), spd=min(250, e["gs"]), at=e["t"] - t0) for e in hand]

def metar(icao="KSAN"):
    m = json.loads((ROOT / "data" / f"{icao}_metar.json").read_text())[0]
    return int(m.get("wdir") or 0) if isinstance(m.get("wdir"), (int, float)) else 0, int(m.get("wspd") or 0), re.search(r"A(\d{4})", m["rawOb"]).group(1), m["rawOb"]

def pick_runway(w, wdir, wspd):
    if wspd < 3: return "27"          # calm: assume west flow (KSAN's prevailing); assumption, not from data
    return max(w.runways, key=lambda r: wspd * __import__("math").cos(__import__("math").radians(wdir - w.runways[r].heading)))

def run(name="demo", seed=0, readback_error=0.0, flights=FLIGHTS, icao="KSAN", max_t=3600, web=False, t0=None, source="synthetic arrivals"):
    w = World(icao); wdir, wspd, alt, raw = metar(icao); rwy = pick_runway(w, wdir, wspd)
    sim = Sim(w, rwy, seed=seed, readback_error=readback_error, wind=(wdir, wspd), altimeter=alt)
    sim.controllers = [Approach(), Tower(), Ground(), Ramp()]
    for f in flights: sim.spawn(f["at"], {k: v for k, v in f.items() if k != "at"})
    max_t += max(f["at"] for f in flights)
    while not sim.done() and sim.t < max_t: sim.step()
    out = ROOT / "runs" / name; out.mkdir(parents=True, exist_ok=True)
    (out / "events.jsonl").write_text("\n".join(json.dumps(e) for e in sim.ev))
    metrics = dict(airport=icao, runway=rwy, seed=seed, readback_error=readback_error, metar=raw, **sim.summary())
    (out / "metrics.json").write_text(json.dumps(metrics, indent=1))
    rw = w.runways[rwy]; others = [r for r in w.runways.values() if r.ident != rwy]
    replay = dict(airport=w.name, runway=rwy, metar=raw, faf=[round(v) for v in sim.faf],
                  runways=[[round(r.thr[0]), round(r.thr[1]), round(r.point(r.length)[0]), round(r.point(r.length)[1]), r.ident] for r in (rw,)],
                  lines=[[k, [[round(x), round(y)] for x, y in pts]] for k, pts in w.lines],
                  stands=[[s["ref"], round(s["xy"][0]), round(s["xy"][1])] for s in w.stands.values() if s["ref"]],
                  frames=sim.frames, radio=sim.radio, events=[e for e in sim.ev if e["type"] in ("spawn", "touchdown", "vacated", "parked", "rejected", "go_around", "separation_loss", "wake_spacing_loss", "gate_assigned", "hearback_mismatch")],
                  metrics=metrics, t0=t0, source=source)
    (out / "replay.json").write_text(json.dumps(replay, separators=(",", ":")))
    if web: (ROOT / "web" / "replay.js").write_text("window.REPLAY=" + json.dumps(replay, separators=(",", ":")) + ";")
    return sim, metrics

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--name", default="demo"); ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--readback-error", type=float, default=0.0); ap.add_argument("--enroute", help="en-route run dir, e.g. runs/er_b1_s0")
    a = ap.parse_args()
    if a.enroute:
        t0, fl = from_enroute(a.enroute)
        src = f"arrivals handed off by Los Angeles Center ({Path(a.enroute).name})"
        sim, m = run(a.name if a.name != "demo" else "chain_" + Path(a.enroute).name, a.seed, a.readback_error, fl, web=True, t0=t0, source=src)
    else: sim, m = run(a.name, a.seed, a.readback_error, web=True)
    print(json.dumps(m, indent=1))
