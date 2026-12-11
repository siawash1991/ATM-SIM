"""Real traffic (v0.4): one day of adsb.lol ADS-B history (ODbL, data/adsblol/, never committed) -> the airliner legs that
fly through a region -> a scenario of those flights for ErSim, plus the as-flown baseline over the same Center segments.

  python3 -m atmsim.adsb extract            # stream the tar parts once, keep the WEST airliner legs (a few minutes)
  python3 -m atmsim.adsb run --brain all    # replay the busiest 3 h with each brain, compare with the real flights

ponytail: airliners only (jets mapped to the four sim types), no wind in the sim; the real flights' fuel uses the same
OpenAP table with their reported true airspeed. A flight is one leg: a "new leg" flag or a gap over 30 min splits it."""
import gzip, json, math, pathlib, re, sys, tarfile
from .enroute import EnRoute, inside, path_hits, HARD_SUA
from .ersim import TYPES, TRACON_NM, SEP_NM, SEP_FT
from .fuel import kg_per_h

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "adsblol"
# real ICAO type -> sim type (nearest by size and speed); everything else (turboprops, business jets, GA) is left out
TYPEMAP = {**dict.fromkeys("B737 B738 B739 B38M B39M B37M A319 A320 A20N A318 BCS1 BCS3 MD82 MD83 MD88 MD90 B712 B734 B733".split(), "B738"),
           **dict.fromkeys("A321 A21N B752 B753".split(), "A321"),
           **dict.fromkeys("E170 E75L E75S E190 E195 E290 E295 CRJ7 CRJ9 CRJX CRJ2".split(), "E175"),
           **dict.fromkeys("B762 B763 B764 B772 B773 B77L B77W B788 B789 B78X A332 A333 A338 A339 A343 A346 A359 A35K A388 B744 B748 MD11".split(), "B789")}
CS = re.compile(r"^[A-Z]{3}\d")                  # airline callsign (ICAO designator + number)
BOX = {"WEST": (29.5, 43.0, -127.0, -101.0), "CONUS": (23.0, 50.5, -128.0, -65.0)}     # lat/lon prefilter; the Center boundaries decide


class Cat:
    """The release is one tar split in parts (.tar.aa, .tar.ab): read them as one stream."""
    def __init__(self, paths): self.fs = [open(p, "rb") for p in paths]
    def read(self, n=-1):
        out = b""
        while self.fs and (n < 0 or len(out) < n):
            b = self.fs[0].read(-1 if n < 0 else n - len(out))
            if not b: self.fs.pop(0).close()
            out += b
        return out


def legs_of(d, box):
    """Split one aircraft's day into legs; keep airliner legs that reach FL180 inside the box."""
    st = TYPEMAP.get(d.get("t"))
    if not st: return []
    out, cur, cs, t_last = [], [], None, None
    def close():
        if cur and cs and CS.match(cs) and max(p[3] for p in cur) >= 18000 and any(box[0] <= p[1] <= box[1] and box[2] <= p[2] <= box[3] for p in cur):
            up = [i for i, p in enumerate(cur) if p[3] >= 1500]                  # drop gate and taxi time at both ends
            out.append(dict(icao=d["icao"], cs=cs, t=d["t"], st=st, pts=cur[max(0, up[0] - 1):up[-1] + 2]))
    landed = False
    for p in d["trace"]:
        t = d["timestamp"] + p[0]
        alt = 0 if p[3] == "ground" else p[3]
        if alt is None or p[1] is None: continue
        ground = alt < 1500 and (p[4] or 0) < 60
        if cur and (p[6] & 2 or t - t_last > 1800 or landed and not ground): close(); cur, cs = [], None
        landed = (landed or ground and max(q[3] for q in cur) > 5000) if cur else False   # a stop on the ground ends the leg
        a = p[8] or {}
        if a.get("flight", "").strip(): cs = a["flight"].strip()
        if not cur or t - cur[-1][0] >= 30 or p is d["trace"][-1]:          # one point per 30 s
            cur.append([round(t), round(p[1], 4), round(p[2], 4), int(alt), round(p[4] or 0), a.get("tas") or 0])
        t_last = t
    close()
    return out


def extract(day="2026.12.09", region="WEST"):
    parts = sorted(RAW.glob(f"v{day}-planes-readsb-prod-0.tar.*"))
    assert parts, f"no tar parts for {day} in {RAW}"
    box, legs, n = BOX[region], [], 0
    tar = tarfile.open(fileobj=Cat(parts), mode="r|")
    for m in tar:
        if not m.isfile() or "trace_full" not in m.name: continue
        b = tar.extractfile(m).read(); n += 1
        if b[:2] == b"\x1f\x8b": b = gzip.decompress(b)
        legs += legs_of(json.loads(b), box)
        if n % 20000 == 0: print(f"{n} aircraft, {len(legs)} legs", file=sys.stderr)
    er = EnRoute(region)
    legs = [L for L in legs if any(er.in_center(er.xy(p[2], p[1])) for p in L["pts"] if p[3] >= 10000)]
    out = RAW / f"{region}_{day}.json.gz"
    out.write_bytes(gzip.compress(json.dumps(dict(day=day, region=region, aircraft=n, legs=legs), separators=(",", ":")).encode()))
    print(f"{n} aircraft in the day, {len(legs)} airliner legs through {region} -> {out}")
    return out


def load(region="WEST", day="2026.12.09"):
    return json.loads(gzip.decompress((RAW / f"{region}_{day}.json.gz").read_bytes()))


def rdp(pts, tol):
    """Ramer-Douglas-Peucker: the flown track as a route of a few waypoints (drops the small vectors and wiggles)."""
    def off(p, a, b):
        L = math.dist(a, b)
        return math.dist(p, a) if L == 0 else abs((b[0] - a[0]) * (a[1] - p[1]) - (a[0] - p[0]) * (b[1] - a[1])) / L
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        k = max(range(a + 1, b), key=lambda i: off(pts[i], pts[a], pts[b]), default=None)
        if k is not None and off(pts[k], pts[a], pts[b]) > tol: keep.add(k); stack += [(a, k), (k, b)]
    return [pts[i] for i in sorted(keep)]


def airport_at(er, p, alt):
    """The airport a low point sits on (within 10 NM), if any."""
    if alt > 3000: return None
    k = min(er.airports, key=lambda a: math.dist(er.airports[a]["xy"], p))
    return k if math.dist(er.airports[k]["xy"], p) < 10 else None


def real_fuel(st, seg):
    """As flown: the same OpenAP table, with the reported true airspeed (ground speed when TAS is missing)."""
    kg = 0.0
    for p, q in zip(seg, seg[1:]):
        dt = q[0] - p[0]
        if dt <= 0: continue
        vs = (q[2] - p[2]) / dt * 60
        kg += kg_per_h(st, (p[2] + q[2]) / 2, p[4] or p[3], "C" if vs > 300 else "D" if vs < -300 else "R") * dt / 3600
    return kg


def scenario(er, data, start, hours):
    """Real flights whose Center segment starts in [start, start + hours): real callsign, type, time, entry point and
    altitude, cruise level = highest level flown, route = the flown track simplified to 2 NM. Returns (specs, real)."""
    out, real, used = [], {}, set()
    for L in data["legs"]:
        P = [(p[0], er.xy(p[2], p[1]), p[3], p[4], p[5]) for p in L["pts"]]       # t, xy, alt, gs, tas
        o, d = airport_at(er, P[0][1], P[0][2]), airport_at(er, P[-1][1], P[-1][2])
        own = [i for i, p in enumerate(P) if er.in_center(p[1]) and not any(a and math.dist(p[1], er.airports[a]["xy"]) < TRACON_NM for a in (o, d))]
        if len(own) < 2 or not 0 <= P[own[0]][0] - start < hours * 3600: continue
        seg = P[own[0]:own[-1] + 1]
        path = rdp([p[1] for p in seg], 2.0)
        lo, hi = min(p[2] for p in seg), max(p[2] for p in seg)
        if set(er.sua_hits(path, lo, hi)) - set(er.sua_hits([p[1] for p in seg], lo, hi)):
            path = rdp([p[1] for p in seg], 0.25)      # the 2 NM cut clips an area the flight never crossed (SWA2748, W-532E)
        nm = sum(math.dist(p[1], q[1]) for p, q in zip(seg, seg[1:]))
        if len(path) < 2 or nm < 20: continue
        cs = L["cs"]
        while cs in used: cs += "+"                                             # same callsign flown twice in the window
        used.add(cs)
        rfl = min(round(max(p[2] for p in seg), -3), TYPES[L["st"]][3])
        out.append(dict(at=round(seg[0][0] - start), cs=cs, actype=L["st"], orig=o or "entry", dest=d or "exit", path=path, rfl=rfl,
                        alt=max(2000, min(seg[0][2], rfl)), arr=bool(d and math.dist(path[-1], er.airports[d]["xy"]) < TRACON_NM + 10),
                        dep=bool(o and math.dist(path[0], er.airports[o]["xy"]) < TRACON_NM + 10), real_type=L["t"]))
        real[cs] = dict(nm=nm, min=(seg[-1][0] - seg[0][0]) / 60, kg=real_fuel(L["st"], seg), gc=math.dist(path[0], path[-1]),
                        track=[(p[0] - start, p[1], p[2], p[3]) for p in seg])
    return sorted(out, key=lambda s: s["at"]), real


def cold_sua(er, real):
    """Hard SUA that real flights flew through (a track segment inside or across it, between its floor and ceiling): it
    was not active that day. Segments, not only samples: SWA2748 cut a corner of W-532E between two reports.
    ponytail: no NOTAM or schedule feed; the flown tracks are the evidence. Areas nobody entered stay active."""
    cold = set()
    for r in real.values():
        pts, alts = [q[1] for q in r["track"]], [q[2] for q in r["track"]]
        hit = set(er.sua_hits(pts, min(alts), max(alts))) - cold
        for s in (s for s in er.sua if s["name"] in hit):                     # names repeat (one per part)
            if any(s["floor"] <= max(a0, a1) and min(a0, a1) < s["ceil"] and any(path_hits([p, q], poly) for poly in s["polys"])
                   for p, q, a0, a1 in zip(pts, pts[1:], alts, alts[1:])): cold.add(s["name"])
    return cold


def day_world(region, data, start, hours):
    """The region as it was that day: SUA the real traffic used is taken as inactive. Returns (er, specs, real, cold)."""
    er = EnRoute(region); specs, real = scenario(er, data, start, hours); cold = cold_sua(er, real)
    er.sua = [s for s in er.sua if s["name"] not in cold]
    return er, specs, real, cold


def busiest(er, data, hours=3):
    """Start (epoch s, on the hour) of the window with the most new legs. Legs already airborne at midnight UTC start
    with the file, not with a real entry, so they do not count."""
    day0 = min(L["pts"][0][0] for L in data["legs"]) // 86400 * 86400
    ts = [L["pts"][0][0] for L in data["legs"] if not (L["pts"][0][0] - day0 < 600 and L["pts"][0][3] > 3000)]
    return max(range(day0, day0 + 86400 - hours * 3600 + 1, 3600), key=lambda s: sum(s <= t < s + hours * 3600 for t in ts))


def real_proximity(real, er, step=20, fl=24000):
    """Pairs of real flights inside 5 NM and 800 ft, both at or above FL240 inside our Center segments (en route, where
    5 NM applies). 800, not 1000: aircraft on adjacent levels report 930-990 ft apart (25 ft steps, altimetry tolerance).
    A sanity check of the data and of our airspace model, not a finding about real controllers. Distances as flown (er.true_nm)."""
    G = SEP_NM + 1                                                    # grid cell: covers the projection's stretch (up to 2 %)
    end = max(r["track"][-1][0] for r in real.values()); pairs = {}
    for t in range(0, int(end) + 1, step):
        cell = {}
        for cs, r in real.items():
            tr = r["track"]
            if not tr[0][0] <= t <= tr[-1][0]: continue
            j = next(i for i in range(1, len(tr)) if tr[i][0] >= t); p, q = tr[j - 1], tr[j]
            u = (t - p[0]) / max(q[0] - p[0], 1e-9)
            x, y, alt = p[1][0] + (q[1][0] - p[1][0]) * u, p[1][1] + (q[1][1] - p[1][1]) * u, p[2] + (q[2] - p[2]) * u
            if alt >= fl: cell.setdefault((int(x // G), int(y // G)), []).append((cs, x, y, alt))
        for (cx, cy), A in cell.items():
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for a in A:
                        for b in cell.get((cx + dx, cy + dy), []):
                            if a[0] < b[0] and abs(a[3] - b[3]) < SEP_FT - 200 and (nm := er.true_nm(a[1:3], b[1:3])) < SEP_NM:
                                k = (a[0], b[0])
                                if k not in pairs or nm < pairs[k]["nm"]: pairs[k] = dict(t=t, nm=round(nm, 2), ft=round(abs(a[3] - b[3])))
    return pairs


def as_flown(er, specs, real, prox, day, start, every):
    """The real flights as one more "brain" for the map: frames from the ADS-B tracks, sectors as the sim names them."""
    from types import SimpleNamespace
    from .ersim import ErSim
    sim, frames, sec = ErSim(er, 0), [], {}
    end = max(r["track"][-1][0] for r in real.values())
    for t in range(0, int(end) + every, every):
        fr = [t]
        for cs, r in real.items():
            tr = r["track"]
            if not tr[0][0] <= t <= tr[-1][0]: continue
            j = next(i for i in range(1, len(tr)) if tr[i][0] >= t); p, q = tr[j - 1], tr[j]
            u = (t - p[0]) / max(q[0] - p[0], 1e-9); x, y = p[1][0] + (q[1][0] - p[1][0]) * u, p[1][1] + (q[1][1] - p[1][1]) * u
            alt = p[2] + (q[2] - p[2]) * u; vs = (q[2] - p[2]) / max(q[0] - p[0], 1e-9) * 60
            sec[cs] = sim.sector_of(SimpleNamespace(x=x, y=y, alt=alt, sector=sec.get(cs, "")))
            fr.append([cs, round(x, 1), round(y, 1), round(alt / 100), round(p[3]), round(math.degrees(math.atan2(q[1][0] - p[1][0], q[1][1] - p[1][1])) % 360),
                       "C" if vs > 300 else "D" if vs < -300 else "R", sec[cs]])
        frames.append(fr)
    m = dict(day=day.replace(".", "-"), start_s=start % 86400, flights=len(real), fuel_t=round(sum(r["kg"] for r in real.values()) / 1000, 2), flown_nm=round(sum(r["nm"] for r in real.values())),
             time_min=round(sum(r["min"] for r in real.values()), 1), close_pairs_fl240=len(prox))
    return dict(frames=frames, events=[], region=er.artcc, positions=None, cap=None, metrics=m, brain="REAL", incidents=[],
                routes={s["cs"]: [[round(p[0], 1), round(p[1], 1)] for p in s["path"]] for s in specs})


def run(er, brain, specs, supervisor=True):
    from .ersim import ErSim, Supervisor
    sim = ErSim(er, 0); sim.brain = brain
    if supervisor: sim.supervisor = Supervisor(sim)
    for s in specs: sim.add(dict(s))
    max_t = max(s["at"] for s in specs) + 4 * 3600
    while not sim.finished() and sim.t < max_t: sim.step()
    return sim


def versus(sim, real):
    """Per-flight totals over the flights the sim completed, next to the same flights as really flown."""
    fs = [f for f in sim.fl.values() if f.done and f.cs in real]; n = max(1, len(fs))
    S = lambda k: sum(f.s[k] for f in fs); R = lambda k: sum(real[f.cs][k] for f in fs)
    return dict(n=len(fs), sim_kg=S("fuel_kg") / n, real_kg=R("kg") / n, sim_nm=S("flown_nm") / n, real_nm=R("nm") / n,
                sim_min=sum(f.s["time_s"] for f in fs) / 60 / n, real_min=R("min") / n)


def _one(job):
    name, spec, region, day, start, hours = job
    from .bench import load as load_brain
    from .oversight import review
    er, specs, real, _ = day_world(region, load(region, day), start, hours)
    br = load_brain(spec)(); sim = run(er, br, specs)
    m = {**sim.summary(), **getattr(br, "b2", {})}
    out = ROOT / "runs" / f"real_{region.lower()}_{name}"; out.mkdir(parents=True, exist_ok=True)
    (out / "events.jsonl").write_text("\n".join(json.dumps(e) for e in sim.ev)); (out / "metrics.json").write_text(json.dumps(m, indent=1))
    sim.er = None                                                   # the parent re-attaches its own copy (smaller pickle)
    return name, m, versus(sim, real), review(sim.ev), sim if name in ("B0", "B1", "B2", "B3") else None


def table(res, specs, real, prox):
    n = len(specs)
    rows = [("Losses of separation / hard-SUA infringements", lambda m, v: f"{m['losses']} / {m['sua_infringements']}"),
            ("Validator rejections", lambda m, v: m["rejections"]),
            ("Entry + departure release delay (min per flight)", lambda m, v: f"{(m['entry_delay_min'] + m['release_delay_min']) / n:.2f}"),
            ("Holding (min per flight)", lambda m, v: f"{m['hold_min'] / n:.2f}"),
            ("Flights completed", lambda m, v: f"{m['completed']} / {m['flights']}"),
            ("Track miles in the region, sim / as flown", lambda m, v: f"{v['sim_nm'] / v['real_nm']:.3f}"),
            ("Time in the region, sim / as flown", lambda m, v: f"{v['sim_min'] / v['real_min']:.3f}"),
            ("Fuel (kg per flight), sim", lambda m, v: f"{v['sim_kg']:.0f}"),
            ("Fuel (kg per flight), same flights as flown", lambda m, v: f"{v['real_kg']:.0f}"),
            ("Fuel, sim vs as flown", lambda m, v: f"{100 * (v['sim_kg'] / v['real_kg'] - 1):+.1f} %"),
            ("Sector positions, max / position-hours", lambda m, v: f"{m['sup_max_positions']:.0f} / {m['sup_position_min'] / 60:.0f}"),
            ("Arrivals at or below 11,000 ft at hand-off / MIT gaps under 4.5 NM", lambda m, v: f"{m['arrival_alt_ok']} of {m['arrivals']} / {m['mit_violations']}")]
    out = [f"| Metric ({n} real flights) | " + " | ".join(res) + " |", "|---|" + "---|" * len(res)]
    for name, fn in rows: out.append(f"| {name} | " + " | ".join(str(fn(m, v)) for m, v, *_ in res.values()) + " |")
    out.append(f"\nAs flown: {len(prox)} pairs of real flights inside 5 NM / 800 ft, both at or above FL240, inside our Center segments.")
    return "\n".join(out)


if __name__ == "__main__":
    import argparse
    from multiprocessing import Pool
    from .bench import ENTRANTS
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["extract", "run"]); ap.add_argument("--day", default="2026.12.09")
    ap.add_argument("--region", default="WEST"); ap.add_argument("--hours", type=float, default=3); ap.add_argument("--start", type=int, help="epoch s; default: busiest window")
    ap.add_argument("--brain", default="all", help="B0, B1, B2, B3, B2-noshield or all")
    a = ap.parse_args()
    if a.cmd == "extract": extract(a.day, a.region); raise SystemExit
    er = EnRoute(a.region); data = load(a.region, a.day)
    start = a.start or busiest(er, data, int(a.hours)); er, specs, real, cold = day_world(a.region, data, start, a.hours)
    import time; print(f"window {time.strftime('%Y-%m-%d %H:%M', time.gmtime(start))} UTC + {a.hours} h: {len(specs)} flights "
                       f"({sum(s['dep'] for s in specs)} departures, {sum(s['arr'] for s in specs)} arrivals); "
                       f"{len(cold)} of {sum(s['type'] in HARD_SUA for s in EnRoute(a.region).sua)} hard SUA areas used by real traffic, taken as inactive", flush=True)
    names = list(ENTRANTS) if a.brain == "all" else a.brain.split(",")
    with Pool(len(names)) as pool:
        res = {r[0]: r[1:] for r in pool.map(_one, [(nm, ENTRANTS[nm], a.region, a.day, start, a.hours) for nm in names])}
    prox = real_proximity(real, er)
    print(table(res, specs, real, prox))
    from .ersim import export_web
    sims = [r[3] for r in res.values() if r[3]]
    for sim in sims: sim.er = er
    web = ROOT / "web" / ("enroute_run_real.js" if a.region == "WEST" else f"enroute_run_real_{a.region.lower()}.js")
    export_web(sims, web, every=120, extra=dict(REAL=as_flown(er, specs, real, prox, a.day, start, 120)), split=a.region == "CONUS")
    (ROOT / "runs" / f"real_{a.region.lower()}.json").write_text(json.dumps(dict(day=a.day, start=start, hours=a.hours, flights=len(specs),
        cold_sua=sorted(cold), results={k: dict(m=m, vs=v, incidents=i) for k, (m, v, i, _) in res.items()}, real_pairs=[dict(a=k[0], b=k[1], **v) for k, v in prox.items()]), indent=1))
