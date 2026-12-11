"""ATM-Bench: every entrant (a Center brain) flies the same fixed traffic samples; oversight scores each run.

Tracks
  tactical     12 held-out samples, 60 flights in 90 min (never used for tuning or training)
  stress        4 samples, 100 flights in 60 min (about 2.5 times the tactical density)
  west          4 samples, 150 flights in 180 min over three Centers (ZLA, ZOA, ZAB), demand peaking mid-window, with the
               sector supervisor opening and closing positions (v0.3)
  regressions  every traffic sample on which some entrant once had a severity A/B incident (bench/regressions/*.json)

Ranking, per track and overall: safety first (near mid-air collisions + losses of separation + hard-SUA infringements,
fewer is better), then fuel per flight. Everything else is reported, not scored. An entrant is any class with
`act(sim)`, run as `python3 -m atmsim.bench --entrant NAME=module:Class`. Room context: bench/CONTEXT.md.

ponytail: one ARTCC (ZLA), synthetic traffic, 16 + k samples; differences of a few events are within noise."""
import importlib, json, pathlib, time
from multiprocessing import Pool
from .oversight import ROOT, REGRESSIONS, review, file_incidents, report

TRACKS = {"tactical": dict(seeds=list(range(1000, 1012)), n=60, minutes=90),
          "stress": dict(seeds=list(range(2000, 2004)), n=100, minutes=60),
          "west": dict(seeds=list(range(3000, 3004)), n=150, minutes=180, region="WEST", peak=True, supervisor=True)}
ENTRANTS = {"B0": "atmsim.ersim:B0", "B1": "atmsim.ersim:B1", "B2": "atmsim.b2:B2", "B3": "atmsim.b3:B3", "B2-noshield": "atmsim.b2:B2NoShield",
            "T0": "atmsim.textbrain:TextBrain"}
ABLATION = {"B2-noshield"}                     # reported, never files regressions (it is expected to fail safety)
DESC = {"B0": "today's sector controllers (scripted)", "B1": "one planner over every flight (algorithmic)",
        "B2": "learned policy, imitation + DAgger, behind the safety shield", "B3": "B2 fine-tuned by PPO, behind the safety shield",
        "B2-noshield": "ablation: B2 with the shield removed",
        "T0": "text adapter with a scripted text model (the baseline for language-model entrants), behind the safety shield"}
_ER = None


def load(spec):
    mod, cls = spec.split(":"); return getattr(importlib.import_module(mod), cls)


def one(job):
    """Run one entrant on one traffic sample; return its metrics and incidents."""
    global _ER
    from .ersim import run
    from .enroute import EnRoute
    name, spec, track, seed, n, minutes, *opt = job
    region, peak, sup = (opt + ["ZLA", False, False])[:3] if opt else ("ZLA", False, False)
    _ER = _ER if _ER and _ER.artcc == region else EnRoute(region); t0 = time.time()
    br = load(spec)(); sim = run(_ER, br, seed, n, minutes, peak=peak, supervisor=sup); m = sim.summary(); inc = review(sim.ev)
    m.update(getattr(br, "b2", {}))
    return dict(entrant=name, track=track, seed=seed, n=n, minutes=minutes, region=region, peak=peak, m=m, inc=inc, s=round(time.time() - t0, 1))


def regressions():
    return [json.loads(p.read_text()) for p in sorted(REGRESSIONS.glob("*.json"))]


def score(rows):
    """Totals over the runs of one entrant on one track -> the leaderboard numbers."""
    T = lambda k: sum(r["m"].get(k, 0) for r in rows)
    F = max(1, T("flights")); cnt = lambda s: sum(i["sev"] == s for r in rows for i in r["inc"])
    nmac = sum(i["kind"] == "NMAC" for r in rows for i in r["inc"])
    return dict(runs=len(rows), flights=T("flights"), completed=T("completed"), safety=nmac + T("losses") + T("sua_infringements"),
                nmac=nmac, losses=T("losses"), sua=T("sua_infringements"), close_calls=cnt("C"), no_fix=sum(i.get("n", 1) for r in rows for i in r["inc"] if i["kind"] == "UNRESOLVED"),
                rejections=T("rejections"), mit_violations=T("mit_violations"),
                arrival_alt_ok=round(100 * T("arrival_alt_ok") / max(1, T("arrivals")), 1),
                fuel_kg=round(1000 * T("fuel_t") / F), track_ratio=round(T("flown_nm") / max(1, T("great_circle_nm")), 3),
                hold_min=round(T("hold_min") / F, 2), delay_min=round((T("entry_delay_min") + T("release_delay_min")) / F, 2),
                instr=round((T("instructions") + T("handoffs")) / F, 2),
                center_handoffs=round(T("center_handoffs") / F, 2), freq_changes=round(T("freq_changes") / F, 2),
                positions_max=max((r["m"].get("sup_max_positions", 0) for r in rows), default=0),
                position_hours=round(T("sup_position_min") / 60 / max(1, len(rows)), 1), over_cap_min=round(T("sup_over_cap_min") / max(1, len(rows)), 1))


def main(entrants, jobs=8, write=True):
    regs = regressions()
    work = [(e, s, tr, seed, c["n"], c["minutes"], c.get("region", "ZLA"), c.get("peak", False), c.get("supervisor", False))
            for tr, c in TRACKS.items() for seed in c["seeds"] for e, s in entrants.items()]
    work += [(e, s, "regressions", r["seed"], r["n"], r["minutes"], r.get("region", "ZLA"), r.get("peak", False), r.get("supervisor", False))
             for r in regs for e, s in entrants.items()]
    work.sort(key=lambda w: -w[4] * w[4] / w[5])                    # heaviest first, for the pool
    t0 = time.time()
    with Pool(jobs) as p: res = p.map(one, work, chunksize=1)
    filed = set()
    if write:
        for r in res:
            if r["entrant"] not in ABLATION and r["track"] != "regressions":
                c = TRACKS[r["track"]]
                rid = file_incidents(r["inc"], r["entrant"], r["track"], r["seed"], r["n"], r["minutes"],
                                     **({k: c[k] for k in ("region", "peak", "supervisor") if k in c}))
                if rid: filed.add(rid)
    board = {tr: {e: score([r for r in res if r["entrant"] == e and r["track"] == tr]) for e in entrants}
             for tr in [*TRACKS, *(["regressions"] if regs else [])]}
    overall = {e: dict(safety=sum(board[tr][e]["safety"] for tr in board), fuel_kg=board["tactical"][e]["fuel_kg"]) for e in entrants}
    rank = sorted(entrants, key=lambda e: (overall[e]["safety"], overall[e]["fuel_kg"]))
    for r in regs:                                                   # per regression sample: safety events of each entrant
        r["result"] = {x["entrant"]: score([x])["safety"] for x in res if x["track"] == "regressions"
                       and (x["seed"], x["n"], x["minutes"], x["region"]) == (r["seed"], r["n"], r["minutes"], r.get("region", "ZLA"))}
    worst = {e: [dict(track=r["track"], seed=r["seed"], **i) for r in res if r["entrant"] == e for i in r["inc"] if i["sev"] in "ABC"][:40] for e in entrants}
    out = dict(version="0.3", date=time.strftime("%Y-%m-%d"), minutes=round((time.time() - t0) / 60, 1), tracks={**TRACKS, "regressions": [r["id"] for r in regs]},
               entrants={e: dict(spec=entrants[e], desc=DESC.get(e, entrants[e]), ablation=e in ABLATION) for e in entrants},
               board=board, overall=overall, rank=rank, incidents=worst, regressions=regs, filed=sorted(filed))
    if write:
        (ROOT / "bench" / "results.json").write_text(json.dumps(out, indent=1))
        (ROOT / "web" / "bench.js").write_text("window.BENCH=" + json.dumps(out, separators=(",", ":")) + ";\n")
        (ROOT / "bench" / "LEADERBOARD.md").write_text(markdown(out))
    return out


WEST_COLS = [("center_handoffs", "Center-to-Center hand-offs per flight"), ("freq_changes", "Frequency changes per flight"),
             ("positions_max", "Most positions open at once"), ("position_hours", "Position-hours staffed per sample"),
             ("over_cap_min", "Position-minutes over 12 aircraft per sample")]


def markdown(out):
    cols = [("safety", "Safety events (NMAC + LoS + SUA)"), ("close_calls", "Close calls"), ("no_fix", "Probe cycles with no clean fix"),
            ("mit_violations", "MIT violations"), ("arrival_alt_ok", "Arrivals at altitude (%)"), ("fuel_kg", "Fuel (kg per flight)"),
            ("track_ratio", "Track / great-circle"), ("hold_min", "Holding (min per flight)"), ("delay_min", "Upstream delay (min per flight)"),
            ("instr", "Instructions per flight")]
    s = [f"# ATM-Bench v{out['version']} leaderboard ({out['date']})\n", "Rank: fewest safety events over all tracks, then fuel per flight on tactical.\n",
         "| Rank | Entrant | Safety events, all tracks | Fuel, tactical (kg per flight) |", "|---|---|---|---|"]
    s += [f"| {k + 1} | {e}{' (ablation)' if out['entrants'][e]['ablation'] else ''} | {out['overall'][e]['safety']} | {out['overall'][e]['fuel_kg']} |" for k, e in enumerate(out["rank"])]
    for tr, b in out["board"].items():
        c = out["tracks"][tr]
        s += ["", f"## {tr}: " + (f"{len(c['seeds'])} samples, {c['n']} flights in {c['minutes']} min" + (f", {c['region']}" if c.get("region") else "") if isinstance(c, dict) else f"{len(c)} samples"), "",
              "| Metric | " + " | ".join(out["rank"]) + " |", "|---|" + "---|" * len(out["rank"])]
        s += [f"| {name} | " + " | ".join(str(b[e][k]) for e in out["rank"]) + " |" for k, name in cols]
        if tr == "west": s += [f"| {name} | " + " | ".join(str(b[e][k]) for e in out["rank"]) + " |" for k, name in WEST_COLS]
    return "\n".join(s) + "\n"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--entrant", action="append", default=[], metavar="NAME=module:Class", help="add an entrant (repeatable)")
    ap.add_argument("--only", nargs="*", help="run only these entrants"); ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--dry", action="store_true", help="do not write results, regressions or lessons")
    a = ap.parse_args()
    ents = dict(ENTRANTS, **dict(e.split("=", 1) for e in a.entrant))
    if a.only: ents = {k: v for k, v in ents.items() if k in a.only}
    out = main(ents, a.jobs, not a.dry)
    print(markdown(out)); print(f"{out['minutes']} min; regressions filed: {out['filed'] or 'none'}")
