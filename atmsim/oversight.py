"""Oversight agent: reads a finished Center run, finds incidents, explains each one and turns the serious ones into a
regression scenario (bench/regressions/) and a lesson for the facility (facilities/ZLA/lessons/).

It never changes a controller or the shield: a fix is proposed by a person (or a later agent) and must pass the benchmark,
regressions included, before it is merged. Room context: bench/CONTEXT.md.

Severity:  A = near mid-air collision (500 ft both ways)   B = loss of separation, hard-SUA infringement
           C = close call (kept 5 NM but came inside 6 NM at under 1000 ft)   D = no clean fix found, validator refusal (the
           safety net worked)

ponytail: the cause is a rule-based reading of the event log (what was said to whom, when), not a learned or LLM analysis."""
import datetime, json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
REGRESSIONS, LESSONS = ROOT / "bench" / "regressions", ROOT / "facilities" / "ZLA" / "lessons"
SEV = {"NMAC": "A", "LOS": "B", "SUA": "B", "CLOSE": "C", "UNRESOLVED": "D", "REJECTED": "D"}
LOOKBACK_S = 180                                        # an instruction this soon before the onset is a likely trigger
PHASE = {"C": "climbing", "D": "descending", "R": "level", "H": "holding"}


def cause(ev, a, b, t0):
    """Plain-language cause for a pair event that began at t0, from what the controllers said and thought before it."""
    said = [e for e in ev if e["type"] == "instr" and e["cs"] in (a, b) and t0 - LOOKBACK_S <= e["t"] <= t0]
    thought = [e for e in ev if e["type"] == "think" and t0 - 600 <= e["t"] <= t0 and set(e.get("cs", [])) & {a, b}]
    if said:
        e = said[-1]; who = next((h["text"].split(":")[0] for h in thought if h["t"] == e["t"] and e["cs"] in h.get("cs", [])
                                   and h["text"].split(":")[0] in ("Policy", "Shield")), "Controller")
        return "instruction", f'{who} said "{e["text"]}" {t0 - e["t"]} s before (sector {e["role"]})'
    if any(e["type"] == "unresolved" and {e["a"], e["b"]} == {a, b} and t0 - 600 <= e["t"] <= t0 for e in ev):
        return "no_fix", "the probe predicted it but no clean option was found"
    if any(h["text"].startswith(("Probe:", "Shield:")) and {a, b} <= set(h.get("cs", [])) for h in thought):
        return "fix_did_not_hold", "the probe predicted it and a fix was given, but the pair still came close"
    return "not_predicted", "the probe did not predict it (prediction error: speed, climb or descent model)"


def review(ev):
    """Incidents in one run's event list, most severe first."""
    out = []
    for e in ev:
        k = {"nmac": "NMAC", "separation_loss": "LOS", "sua_infringement": "SUA", "close_call": "CLOSE", "unresolved": "UNRESOLVED", "rejected": "REJECTED"}.get(e["type"])
        if not k: continue
        i = dict(kind=k, sev=SEV[k], t=e["t"], cs=[e[c] for c in ("a", "b", "cs") if c in e])
        if k in ("NMAC", "LOS", "CLOSE"):
            t0 = e.get("start", e["t"]); i.update(nm=e["nm"], ft=e["ft"], ph=e.get("ph", ""), sec=e.get("sec", []))
            i["cause"], i["why"] = cause(ev, e["a"], e["b"], t0)
        elif k == "SUA": i.update(sua=e["sua"], cause="sua", why=f'entered {e["sua"]}')
        elif k == "REJECTED": i.update(cause="caught", why=f'validator refused {e["itype"]}: {e["reason"]}')
        else: i.update(cause="no_fix", why="no clean option this probe cycle (retried)")
        out.append(i)
    if any(i["kind"] == "UNRESOLVED" for i in out):                 # retries of the same pair: one line, with a count
        seen, keep = {}, []
        for i in out:
            k = (i["kind"], tuple(sorted(i["cs"])))
            if i["kind"] == "UNRESOLVED" and k in seen: seen[k]["n"] = seen[k].get("n", 1) + 1; continue
            seen[k] = i; keep.append(i)
        out = keep
    return sorted(out, key=lambda i: (i["sev"], i["t"]))


def line(i):
    who = " / ".join(i["cs"]); t = f'{i["t"] // 3600:02d}:{i["t"] // 60 % 60:02d}:{i["t"] % 60:02d}'
    geo = f' {i["nm"]} NM, {i["ft"]} ft' if "nm" in i else ""
    ph = (" (" + ", ".join(PHASE.get(c, c) for c in i["ph"]) + ")") if i.get("ph") else ""
    return f'{i["sev"]} {i["kind"]:<10} {t} {who}{geo}{ph}: {i["why"]}' + (f' (x{i["n"]})' if i.get("n") else "")


def report(incidents, title):
    n = {s: sum(i["sev"] == s for i in incidents) for s in "ABCD"}
    head = f"# Oversight: {title}\n\nA (NMAC) {n['A']} · B (loss, SUA) {n['B']} · C (close call) {n['C']} · D (no fix, refused) {n['D']}\n"
    return head + ("\n```\n" + "\n".join(line(i) for i in incidents) + "\n```\n" if incidents else "\nNo incidents.\n")


def file_incidents(incidents, entrant, track, seed, n, minutes, region="ZLA", peak=False, supervisor=False):
    """Severity A/B: one regression scenario per traffic sample, one lesson per incident. Returns the regression id or None."""
    bad = [i for i in incidents if i["sev"] in "AB"]
    if not bad: return None
    rid = f"{track}-s{seed}-n{n}-m{minutes}" + ("" if region == "ZLA" else f"-{region.lower()}")
    REGRESSIONS.mkdir(parents=True, exist_ok=True); LESSONS.mkdir(parents=True, exist_ok=True)
    p = REGRESSIONS / f"{rid}.json"
    reg = json.loads(p.read_text()) if p.exists() else dict(id=rid, seed=seed, n=n, minutes=minutes, found=[],
                                                             **({"region": region, "peak": peak, "supervisor": supervisor} if region != "ZLA" else {}))
    for i in bad:
        f = dict(by=entrant, date=str(datetime.date.today()), **{k: i[k] for k in ("kind", "t", "cs", "cause", "why")})
        if not any(g["by"] == entrant and g["t"] == i["t"] and g["cs"] == i["cs"] for g in reg["found"]): reg["found"].append(f)
        sec = (i.get("sec") or [""])[0]; where = LESSONS.parent.parent / sec.split(":")[0] / "lessons" if ":" in sec else LESSONS
        where.mkdir(parents=True, exist_ok=True)                    # a WEST incident goes to the Center where it happened
        tail = f'{entrant.lower()}-{rid}-{"-".join(i["cs"]).lower()}.md'; lp = where / f"{datetime.date.today()}-{tail}"
        if not any(LESSONS.parent.parent.glob(f"*/lessons/*-{tail}")):          # one lesson per incident, whatever day it was first filed
            lp.write_text(f"# {i['kind']} {' / '.join(i['cs'])} under {entrant}\n\n- Status: open. A fix needs a proposal, a passing "
                          f"benchmark (this regression included) and a person's approval.\n- Traffic: `{rid}` (seed {seed}, {n} flights in "
                          f"{minutes} min), regression `bench/regressions/{rid}.json`\n- What: {line(i)}\n- Cause class: `{i['cause']}`\n")
    p.write_text(json.dumps(reg, indent=1)); return rid


if __name__ == "__main__":
    import argparse
    from .ersim import run, BRAINS
    from .enroute import EnRoute
    ap = argparse.ArgumentParser(description="Run one brain on one traffic sample and print the oversight report")
    ap.add_argument("--brain", default="b1"); ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--n", type=int, default=60); ap.add_argument("--minutes", type=int, default=90)
    ap.add_argument("--write", action="store_true", help="file A/B incidents as a regression scenario and lessons")
    a = ap.parse_args()
    from .b2 import B2, B2NoShield
    from .b3 import B3
    brains = {**BRAINS, "b2": B2, "b3": B3, "b2_noshield": B2NoShield}
    sim = run(EnRoute("ZLA"), brains[a.brain](), a.seed, a.n, a.minutes); inc = review(sim.ev)
    print(report(inc, f"{a.brain.upper()}, seed {a.seed}, {a.n} flights in {a.minutes} min"))
    if a.write: print("filed:", file_incidents(inc, a.brain.upper(), "adhoc", a.seed, a.n, a.minutes))
