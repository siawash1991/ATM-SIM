"""Fuel flow from a table built with OpenAP (Sun, Hoekstra, Ellerbroek 2020, TU Delft; LGPL-3.0), so the simulator stays
standard-library Python. The table is atmsim/fuel_openap.json; rebuild it (needs openap in .venv, optional):

    .venv/bin/python -m atmsim.fuel

Per type: fuel flow in kg/h by altitude (every 1000 ft, 0-45,000) x true airspeed (every 20 kt, 140-540) x phase
(C climb at the simulator's climb rate for that altitude, R level, D idle-path descent at 2300 fpm). The simulator flies
ground speed = true airspeed (no wind), so its ground speed is used as TAS. Holding is flown as level flight at holding speed.

ponytail: one reference mass per type (empty weight + 60 % of the way to maximum take-off weight) for the whole flight;
no bank in turns or holds, no wind, no temperature deviation. Good for comparing brains on the same traffic, not for an
absolute fuel figure for a real flight. Mass evolution (fuel burned) and wind when the comparisons need them."""
import json
from pathlib import Path

TABLE = Path(__file__).with_name("fuel_openap.json")
OPENAP = {"B738": "b738", "A321": "a321", "E175": "e75l", "B789": "b789"}   # simulator type -> OpenAP type (E75L = E175)
ALTS = list(range(0, 46000, 1000))
TAS = list(range(140, 541, 20))
ROD_FPM = 2300.0

_T = json.loads(TABLE.read_text()) if TABLE.exists() else None


def kg_per_h(actype, alt, tas, phase):
    """Bilinear in altitude and airspeed, clamped to the table edges. phase: C, R, D (H = holding, flown level)."""
    t = _T["types"][actype]["CRDR"["CRDH".index(phase)]]
    a = min(max(alt, ALTS[0]), ALTS[-1]); v = min(max(tas, TAS[0]), TAS[-1])
    i = min(int(a // 1000), len(ALTS) - 2); j = min(int((v - TAS[0]) // 20), len(TAS) - 2)
    u, w = (a - ALTS[i]) / 1000, (v - TAS[j]) / 20
    return (t[i][j] * (1 - u) * (1 - w) + t[i + 1][j] * u * (1 - w) + t[i][j + 1] * (1 - u) * w + t[i + 1][j + 1] * u * w)


def build():
    from openap import prop, FuelFlow                              # optional dependency, only to rebuild the table
    from .ersim import roc
    out = {}
    for sim_t, ap_t in OPENAP.items():
        a = prop.aircraft(ap_t); m = a["oew"] + 0.6 * (a["mtow"] - a["oew"]); ff = FuelFlow(ap_t)
        def row(alt, vs): return [max(50.0, round(float(ff.enroute(m, v, alt, vs)) * 3600, 1)) for v in TAS]
        out[sim_t] = dict(openap=ap_t, mass_kg=round(m), C=[row(h, roc(h)) for h in ALTS], R=[row(h, 0) for h in ALTS], D=[row(h, -ROD_FPM) for h in ALTS])
    from importlib.metadata import version
    TABLE.write_text(json.dumps(dict(source=f"OpenAP {version('openap')} FuelFlow.enroute (LGPL-3.0, https://openap.dev)",
                                     units="kg/h", alts_ft=ALTS, tas_kt=TAS, types=out), separators=(",", ":")))
    print("wrote", TABLE, {k: v["mass_kg"] for k, v in out.items()})


if __name__ == "__main__":
    build()
    _T = json.loads(TABLE.read_text())
    assert abs(kg_per_h("B738", 35000, 460, "R") - _T["types"]["B738"]["R"][35][(460 - 140) // 20]) < 1e-6   # a grid point
    assert kg_per_h("B738", 5000, 250, "C") > kg_per_h("B738", 5000, 250, "R") > kg_per_h("B738", 5000, 250, "D")
    print("B738 FL350 450 kt level:", round(kg_per_h("B738", 35000, 450, "R")), "kg/h")
