"""Run a scenario headless: python3 run.py [--name demo] [--seed 0] [--readback-error 0.0]
Writes runs/<name>/{events.jsonl,metrics.json,replay.json} and web/replay.js (open web/index.html)."""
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

def metar(icao="KSAN"):
    m = json.loads((ROOT / "data" / f"{icao}_metar.json").read_text())[0]
    return int(m.get("wdir") or 0) if isinstance(m.get("wdir"), (int, float)) else 0, int(m.get("wspd") or 0), re.search(r"A(\d{4})", m["rawOb"]).group(1), m["rawOb"]

def pick_runway(w, wdir, wspd):
    if wspd < 3: return "27"          # calm: assume west flow (KSAN's prevailing); assumption, not from data
    return max(w.runways, key=lambda r: wspd * __import__("math").cos(__import__("math").radians(wdir - w.runways[r].heading)))

def run(name="demo", seed=0, readback_error=0.0, flights=FLIGHTS, icao="KSAN", max_t=3600, web=False):
    w = World(icao); wdir, wspd, alt, raw = metar(icao); rwy = pick_runway(w, wdir, wspd)
    sim = Sim(w, rwy, seed=seed, readback_error=readback_error, wind=(wdir, wspd), altimeter=alt)
    sim.controllers = [Approach(), Tower(), Ground(), Ramp()]
    for f in flights: sim.spawn(f["at"], {k: v for k, v in f.items() if k != "at"})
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
                  metrics=metrics)
    (out / "replay.json").write_text(json.dumps(replay, separators=(",", ":")))
    if web: (ROOT / "web" / "replay.js").write_text("window.REPLAY=" + json.dumps(replay, separators=(",", ":")) + ";")
    return sim, metrics

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--name", default="demo"); ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--readback-error", type=float, default=0.0); a = ap.parse_args()
    sim, m = run(a.name, a.seed, a.readback_error, web=True); print(json.dumps(m, indent=1))
