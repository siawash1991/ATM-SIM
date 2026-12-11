"""En-route kernel (E2): flights inside one ARTCC from departure-TRACON exit to arrival-TRACON entry, controlled by a
pluggable "brain" (B0 = today's sector-tactical style). Units: NM, ft, kt, s; frame = EnRoute (azimuthal equidistant NM).

Like the airport sim, every instruction goes through `ErSim.issue` -> `validate` (deterministic safety net) before it is applied,
and a truth monitor counts real separation losses independently of what any controller believes.

ponytail: point mass with instant turns, no wind, TRACONs are 30 NM rings, sectors are synthetic (FAA sector maps are not
public), fuel from an OpenAP table by altitude, speed and phase (atmsim/fuel.py), linear-extrapolation conflict probe."""
import json, math, random
from dataclasses import dataclass, field
from .sim import Instr
from .enroute import EnRoute, inside, path_hits, HARD_SUA, bbox, overlap
from .fuel import kg_per_h

SEP_NM, SEP_FT = 5.0, 1000.0
ALERT_NM = 6.0            # oversight: a pair inside 6 NM and 1000 ft that kept 5 NM is a close call (logged, not a loss)
NMAC_NM, NMAC_FT = 500 / 6076.0, 500.0   # near mid-air collision: inside 500 ft both ways
TRACON_NM = 30.0          # TRACON approximated as a ring around the airport
HANDOFF_ALT = 11000       # arrival crossing restriction at the TRACON boundary
STRATUM = 24000           # sector split: FL240 and above = high sector
DT = 4.0
ROD = 2300.0              # idle descent rate, fpm
HOLD_R = 4.0              # holding circle radius, NM
GRID_NM, VMAX = 40.0, 600.0   # spatial grid cell for neighbour queries; no flight is faster than VMAX kt (checked)
SECTOR_SEEDS = {"ZLA": ("KLAX", "KLAS", "KSAN", "KPSP"), "ZOA": ("KSFO", "KSMF", "KFAT"), "ZAB": ("KPHX", "KTUS", "KABQ"),   # sector areas per Center
                # v0.5: the other 17 Centers of the lower 48, areas named after their main airports (synthetic, not the real sectors)
                "ZSE": ("KSEA", "KPDX", "KGEG"), "ZLC": ("KSLC", "KBOI"), "ZDV": ("KDEN", "KCOS"), "ZMP": ("KMSP", "KOMA", "KDSM"),
                "ZKC": ("KMCI", "KSTL", "KTUL"), "ZFW": ("KDFW", "KOKC"), "ZHU": ("KIAH", "KSAT", "KMSY"), "ZME": ("KMEM", "KBNA"),
                "ZID": ("KIND", "KCVG", "KCMH"), "ZAU": ("KORD", "KMKE", "KGRR"), "ZOB": ("KDTW", "KCLE", "KPIT", "KBUF"),
                "ZTL": ("KATL", "KCLT", "KBHM"), "ZJX": ("KJAX", "KTPA", "KCHS"), "ZMA": ("KMIA", "KMCO", "KRSW"),
                "ZDC": ("KIAD", "KPHL", "KRDU", "KORF"), "ZNY": ("KJFK", "KEWR"), "ZBW": ("KBOS", "KALB", "KPWM")}
# type: (wake cat, cruise ground speed kt, cruise fuel flow kg/h, ceiling ft)  -- rough public figures, relative use only
TYPES = {"B738": ("M", 450, 2500, 41000), "A321": ("M", 450, 2600, 39000), "E175": ("M", 430, 1800, 41000), "B789": ("H", 485, 5600, 43000)}
FUEL_K = {"C": 2.0, "R": 1.0, "D": 0.35, "H": 1.1}   # phase multipliers on cruise fuel flow (climb/cruise/descent/hold)

def gs_at(alt, cruise, cap=0.0):
    """Nominal ground speed by altitude (no wind), optionally capped by a speed restriction."""
    v = cruise if alt >= STRATUM else 250 if alt < 10000 else 320 + (alt - 10000) / (STRATUM - 10000) * (cruise - 320)
    return min(v, cap) if cap else v

def stream_of(er, dest, end):
    """Arrival stream = destination + quadrant of the TRACON entry point (a corner post)."""
    dx, dy = end[0] - er.airports[dest]["xy"][0], end[1] - er.airports[dest]["xy"][1]
    return f"{dest}-{'N' if dy >= 0 else 'S'}{'E' if dx >= 0 else 'W'}"

def roc(alt): return 2500.0 if alt < 10000 else 2000.0 if alt < 25000 else 1100.0      # climb rate, fpm

def meet(a0, b0, a1, b1, r):
    """Two aircraft move straight from a0, b0 to a1, b1 (x, y, alt) over one probe step: do they come within r NM and
    1000 ft of each other at the same moment in between? Sampling only the ends missed a head-on pair that had passed
    (2,000 ft apart) and then closed vertically: 3.7 NM / 1,137 ft and 6.1 NM / 720 ft at the samples, 4.7 NM / 910 ft
    between them (B1, history-s1, 2026-12-10)."""
    rx, ry, dx, dy = a0[0] - b0[0], a0[1] - b0[1], (a1[0] - b1[0]) - (a0[0] - b0[0]), (a1[1] - b1[1]) - (a0[1] - b0[1])
    A, B, C = dx * dx + dy * dy, rx * dx + ry * dy, rx * rx + ry * ry - r * r
    if A < 1e-12:
        if C >= 0: return False
        lo, hi = 0.0, 1.0
    else:
        disc = B * B - A * C
        if disc <= 0: return False
        q = math.sqrt(disc); lo, hi = max(0.0, (-B - q) / A), min(1.0, (-B + q) / A)
    z0, dz, V = a0[2] - b0[2], (a1[2] - b1[2]) - (a0[2] - b0[2]), SEP_FT - 1
    if abs(dz) < 1e-9: return lo < hi and abs(z0) < V
    v1, v2 = sorted(((-V - z0) / dz, (V - z0) / dz))
    return max(lo, v1) < min(hi, v2)

def climb_alt(alt, c, t):
    """Altitude after t seconds climbing toward c, with the climb rate falling at 10,000 and 25,000 ft (as _move flies it)."""
    while t > 0 and alt < c:
        top = min(c, 10000 if alt < 10000 else 25000 if alt < 25000 else c); r = roc(alt) / 60
        if alt + r * t <= top: return alt + r * t
        t -= (top - alt) / r; alt = top
    return min(alt, c)

@dataclass
class Flight:
    cs: str; actype: str; cat: str; orig: str; dest: str; path: list; rfl: float; cruise: float; ff: float; ceil: float
    arr: bool; x: float; y: float; alt: float; t0: float
    wp: int = 1; gs: float = 300.0; hdg: float = 0.0; cleared: float = 0.0; want: float = 0.0
    spd_cmd: float = 0.0; hold: tuple = None; vector: tuple = None; sector: str = ""; done: bool = False
    at_cruise: bool = False; descending: bool = False; mark: float = -1.0; low_t: float = -1.0; slot: float = 0.0; efc: float = 0.0; seq: float = 0.0; stream: str = ""
    s: dict = field(default_factory=lambda: dict(level_climb_s=0.0, level_desc_s=0.0, hold_s=0.0, fuel_kg=0.0, flown_nm=0.0, instr=0))

    def vs(self):
        if self.cleared > self.alt + 1: return roc(self.alt)
        if self.cleared < self.alt - 1: return -ROD
        return 0.0
    def target_gs(self):
        v = gs_at(self.alt, self.cruise)
        if self.hold: v = min(v, 240)
        return min(v, self.spd_cmd) if self.spd_cmd else v
    def remaining(self):
        pts = [self.hold[:2] if self.hold else (self.x, self.y)] + self.path[self.wp:]     # holding: from the hold centre (stable)
        return sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
    def phase(self):
        return "H" if self.hold else "C" if self.vs() > 0 else "D" if self.vs() < 0 else "R"


class ErSim:
    def __init__(self, er: EnRoute, seed=0):
        self.er, self.rng, self.t = er, random.Random(seed), 0.0
        self.fl, self.queue, self.ev, self.frames, self.brain = {}, [], [], [], None
        self._grid, self._near = None, {}                         # neighbour grid, rebuilt after anything moves or spawns
        self.fuel_curve = []                                         # [t, kg burnt so far by every flight], for the live counter on the map
        self.loss_open, self.sua_seen, self.near = set(), set(), {}   # near: pair -> closest approach while inside the alert band
        self.stats = dict(losses=0, sua_infringements=0, rejections=0, instructions=0, handoffs=0, mit_violations=0, min_mit_nm=99.0, entry_delay_min=0.0, release_delay_min=0.0)
        self.last_handoff = {}
        seeds = [a for a in ("KLAX", "KLAS", "KSAN", "KPSP") if a in er.airports]
        self.sector_seeds = {a: er.airports[a]["xy"] for a in seeds}
        self.multi = len(er.ids) > 1                                 # a region of several Centers (v0.3); one Center behaves as before
        if self.multi:
            self.seeds_by = {c: {a: er.airports[a]["xy"] for a in SECTOR_SEEDS[c] if a in er.airports} for c in er.ids}
            self.stats["center_handoffs"] = 0
        self.supervisor = None                                       # optional: opens and closes sector positions with the traffic
        self.sua_box = [(s, min(p[0] for poly in s["polys"] for p in poly[0]), max(p[0] for poly in s["polys"] for p in poly[0]),
                         min(p[1] for poly in s["polys"] for p in poly[0]), max(p[1] for poly in s["polys"] for p in poly[0])) for s in er.sua if s["type"] in HARD_SUA]

    def nearby(self, p, r):
        """Active flights that may be within r NM of point p, in active() order: a superset, callers keep their exact test.
        Replaces all-pairs loops (about 2,900 airliners airborne at the US peak)."""
        if self._grid is None:
            self._grid, self._near = {}, {}
            for i, g in enumerate(self.active()):
                assert g.gs <= VMAX, (g.cs, g.gs)
                self._grid.setdefault((int(g.x // GRID_NM), int(g.y // GRID_NM)), []).append((i, g))
        cx, cy, k = int(p[0] // GRID_NM), int(p[1] // GRID_NM), int(r // GRID_NM) + 1
        key = (cx, cy, k)
        if key not in self._near:
            self._near[key] = [g for _, g in sorted((e for dx in range(-k, k + 1) for dy in range(-k, k + 1) for e in self._grid.get((cx + dx, cy + dy), ())), key=lambda e: e[0])]
        return self._near[key]

    def log(self, type, **kw): self.ev.append({"t": round(self.t), "type": type, **kw})
    def think(self, role, text, **kw): self.log("think", role=role, text=text, **kw)   # a controller's reasoning, for the inspector

    # ---------- traffic ----------
    def add(self, spec): self.queue.append(spec); self.queue.sort(key=lambda s: s["at"])

    def _make(self, sp):
        cat, cruise, ff, ceil = TYPES[sp["actype"]]
        a = dict(cs=sp["cs"], actype=sp["actype"], cat=cat, orig=sp["orig"], dest=sp["dest"], path=list(sp["path"]), rfl=sp["rfl"],
                 cruise=cruise, ff=ff, ceil=ceil, arr=sp["arr"], x=sp["path"][0][0], y=sp["path"][0][1], alt=sp["alt"], t0=self.t)
        f = Flight(**a); f.cleared = f.want = f.alt; f.s["gc_nm"] = math.dist(sp["path"][0], sp["path"][-1])   # entry -> hand-off, fixed
        if f.arr: f.stream = stream_of(self.er, f.dest, f.path[-1])
        f.at_cruise = f.alt >= f.rfl - 100; f.gs = f.target_gs()
        f.hdg = math.degrees(math.atan2(f.path[1][0] - f.x, f.path[1][1] - f.y)) % 360
        f.sector = self.sector_of(f)
        return f

    def _spawn(self, sp):
        f = self._make(sp); self.fl[f.cs] = f; self._grid = None
        self.log("spawn", cs=f.cs, actype=f.actype, orig=f.orig, dest=f.dest, alt=round(f.alt), rfl=f.rfl, sector=f.sector)

    def sector_of(self, f):
        st = 'H' if f.alt >= STRATUM else 'L'
        if self.multi:                                               # "ZOA:SFO-H": Center, area (nearest seed airport), stratum
            prev = f.sector.split(":")[0] if f.sector else None
            c = self.er.center_of((f.x, f.y), prev) or prev or min(self.er.ids, key=lambda i: min(math.dist(p, (f.x, f.y)) for p in self.seeds_by[i].values()))
            name = min(self.seeds_by[c], key=lambda k: math.dist(self.seeds_by[c][k], (f.x, f.y)))
            return f"{c}:{name[1:]}-{st}"
        name = min(self.sector_seeds, key=lambda k: math.dist(self.sector_seeds[k], (f.x, f.y))) if self.sector_seeds else "ZLA"
        return f"{name[1:]}-{st}"

    # ---------- instructions: validate (safety net) then apply ----------
    def validate(self, i):
        f = self.fl.get(i.cs)
        if not f or f.done: return "UNKNOWN_CALLSIGN"
        if i.type == "ALT":
            alt = i.p["alt"]
            if not (1000 <= alt <= f.ceil) or alt % 1000: return "ALT_OUT_OF_BOUNDS"
            lo, hi = min(f.alt, alt), max(f.alt, alt)
            for g in self.nearby((f.x, f.y), SEP_NM):   # never clear through/into a level occupied by traffic that is already within 5 NM
                if g is not f and not g.done and math.dist((f.x, f.y), (g.x, g.y)) < SEP_NM and lo - SEP_FT < g.alt < hi + SEP_FT and abs(alt - f.alt) > 1:
                    return "ALT_THROUGH_TRAFFIC"
        if i.type == "ALT" and f.hold:                               # in a hold: the circle it flies must be clear in the new band (a hold
            cx, cy, _ = f.hold                                       # issued above R-5002 was then descended into it: B1, CONUS, 2026-12-10)
            circle = [(cx + HOLD_R * math.cos(k * math.pi / 8), cy + HOLD_R * math.sin(k * math.pi / 8)) for k in range(17)]
            if self.er.sua_hits(circle, min(i.p["alt"], f.alt), max(i.p["alt"], f.alt)): return "ALT_INTO_SUA"
        elif i.type == "ALT" and i.p["alt"] < f.alt - 1:            # descending: the next 60 NM of route must be clear of hard SUA in the band
            ahead, left, p = [(f.x, f.y)], 60.0, (f.x, f.y)
            for q in f.path[f.wp:]:
                L = math.dist(p, q)
                if L >= left: ahead.append((p[0] + (q[0] - p[0]) * left / L, p[1] + (q[1] - p[1]) * left / L)); break
                ahead.append(q); left -= L; p = q
            if self.er.sua_hits(ahead, i.p["alt"], f.alt): return "ALT_INTO_SUA"
        if i.type == "SPEED" and i.p["kt"] and not (220 <= i.p["kt"] <= f.cruise * 1.05): return "SPEED_OUT_OF_BOUNDS"
        if i.type == "HOLD":
            h = math.radians(f.hdg); cx, cy = f.x + HOLD_R * math.cos(h), f.y - HOLD_R * math.sin(h)
            circle = [(cx + HOLD_R * math.cos(k * math.pi / 8), cy + HOLD_R * math.sin(k * math.pi / 8)) for k in range(17)]
            lo, hi = min(f.alt, f.cleared), max(f.alt, f.cleared)
            cb = bbox(circle)
            if any(s["type"] in HARD_SUA and s["floor"] < hi + 1 and s["ceil"] > lo and overlap(s["bb"], cb) and any(path_hits(circle, p) for p in s["polys"]) for s in self.er.sua): return "HOLD_IN_SUA"
            if any(self.er.sua_hits([q, f.path[f.wp]], lo, hi) for q in circle[::2]): return "HOLD_EXIT_INTO_SUA"   # the way back to the route
            # from anywhere on the circle (T0, stress s2002: AAL2410 held beside R-2501D, resumed straight into it)
        if i.type == "ROUTE":
            path = [(f.x, f.y)] + [tuple(q) for q in i.p["path"]]
            if math.dist(path[-1], f.path[-1]) > 0.5: return "ROUTE_ENDPOINT"            # hand-off point is agreed with the next unit
            if self.er.sua_hits(path, min(f.alt, f.cleared), max(f.alt, f.cleared, f.rfl)): return "ROUTE_INTO_SUA"
        if i.type == "VECTOR":
            h = math.radians(i.p["hdg"]); d = f.gs * i.p["dur"] / 3600
            leg = [(f.x, f.y), (f.x + d * math.sin(h), f.y + d * math.cos(h)), f.path[f.wp]]   # vector, then direct back to the route
            if self.er.sua_hits(leg, min(f.alt, f.cleared), max(f.alt, f.cleared)): return "VECTOR_INTO_SUA"
        return None

    def issue(self, i, text=""):
        why = self.validate(i)
        if why: self.stats["rejections"] += 1; self.log("rejected", cs=i.cs, itype=i.type, reason=why, p=i.p); return False
        f = self.fl[i.cs]; f.s["instr"] += 1; self.stats["instructions"] += 1
        if i.type == "ALT":
            f.cleared = i.p["alt"]
            if f.cleared < f.alt - 1 and f.cleared < f.rfl - 100 and (f.at_cruise or f.want < f.alt - 1): f.descending = True; f.at_cruise = True
        elif i.type == "SPEED": f.spd_cmd = i.p["kt"] or 0.0
        elif i.type == "HOLD":
            h = math.radians(f.hdg); cx, cy = f.x + HOLD_R * math.cos(h), f.y - HOLD_R * math.sin(h)
            f.hold = (cx, cy, math.atan2(f.y - cy, f.x - cx))
        elif i.type == "RESUME": f.hold = None
        elif i.type == "VECTOR": f.vector = (i.p["hdg"], self.t + i.p["dur"])
        elif i.type == "ROUTE": f.path = [(f.x, f.y)] + [tuple(q) for q in i.p["path"]]; f.wp = 1; f.vector = None
        self.log("instr", cs=f.cs, role=i.role, itype=i.type, p=i.p, text=text or f"{f.cs}, {i.type.lower()} {i.p}")
        return True

    # ---------- dynamics ----------
    def _move(self, f):
        f.gs += max(-1.0 * DT, min(1.0 * DT, f.target_gs() - f.gs))
        d = f.gs * DT / 3600
        if f.hold:
            cx, cy, a = f.hold; a -= d / HOLD_R; f.hold = (cx, cy, a)                       # right-hand (clockwise) circle
            nx, ny = cx + HOLD_R * math.cos(a), cy + HOLD_R * math.sin(a)
            f.hdg = math.degrees(math.atan2(nx - f.x, ny - f.y)) % 360; f.x, f.y = nx, ny
        else:
            if f.vector and self.t >= f.vector[1]: f.vector = None
            if f.vector: f.hdg = f.vector[0]
            else:
                tx, ty = f.path[f.wp]; f.hdg = math.degrees(math.atan2(tx - f.x, ty - f.y)) % 360
                if math.dist((f.x, f.y), (tx, ty)) <= d:
                    f.wp += 1
                    if f.wp >= len(f.path): return self._finish(f)
            h = math.radians(f.hdg); f.x += d * math.sin(h); f.y += d * math.cos(h)
        f.s["flown_nm"] += d
        vs = f.vs(); f.alt = climb_alt(f.alt, f.cleared, DT) if vs > 0 else max(f.cleared, f.alt + vs * DT / 60) if vs < 0 else f.alt
        # climb_alt, not the start-of-step rate: at 24,999.99 ft a step climbed at 2,000 fpm while the probe (climb_alt) expected
        # 1,100 above FL250, and a pair it judged 1,020 ft apart closed to 960 (B2, tactical-s1006, 2026-12-10)
        if f.alt >= f.rfl - 100: f.at_cruise = True
        ph = f.phase()
        f.s["fuel_kg"] += kg_per_h(f.actype, f.alt, f.gs, ph) * DT / 3600           # OpenAP table: altitude, speed, phase (atmsim/fuel.py)
        k = (1.15 if f.alt < 20000 else min(1.0, (f.gs / f.cruise) ** 2)) if ph == "R" else 1.0
        f.s["fuel_rel_kg"] = f.s.get("fuel_rel_kg", 0.0) + f.ff * FUEL_K[ph] * k * DT / 3600   # v0.1-v0.2 relative model, kept for comparison
        if ph == "H": f.s["hold_s"] += DT
        elif vs == 0 and not f.at_cruise: f.s["level_climb_s"] += DT
        elif vs == 0 and f.descending and f.arr and f.alt > HANDOFF_ALT + 100: f.s["level_desc_s"] += DT
        sec = self.sector_of(f)
        if sec != f.sector:
            self.stats["handoffs"] += 1; f.s["instr"] += 1; self.log("handoff", cs=f.cs, frm=f.sector, to=sec)
            if self.multi and sec.split(":")[0] != f.sector.split(":")[0]: self.stats["center_handoffs"] += 1
            if self.supervisor: self.supervisor.moved(f, f.sector, sec)
            f.sector = sec

    def _finish(self, f):
        f.done = True; f.s["time_s"] = self.t - f.t0
        if f.arr:
            prev = self.last_handoff.get(f.stream)
            if prev is not None:
                gap = (self.t - prev) * 250 / 3600; self.stats["min_mit_nm"] = round(min(self.stats["min_mit_nm"], gap), 1)
                if gap < B0.MIT_NM - 0.5: self.stats["mit_violations"] += 1
            self.last_handoff[f.stream] = self.t
        a = self.er.airports[f.dest]["xy"] if f.arr else (f.x, f.y)
        self.log("handoff_tracon" if f.arr else "exit_center", cs=f.cs, alt=round(f.alt), gs=round(f.gs), dest=f.dest, actype=f.actype,
                 rel_nm=[round(f.x - a[0], 2), round(f.y - a[1], 2)], hdg=round(f.hdg), ok=bool(not f.arr or f.alt <= HANDOFF_ALT + 500))

    def _monitor(self):
        act = self.active(); idx = {f.cs: i for i, f in enumerate(act)}
        for i, f in enumerate(act):
            for g in self.nearby((f.x, f.y), ALERT_NM):
                if idx[g.cs] <= i: continue
                k = (f.cs, g.cs); nm, ft = math.dist((f.x, f.y), (g.x, g.y)), abs(f.alt - g.alt)
                if nm < ALERT_NM + 1: nm = self.er.true_nm((f.x, f.y), (g.x, g.y))   # as flown, not as projected
                bad = nm < SEP_NM and ft < SEP_FT - 1
                if bad and k not in self.loss_open:
                    self.loss_open.add(k); self.stats["losses"] += 1
                    self.log("separation_loss", a=f.cs, b=g.cs, nm=round(nm, 2), ft=round(ft), ph=f.phase() + g.phase(), sec=[f.sector, g.sector])
                elif not bad: self.loss_open.discard(k)
                if nm < NMAC_NM and ft < NMAC_FT and ("nmac",) + k not in self.loss_open:
                    self.loss_open.add(("nmac",) + k); self.log("nmac", a=f.cs, b=g.cs, nm=round(nm, 3), ft=round(ft))
                if nm < ALERT_NM and ft < SEP_FT - 1:                    # truth monitor: closest approach of every pair in the alert band
                    c = self.near.get(k)
                    if not c or nm < c["nm"]: self.near[k] = dict(t=round(self.t), nm=round(nm, 2), ft=round(ft), ph=f.phase() + g.phase(), sec=[f.sector, g.sector], start=c["start"] if c else round(self.t))
                elif k in self.near: self._close(k)
        if int(self.t) % 20 == 0:
            for f in act:
                for s, x0, x1, y0, y1 in self.sua_box:
                    if x0 <= f.x <= x1 and y0 <= f.y <= y1 and s["floor"] <= f.alt < s["ceil"] and (f.cs, s["name"]) not in self.sua_seen \
                            and any(inside((f.x, f.y), p) for p in s["polys"]):
                        self.sua_seen.add((f.cs, s["name"])); self.stats["sua_infringements"] += 1; self.log("sua_infringement", cs=f.cs, sua=s["name"])

    def _close(self, k):
        """A pair left the alert band: log its closest approach (a close call if it never lost separation)."""
        c = self.near.pop(k)
        if c["nm"] >= SEP_NM: self.log("close_call", a=k[0], b=k[1], **c)

    def step(self):
        while self.queue and self.queue[0]["at"] <= self.t:
            sp = self.queue.pop(0)
            nf = self._make(sp) if self.brain else None                # upstream's own probe: no conflict within 3 min of entry
            if any(math.dist(sp["path"][0], (g.x, g.y)) < 2 * SEP_NM and abs(sp["alt"] - g.alt) < SEP_FT
                   or nf and (self.brain.conflict(nf, g) or 999) <= 180
                   for g in self.nearby(sp["path"][0], self.brain.reach(nf) if nf else 2 * SEP_NM)):
                sp["at"] += 30; self.stats["entry_delay_min"] += 0.5; self.add(sp); break   # upstream keeps it until the hand-off is clean
            d = self.brain.release(self, sp) if sp.get("dep") and hasattr(self.brain, "release") else 0
            if d > 0:                                                # departure release time (TBFM-style ground delay)
                sp["at"] = self.t + d; self.stats["release_delay_min"] += d / 60; self.add(sp); continue
            self._spawn(sp)
        if self.supervisor: self.supervisor.step()
        if self.brain: self.brain.act(self)
        for f in list(self.fl.values()):
            if not f.done: self._move(f)
        self._grid = None
        self._monitor()
        if int(self.t) % 20 == 0:
            self.frames.append([int(self.t)] + [[f.cs, round(f.x, 1), round(f.y, 1), round(f.alt / 100), round(f.gs), round(f.hdg), f.phase(), f.sector]
                                                for f in self.fl.values() if not f.done])
            self.fuel_curve.append([int(self.t), round(sum(f.s["fuel_kg"] for f in self.fl.values()))])
        self.t += DT

    def active(self): return [f for f in self.fl.values() if not f.done]
    def finished(self):
        done = not self.queue and not self.active()
        if done:
            for k in list(self.near): self._close(k)
        return done

    def summary(self):
        fs = list(self.fl.values()); n = max(1, len(fs)); arr = [f for f in fs if f.arr]
        tot = lambda k: sum(f.s[k] for f in fs)
        gc = tot("gc_nm")
        return dict(flights=len(fs), completed=sum(f.done for f in fs), **self.stats,
                    level_climb_min=round(tot("level_climb_s") / 60, 1), level_desc_min=round(tot("level_desc_s") / 60, 1),
                    hold_min=round(tot("hold_s") / 60, 1), fuel_t=round(tot("fuel_kg") / 1000, 2), fuel_rel_t=round(sum(f.s.get("fuel_rel_kg", 0) for f in fs) / 1000, 2),
                    time_min=round(sum(f.s.get("time_s", 0) for f in fs) / 60, 1),
                    flown_nm=round(tot("flown_nm")), great_circle_nm=round(gc), track_ratio=round(tot("flown_nm") / max(gc, 1), 3),
                    instr_per_flight=round((self.stats["instructions"] + self.stats["handoffs"]) / n, 2),
                    arrivals=len(arr), arrival_alt_ok=sum(1 for e in self.ev if e["type"] == "handoff_tracon" and e["ok"]),
                    **({f"sup_{k}": round(v, 1) for k, v in self.supervisor.st.items()} if self.supervisor else {}))


# ---------- supervisor: sector positions follow the traffic ----------
class Supervisor:
    """Opens and closes controller positions as traffic changes, the way facilities combine sectors at night and split
    them at the peak. Each Center has fixed combinations: level 0 = one position for the whole Center, 1 = high and low,
    2 = every base sector (area x stratum). Every 5 min: a position above CAP aircraft is split (next level); the Center is
    combined (previous level) when that plan would stay under LOW x CAP. A frequency change is counted only when a flight
    moves to another position (crossing base sectors inside one position needs no hand-off).
    ponytail: load = aircraft in the position now (no look-ahead), CAP is one number for every position (real monitor alert
    parameters differ by sector), combinations are a fixed tree (no optimiser). Agent instances = open positions."""
    CAP, LOW, EVERY = 12, 0.6, 300

    def __init__(self, sim):
        self.sim, self.next = sim, 0.0
        self.centers = list(sim.er.ids)
        self.level = {c: 0 for c in self.centers}
        self.open = {}                                               # position -> time opened
        self.timeline = []                                           # [t, {position: aircraft}] every check, for the map
        self.st = dict(position_min=0.0, peak_load=0, over_cap_min=0.0, splits=0, combines=0, max_positions=0)
        sim.stats["freq_changes"] = 0

    def center(self, sector): return sector.split(":")[0] if self.sim.multi else self.centers[0]

    def position(self, sector, level=None):
        c = self.center(sector); lv = self.level[c] if level is None else level
        return c if lv == 0 else f"{c}-{sector[-1]}" if lv == 1 else sector

    def loads(self, c, level):
        out = {}
        for f in self.sim.active():
            if self.center(f.sector) == c: k = self.position(f.sector, level); out[k] = out.get(k, 0) + 1
        return out

    def moved(self, f, frm, to):
        if self.position(frm) != self.position(to): self.sim.stats["freq_changes"] += 1

    def step(self):
        sim = self.sim
        if sim.t < self.next: return
        self.next = sim.t + self.EVERY
        for c in self.centers:
            lv, now = self.level[c], self.loads(c, self.level[c])
            if now and max(now.values()) > self.CAP and lv < 2:
                busy = max(now, key=now.get); self.level[c] = lv + 1; self.st["splits"] += 1
                sim.think("SUP", f"{busy} has {now[busy]} aircraft (> {self.CAP}): split {c} into {sorted(self.loads(c, lv + 1)) or 'its sectors'}.", cs=[])
            elif lv > 0:
                coarse = self.loads(c, lv - 1)
                if max(coarse.values(), default=0) <= self.LOW * self.CAP:
                    self.level[c] = lv - 1; self.st["combines"] += 1
                    sim.think("SUP", f"{c} is quiet (at most {max(coarse.values(), default=0)} aircraft per position after combining): combine to {sorted(coarse) or [c]}.", cs=[])
        loads = {k: v for c in self.centers for k, v in self.loads(c, self.level[c]).items()}
        names = {self.position(s, self.level[self.center(s)]) for s in self.base_sectors()}
        for p in names - set(self.open): self.open[p] = sim.t; sim.log("position_open", position=p)
        for p in set(self.open) - names: del self.open[p]; sim.log("position_close", position=p)
        self.timeline.append([round(sim.t), {p: loads.get(p, 0) for p in sorted(names)}])
        self.st["position_min"] += len(names) * self.EVERY / 60
        self.st["max_positions"] = max(self.st["max_positions"], len(names))
        self.st["peak_load"] = max(self.st["peak_load"], max(loads.values(), default=0))
        self.st["over_cap_min"] += sum(1 for v in loads.values() if v > self.CAP) * self.EVERY / 60

    def base_sectors(self):
        if self.sim.multi: return [f"{c}:{a[1:]}-{s}" for c in self.centers for a in self.sim.seeds_by[c] for s in "HL"]
        return [f"{a[1:]}-{s}" for a in self.sim.sector_seeds for s in "HL"]


# ---------- B0: today's sector-tactical controllers ----------
class B0:
    """Sector controllers as one object (ownership = f.sector). Today's habits, on purpose (speed restrictions stay until hand-off):
    filed airways, 5-min conflict probe, altitude-first resolution, low/high stratum hand-off with a coordination delay
    (step climbs/descents), descent started by distance, miles-in-trail at the TRACON boundary by speed then holding."""
    PROBE_S, LOOK_S, MIT_NM, METER_NM, COORD_S, BUF_NM = 12, 300, 10.0, 150.0, 90, 0.5
    now = 0.0                                                         # sim time, for vector end in the probe
    VEC_S = 180                                                       # vector length used in resolutions

    def __init__(self): self.next_probe = 0.0

    # --- probe ---
    def pos(self, f, t, cleared=None, hdg=None, spd=None, end=False):
        c = f.cleared if cleared is None else cleared
        alt_at = lambda s: climb_alt(f.alt, c, s) if c > f.alt + 1 else max(c, f.alt - ROD * s / 60) if c < f.alt - 1 else f.alt
        alt = alt_at(t)
        if f.hold: return f.hold[0], f.hold[1], alt
        gs = f.gs if spd is None else min(f.gs, spd) if spd < f.gs else max(f.gs, min(spd, gs_at(f.alt, f.cruise)))   # can't outrun its level's speed
        cap = spd if spd is not None else f.spd_cmd
        def flown(s):   # NM in s seconds: the speed moves toward its schedule at the altitude reached, at most 1 kt/s (as _move flies it).
            v = gs_at(alt_at(s), f.cruise); v = min(v, cap) if cap else v   # A constant speed missed a climb gaining 60 kt (CONUS, 2026-12-10)
            return (2 * gs + max(-s, min(s, v - gs))) / 2 * s / 3600
        d = flown(t)
        if hdg is not None or f.vector:                              # straight on the vector, then direct back to the route
            h = math.radians(hdg if hdg is not None else f.vector[0])
            vec_s = self.VEC_S if hdg is not None else max(0.0, f.vector[1] - B0.now)   # proposed vector, or what is left of the current one
            tv = min(t, vec_s)
            dv = flown(tv); x, y = f.x + dv * math.sin(h), f.y + dv * math.cos(h)
            if tv >= t: return x, y, alt
            p, d = (x, y), d - dv
        else: p = (f.x, f.y)                                         # otherwise follow the cleared route through its waypoints
        for q in f.path[f.wp:]:
            L = math.dist(p, q)
            if d <= L: return p[0] + (q[0] - p[0]) * d / L, p[1] + (q[1] - p[1]) * d / L, alt
            d -= L; p = q
        return (p[0], p[1], alt) if end else None                    # handed off: no longer this Center's traffic (end: where it is handed off)

    def conflict(self, f, g, cleared=None, hdg=None, spd=None, g_opt=None):
        if math.dist((f.x, f.y), (g.x, g.y)) > (max(f.gs, f.cruise) + max(g.gs, g.cruise)) * self.LOOK_S / 3600 + SEP_NM + 2 * HOLD_R: return None
        cf, cg = f.cleared if cleared is None else cleared, (g_opt or {}).get("cleared", g.cleared)   # pos() moves each one monotonically toward its clearance
        if max(min(g.alt, cg) - max(f.alt, cf), min(f.alt, cf) - max(g.alt, cg)) >= SEP_FT - 1: return None   # vertical bands never come within 1000 ft
        sep = SEP_NM + HOLD_R * (bool(f.hold) + bool(g.hold))       # a holder can be anywhere on its circle: one radius per holder
        prev = None
        for t in range(0, self.LOOK_S + 1, 10):
            a, b = self.pos(f, t, cleared, hdg, spd), self.pos(g, t, **(g_opt or {}))
            if a is None or b is None:                               # one of them is handed off within this step: still ours until then,
                if not t: return None                                # so check it once where it is handed off (CONUS, 2026-12-10: a descent
                a, b = a or self.pos(f, t, cleared, hdg, spd, end=True), b or self.pos(g, t, end=True, **(g_opt or {}))   # 4 s before hand-off)
                return t if math.dist(a[:2], b[:2]) < sep + self.BUF_NM and abs(a[2] - b[2]) < SEP_FT - 1 else None
            # the buffer covers prediction error, so none at t=0 (positions are known): a pair already inside the buffer but
            # separated can still be given a fix, instead of every option failing at t=0
            if math.dist(a[:2], b[:2]) < sep + (self.BUF_NM if t else 0.0) and abs(a[2] - b[2]) < SEP_FT - 1: return t
            if prev and meet(*prev, a, b, sep + (self.BUF_NM if t > 10 else 0.0)): return t   # in between the samples (no buffer next to t=0)
            prev = (a, b)
        return None

    def clean(self, sim, f, cleared=None, hdg=None, spd=None):
        return all(self.conflict(f, g, cleared, hdg, spd) is None for g in self.near(sim, f) if g is not f)
    def ok(self, sim, f, **opt): return self.clean(sim, f, **opt)   # B2 skips it without the shield

    def reach(self, f): return (max(f.gs, f.cruise) + VMAX) * self.LOOK_S / 3600 + SEP_NM + 2 * HOLD_R   # conflict() returns None beyond this
    def near(self, sim, f): return sim.nearby((f.x, f.y), self.reach(f))
    def pairs(self, sim, act):
        """The pairs (f, g) of the all-pairs loop that can conflict, in the same order."""
        idx = {f.cs: i for i, f in enumerate(act)}
        for i, f in enumerate(act):
            for g in self.near(sim, f):
                if idx.get(g.cs, -1) > i: yield f, g

    def say_alt(self, sim, f, alt, why):
        verb = "climb and maintain" if alt > f.alt + 1 else "descend and maintain" if alt < f.alt - 1 else "maintain"
        lvl = f"FL{alt // 100:03.0f}" if alt >= 18000 else f"{alt:.0f}"
        i = Instr("ALT", f.cs, f.sector, {"alt": alt, "why": why})
        if sim.validate(i): return False          # a controller does not clear through traffic they can see
        return sim.issue(i, f"{f.cs}, {verb} {lvl}")

    # --- intent: what this controller would like each flight to do ---
    def update_want(self, sim, f):
        t = sim.t
        if not f.at_cruise and not f.descending:                    # climbing departure: low sector tops out at FL230
            if f.alt < STRATUM - 1001: f.want = min(f.rfl, STRATUM - 1000)
            else:
                if f.mark < 0: f.mark = t
                if t - f.mark >= self.COORD_S: f.want = f.rfl        # high sector takes the hand-off, then climbs it
        if not f.arr: return
        rem = f.remaining(); need = (f.alt - HANDOFF_ALT) / ROD * 400 / 60 + 40   # idle-descent distance + today's early buffer
        if rem > need and rem > 40: return
        if f.alt > STRATUM + 1 and f.cleared > STRATUM: f.want = STRATUM; return   # high sector: down to FL240 first
        if f.alt <= STRATUM + 1:
            if f.low_t < 0: f.low_t = t
            if t - f.low_t >= self.COORD_S or f.alt < STRATUM - 1 or rem <= 40: f.want = HANDOFF_ALT   # low sector after coordination

    # --- miles-in-trail at the TRACON boundary ---
    def meter(self, sim):
        """Sequence arrivals of one stream (destination + corner post) within METER_NM of the TRACON by ETA; a follower closer than MIT gets a speed restriction,
        and inside 60 NM a hold with an EFC (expect-further-clearance) time computed once, as controllers do."""
        need = self.MIT_NM / 250 * 3600
        for stream in {f.stream for f in sim.active() if f.arr}:     # MIT is per arrival stream (corner post), not per airport
            fs = [f for f in sim.active() if f.arr and f.stream == stream and (f.hold or f.remaining() <= self.METER_NM)]
            eta = {f.cs: f.slot if f.hold else sim.t + f.remaining() / max(f.gs, 200) * 3600 for f in fs}
            for f in fs:
                if not f.seq: f.seq = eta[f.cs]                         # order frozen when the flight enters the horizon
            last = -1e9
            for f in sorted(fs, key=lambda f: f.seq):
                e = eta[f.cs]
                if f.hold:
                    if sim.t >= f.efc: self.resume(sim, f)
                    last = max(last, f.slot)
                elif e < last + need:                                  # too close behind the previous arrival
                    if f.remaining() > 60:
                        if not f.spd_cmd: sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": max(250, round(f.cruise * 0.85, -1))}), f"{f.cs}, reduce speed")
                    elif self.hold_ok(sim, f):
                        f.slot = last + need; f.efc = sim.t + (f.slot - e)
                        sim.issue(Instr("HOLD", f.cs, f.sector, {"efc": round(f.efc)}), f"{f.cs}, hold present position, expect further clearance in {round((f.efc - sim.t) / 60)} minutes")
                    elif f.spd_cmd != 220:                             # no clean hold here: slow to minimum clean speed instead
                        sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": 220}), f"{f.cs}, reduce speed to 220")
                    last = last + need
                else: last = e

    def resume(self, sim, f):
        """Leave the hold only if the way out (from the aircraft's place on the circle back to its route) probes clean;
        otherwise hold 30 s more. Found by oversight on held-out traffic: resuming unprobed caused losses next to other holders."""
        h, f.hold = f.hold, None; ok = self.clean(sim, f); f.hold = h
        if ok: return sim.issue(Instr("RESUME", f.cs, f.sector, {}), f"{f.cs}, resume own navigation")
        f.efc = sim.t + 30; sim.think(f.sector, f"{f.cs}: leaving the hold now would conflict; 30 s more.", cs=[f.cs]); return False

    def hold_ok(self, sim, f):
        """Probe a hold before issuing it: the holding aircraft becomes a fixed obstacle for everyone behind it."""
        h = math.radians(f.hdg); f.hold = (f.x + HOLD_R * math.cos(h), f.y - HOLD_R * math.sin(h), 0.0)
        ok = self.clean(sim, f); f.hold = None
        return ok and not sim.validate(Instr("HOLD", f.cs, f.sector, {}))

    # --- conflict resolution: altitude first, then a 30/60 degree vector ---
    def resolve(self, sim, f, g):
        movers = sorted([f, g], key=lambda m: (m.vs() == 0, -m.t0))     # move the vertically-moving / later aircraft first
        for m in movers:
            base = round(m.alt / 1000) * 1000
            toward = lambda l: min(m.alt, m.want) - 1 <= l <= max(m.alt, m.want) + 1      # prefer levels on the way to the wanted one
            levels = sorted({base + k * 1000 for k in range(-4, 5)} - {m.cleared}, key=lambda l: (not toward(l), abs(l - m.alt)))
            for l in levels:
                if HANDOFF_ALT - 1000 <= l <= m.ceil and self.clean(sim, m, cleared=l) and self.say_alt(sim, m, l, "traffic"): self.busy.add(m.cs); return True
            for dh in (30, -30, 60, -60):
                h = (m.hdg + dh) % 360
                if self.clean(sim, m, hdg=h) and sim.issue(Instr("VECTOR", m.cs, m.sector, {"hdg": round(h), "dur": self.VEC_S}),
                                                         f"{m.cs}, turn {'right' if dh > 0 else 'left'} heading {round(h):03d}, vectors for traffic"):
                    self.busy.add(m.cs); return True
        sim.log("unresolved", a=f.cs, b=g.cs); return False

    def act(self, sim):
        if sim.t < self.next_probe: return
        self.next_probe = sim.t + self.PROBE_S; B0.now = sim.t
        act, self.busy = sim.active(), set()
        for f in act: self.update_want(sim, f)
        self.meter(sim)
        for f, g in self.pairs(sim, act):                            # safety first
            if f.cs not in self.busy and g.cs not in self.busy and (tc := self.conflict(f, g)) is not None:
                sim.think(f.sector, f"Probe: {f.cs} and {g.cs} lose separation in {tc} s. Resolving.", cs=[f.cs, g.cs]); self.resolve(sim, f, g)
        for f in act:                                                # then move toward intent when the probe is clean
            if abs(f.cleared - f.want) < 1 or f.cs in self.busy: continue
            step = 1000 if f.want > f.cleared else -1000
            for l in range(int(f.want), int(f.cleared), -step):      # furthest clean level toward the wanted one
                if self.clean(sim, f, cleared=l):
                    self.say_alt(sim, f, l, "intent"); break


# ---------- B1: one brain, rolling horizon ----------
from collections import defaultdict
from functools import lru_cache

@lru_cache(maxsize=None)
def _desc_table(cruise, cap):
    """Idle-descent distance (NM) from each 1000 ft level down to the hand-off altitude."""
    tab, d = {HANDOFF_ALT: 0.0}, 0.0
    for a in range(HANDOFF_ALT + 1000, 46000, 1000):
        d += gs_at(a - 500, cruise, cap) * (1000 / ROD) / 60; tab[a] = d
    return tab

def desc_nm(alt, cruise, cap=0.0):
    tab = _desc_table(cruise, round(cap or 0)); a0 = max(HANDOFF_ALT, min(45000, int(alt // 1000 * 1000)))
    return tab.get(a0, 0.0) + (alt - a0) / 1000 * (tab.get(a0 + 1000, tab[a0]) - tab[a0])


class B1(B0):
    """One planner that sees every flight from first contact (concept B1). Each flight gets, once:
    a direct route avoiding hard SUA (same hand-off point as B0), a single climb clearance to cruise (CCO), and for arrivals a
    time slot at its corner post (time-based metering over the whole Center; departures get a release time). Every minute the
    slot is met by cruise speed (linear holding), a path stretch if speed is not enough, and holding only as a last resort;
    descent starts at the computed top of descent (CDO). Conflicts use an 8-minute probe; cheapest fix first:
    short lateral offset, then a level change for level traffic, a level-off only for climbing/descending traffic."""
    LOOK_S, REPLAN_S, NEED_S, VMIN, TOD_NM, VEC_S = 480, 60, 160, 0.85, 12, 120
    TACT_NM = 150                                                    # tactical in-trail spacing inside this distance to hand-off
    BUF_NM = 1.0                                                     # 4D probe ignores accel / descent slow-down: wider buffer

    def __init__(self):
        super().__init__(); self.seen, self.sta, self.slots, self.stretched, self.next_replan = set(), {}, defaultdict(list), set(), 0.0
        self.spd_lock, self.eta_now = {}, {}                             # spacing-speed locks (cs -> until), predicted hand-off times

    # --- timing model ---
    def eta_s(self, f, cap, path=None):
        """Time to the hand-off point at speed cap, integrating climb, cruise and the idle descent (10 s steps)."""
        pts = path or ([f.hold[:2] if f.hold else (f.x, f.y)] + f.path[f.wp:])
        R = sum(math.dist(p, q) for p, q in zip(pts, pts[1:])); alt, t, dsc = f.alt, 0.0, f.descending
        while R > 0 and t < 4 * 3600:
            if f.arr and (dsc or R <= desc_nm(alt, f.cruise, cap) + self.TOD_NM): dsc = True; alt = max(HANDOFF_ALT, alt - ROD / 6)
            elif alt < f.rfl - 1: alt = min(f.rfl, alt + roc(alt) / 6)
            R -= gs_at(alt, f.cruise, cap) / 360; t += 10
        return t

    def free_slot(self, stream, eta):
        t, moved = eta, True
        while moved:
            moved = False
            for s in sorted(self.slots[stream]):
                if abs(t - s) < self.NEED_S: t = s + self.NEED_S; moved = True
        return t

    def direct(self, sim, f, start=None):
        a = start or (f.x, f.y); hi = max(f.alt, f.rfl)
        r = sim.er.free_route(a, f.path[-1], list(range(HANDOFF_ALT, int(hi) + 1, 2000)) + [hi])
        return r[0][1:] if r else None

    # --- departures: release time so the slot is met without airborne delay ---
    def release(self, sim, sp):
        if not sp["arr"]: return 0
        f = sim._make(sp); d = self.direct(sim, f)
        path = [(f.x, f.y)] + (d or f.path[1:])
        eta = sim.t + self.eta_s(f, f.cruise, path); slot = self.free_slot(f.stream, eta)
        absorb = self.eta_s(f, f.cruise * self.VMIN, path) - (eta - sim.t)
        if slot - eta > absorb + 30: return round(slot - eta - absorb)
        self.sta[f.cs] = slot; self.slots[f.stream].append(slot); return 0

    # --- once per flight ---
    def plan(self, sim, f):
        d = self.direct(sim, f); rem, why = f.remaining(), "filed route kept"
        if d and sum(math.dist(p, q) for p, q in zip([(f.x, f.y)] + d, d)) < rem - 1:
            saved = rem - sum(math.dist(p, q) for p, q in zip([(f.x, f.y)] + d, d))
            if sim.issue(Instr("ROUTE", f.cs, f.sector, {"path": [list(q) for q in d]}), f"{f.cs}, cleared direct, hand-off point"): why = f"SUA-free direct, {saved:.0f} NM shorter"
        f.want = f.rfl
        if f.arr and f.cs not in self.sta:
            slot = self.free_slot(f.stream, sim.t + self.eta_s(f, f.cruise))
            self.sta[f.cs] = slot; self.slots[f.stream].append(slot)
        sim.think(f.sector, f"First contact {f.cs} {f.orig}-{f.dest}: {why}, one climb to FL{f.rfl / 100:.0f}" +
                  (f", slot at {f.stream} in {(self.sta[f.cs] - sim.t) / 60:.0f} min" if f.cs in self.sta else ""), cs=[f.cs])

    def reslot(self, f, eta):
        self.slots[f.stream].remove(self.sta[f.cs]); t = self.free_slot(f.stream, eta)
        self.sta[f.cs] = t; self.slots[f.stream].append(t); return t

    def stretch(self, sim, f, extra):
        pts = [(f.x, f.y)] + f.path[f.wp:]
        i = max(range(len(pts) - 1), key=lambda k: math.dist(pts[k], pts[k + 1])); p, q = pts[i], pts[i + 1]; L = math.dist(p, q)
        if L < 40: return False
        h = min(L / 2, math.sqrt(max(0.0, ((L + extra) / 2) ** 2 - (L / 2) ** 2)))
        nx, ny = (q[1] - p[1]) / L, -(q[0] - p[0]) / L; mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        for sgn in (1, -1):
            new = pts[1:i + 1] + [(mx + sgn * h * nx, my + sgn * h * ny)] + pts[i + 1:]
            ri = Instr("ROUTE", f.cs, f.sector, {"path": [list(v) for v in new], "why": "stretch"})
            path, wp = f.path, f.wp; f.path, f.wp = [(f.x, f.y)] + new, 1   # probe the new path (B2 DAL2117, CONUS 2026-12-10)
            try: ok = self.ok(sim, f)
            finally: f.path, f.wp = path, wp
            if ok and not sim.validate(ri) and sim.issue(ri, f"{f.cs}, path stretch for spacing"): return True
        return False

    # --- every minute: meet the slot ---
    def replan(self, sim, f):
        if f.vector: return
        if sim.er.sua_hits([(f.x, f.y)] + f.path[f.wp:], min(f.alt, f.cleared), max(f.alt, f.cleared, f.rfl if not f.descending else 0)):
            d = self.direct(sim, f)
            if d: sim.issue(Instr("ROUTE", f.cs, f.sector, {"path": [list(q) for q in d]}), f"{f.cs}, re-cleared direct")
        if f.arr and f.descending and not f.hold and f.remaining() < desc_nm(f.alt, f.cruise, f.spd_cmd) and (f.spd_cmd or 999) > 260:
            sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": 250}), f"{f.cs}, reduce speed 250 knots, descend via profile"); return   # behind the profile
        if not f.arr or f.cs not in self.sta or f.hold: return
        tgo, e_fast = self.slot_tgo(sim, f)
        cap, early = self.cap_for(f, tgo, e_fast)
        if early > 60 and f.cs not in self.stretched and f.remaining() > 80 and self.stretch(sim, f, early * cap / 3600 * 0.9):
            self.stretched.add(f.cs); sim.think(f.sector, f"{f.cs} is {early:.0f} s early for its slot even at minimum speed: path stretch.", cs=[f.cs])
        elif early > 60 and f.remaining() <= 45 and self.hold_ok(sim, f):
            sim.think(f.sector, f"{f.cs} is {early:.0f} s early, too close to hand-off to stretch: hold (last resort).", cs=[f.cs]); self.hold(sim, f, early)
        elif early > 60: self.reslot(f, sim.t + tgo - early)            # cannot lose the time: move up to an earlier free slot
        self.say_speed(sim, f, cap)

    def slot_tgo(self, sim, f):
        """Seconds until the slot (a lost slot is replaced by the next free one; near hand-off, spaced behind whoever is really ahead)."""
        tgo, e_fast = self.sta[f.cs] - sim.t, self.eta_s(f, f.cruise)
        if e_fast > tgo + 30: tgo = self.reslot(f, sim.t + e_fast) - sim.t    # slot lost (conflict fixes): take the next free one
        if f.remaining() <= self.TACT_NM:                                # last stretch: space behind whoever is really ahead
            mine = self.eta_now.get(f.cs, sim.t + e_fast)
            ahead = [e for cs, e in self.eta_now.items() if cs != f.cs and sim.fl[cs].stream == f.stream and e <= mine]
            lead = max(ahead + [sim.last_handoff.get(f.stream, -1e9)])
            tgo = max(tgo, lead + self.NEED_S - sim.t)
        return tgo, e_fast

    def vmin(self, f): return 250.0 if f.descending else max(250.0, f.cruise * self.VMIN)

    def cap_for(self, f, tgo, e_fast):
        """(speed cap that meets the slot, 0 = none; seconds still early at minimum speed)."""
        vmin, vmax = self.vmin(f), f.cruise
        if e_fast >= tgo - 10: return 0, 0.0
        e_slow = self.eta_s(f, vmin)
        if e_slow <= tgo: return vmin, tgo - e_slow
        lo, hi = vmin, vmax
        for _ in range(10):
            mid = (lo + hi) / 2
            if self.eta_s(f, mid) > tgo: lo = mid
            else: hi = mid
        return round(hi), 0.0

    def hold(self, sim, f, early):
        f.efc = sim.t + early
        return sim.issue(Instr("HOLD", f.cs, f.sector, {"efc": round(f.efc)}), f"{f.cs}, hold, expect further clearance in {round(early / 60)} minutes")

    def say_speed(self, sim, f, cap):
        cur, vmax = f.spd_cmd or 0, f.cruise
        if self.spd_lock.get(f.cs, 0) > sim.t: return
        if f.descending and not (cap and cap < (cur or vmax) - 8): return  # after top of descent: only slow down (keeps the profile)
        if cap and not self.clean(sim, f, spd=cap): return            # never slow into the path of traffic behind
        if (cap == 0 and cur) or (cap and abs(cap - (cur or vmax)) >= 8):
            sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": cap}), f"{f.cs}, " + (f"maintain {cap:.0f} knots" if cap else "resume normal speed"))

    def update_want(self, sim, f):
        if f.arr and f.remaining() <= desc_nm(f.alt, f.cruise, f.spd_cmd) + self.TOD_NM: f.want = HANDOFF_ALT   # top of descent: CDO
        elif not f.descending: f.want = f.rfl                                                         # CCO: straight to cruise

    def resolve(self, sim, f, g):
        opts = []
        for m in (f, g):
            if m.hold:                                                 # a hold stays put: move it up or down instead (west-s3002, 2026-12-10:
                for l in sorted({round(m.alt / 1000) * 1000 + k * 1000 for k in range(-2, 3)}, key=lambda l: abs(l - m.alt)):   # a departure's
                    opts.append((4, m, "A", l))                        # route ran through a hold at its level, climb and descent blocked)
                continue
            same_dir = abs((f.hdg - g.hdg + 180) % 360 - 180) < 45       # speed only separates traffic going the same way
            for dv in (-30, -60, 20) if same_dir else ():              # speed first (in-trail), within the speed envelope
                v = round(m.gs + dv)
                if 250 <= v <= m.cruise: opts.append((0.5 + abs(dv) / 60, m, "S", v))
            if m.vs() == 0:
                for dh in (20, -20, 35, -35): opts.append((1 + abs(dh) / 20, m, "V", dh))
                for dl in ((-2000,) if m.descending else (2000, -2000)): opts.append((3, m, "A", round(m.alt / 1000) * 1000 + dl))
            else:
                up = m.vs() > 0                                        # level off ahead, or at most 1000 ft back: never reverse the climb/descent
                for l in sorted({round(m.alt / 1000) * 1000 + k * 1000 for k in range(-2, 3)}, key=lambda l: abs(l - m.alt)):
                    if (l - m.alt if up else m.alt - l) > -1000: opts.append((5, m, "A", l))
                for dh in (30, -30): opts.append((6, m, "V", dh))
        for _, m, kind, v in sorted(opts, key=lambda o: (o[0], -o[1].t0)):
            if kind == "S":
                if self.clean(sim, m, spd=v) and sim.issue(Instr("SPEED", m.cs, m.sector, {"kt": v}), f"{m.cs}, maintain {v} knots for spacing"):
                    self.busy.add(m.cs); self.spd_lock[m.cs] = sim.t + 180; return True
            elif kind == "V":
                h = (m.hdg + v) % 360; vi = Instr("VECTOR", m.cs, m.sector, {"hdg": round(h), "dur": self.VEC_S})
                if not sim.validate(vi) and self.clean(sim, m, hdg=h) and sim.issue(Instr("VECTOR", m.cs, m.sector, {"hdg": round(h), "dur": self.VEC_S}),
                                                         f"{m.cs}, turn {'right' if v > 0 else 'left'} heading {round(h):03d} for traffic, then direct"):
                    self.busy.add(m.cs); return True
            elif HANDOFF_ALT - 1000 <= v <= m.ceil and v != m.cleared and self.clean(sim, m, cleared=v) and self.say_alt(sim, m, v, "traffic"):
                self.busy.add(m.cs); return True
        sim.log("unresolved", a=f.cs, b=g.cs); sim.think(f.sector, f"No clean option for {f.cs} / {g.cs} this cycle; will retry.", cs=[f.cs, g.cs]); return False

    def make_room(self, sim, f, alt):
        """Keep a climb/descent continuous: give the level traffic in the way a small offset or speed change instead.
        Succeeds only if, afterwards, the full climb/descent and every moved aircraft probe clean."""
        moves = []
        for g in self.near(sim, f):
            if g is f or self.conflict(f, g, cleared=alt) is None: continue
            if g.vs() != 0 or g.hold or g.cs in self.busy: return False
            for kind, v in (("S", round(g.gs - 30)), ("V", (g.hdg + 20) % 360), ("V", (g.hdg - 20) % 360), ("S", round(g.gs - 60))):
                opt = {"spd": v} if kind == "S" else {"hdg": v}
                if kind == "S" and not 250 <= v <= g.cruise: continue
                if self.conflict(f, g, cleared=alt, g_opt=opt) is None and self.clean(sim, g, **opt):
                    moves.append((g, kind, v)); break
            else: return False
        for g, kind, v in moves:
            i = Instr("SPEED", g.cs, g.sector, {"kt": v}) if kind == "S" else Instr("VECTOR", g.cs, g.sector, {"hdg": round(v), "dur": self.VEC_S})
            if sim.validate(i): return False
        for g, kind, v in moves:
            sim.issue(Instr("SPEED", g.cs, g.sector, {"kt": v}) if kind == "S" else Instr("VECTOR", g.cs, g.sector, {"hdg": round(v), "dur": self.VEC_S}),
                      f"{g.cs}, " + (f"maintain {v} knots" if kind == "S" else f"turn heading {round(v):03d}") + f" for {f.cs}'s continuous {'climb' if alt > f.alt else 'descent'}")
            self.busy.add(g.cs); self.spd_lock[g.cs] = sim.t + 180
        return bool(moves) and self.clean(sim, f, cleared=alt)

    def begin(self, sim):
        """Bookkeeping at the start of a probe cycle (shared with B2): first-contact plan, end of holds, predicted hand-off times."""
        self.next_probe = sim.t + self.PROBE_S; B0.now = sim.t
        act, self.busy = sim.active(), set()
        for f in act:
            if f.cs not in self.seen: self.seen.add(f.cs); self.plan(sim, f)
            if f.hold and sim.t >= f.efc: self.resume(sim, f)
        tick = sim.t >= self.next_replan
        if tick:
            self.next_replan = sim.t + self.REPLAN_S
            self.eta_now = {f.cs: sim.t + self.eta_s(f, f.spd_cmd) + (max(0.0, f.efc - sim.t) if f.hold else 0) for f in act if f.arr}
        return act, tick

    def act(self, sim):
        if sim.t < self.next_probe: return
        act, tick = self.begin(sim)
        if tick:
            for f in act: self.replan(sim, f)
        for f in act: self.update_want(sim, f)
        for f, g in self.pairs(sim, act):
            if f.cs not in self.busy and g.cs not in self.busy and (tc := self.conflict(f, g)) is not None:
                sim.think(f.sector, f"Probe: {f.cs} and {g.cs} lose separation in {tc} s. Resolving.", cs=[f.cs, g.cs]); self.resolve(sim, f, g)
        for f in act:
            if abs(f.cleared - f.want) < 1 or f.cs in self.busy: continue
            if not self.clean(sim, f, cleared=f.want) and self.make_room(sim, f, f.want): self.say_alt(sim, f, f.want, "cco/cdo"); continue
            step = 1000 if f.want > f.cleared else -1000
            for l in range(int(f.want), int(f.cleared), -step):
                if self.clean(sim, f, cleared=l): self.say_alt(sim, f, l, "intent"); break

BRAINS = {"b0": B0, "b1": B1}


# ---------- scenario ----------
PAIRS = [("KSFO", "KLAX", 3), ("KLAS", "KLAX", 3), ("KPHX", "KLAX", 3), ("KSFO", "KSAN", 2), ("KLAS", "KSAN", 2), ("KPHX", "KSAN", 2),
         ("KLAX", "KLAS", 2), ("KSAN", "KLAS", 1), ("KLAX", "KPHX", 2), ("KSAN", "KPHX", 1), ("KLAX", "KSFO", 2), ("KSAN", "KSFO", 1),
         ("KSFO", "KLAS", 1), ("KLAS", "KSFO", 1)]
AIRLINES = ["SWA", "UAL", "AAL", "DAL", "ASA", "SKW", "JBU", "NKS"]
# v0.3, three Centers: departure TRACON to arrival TRACON for every pair (weights = relative daily frequency, rough)
PAIRS_WEST = [(o, d, w) for a, b, w in [("KSFO", "KLAX", 3), ("KSFO", "KLAS", 2), ("KSFO", "KSAN", 2), ("KSFO", "KPHX", 2), ("KOAK", "KLAX", 1),
              ("KOAK", "KLAS", 1), ("KSJC", "KLAX", 1), ("KSMF", "KLAX", 1), ("KSMF", "KSAN", 1), ("KLAX", "KLAS", 2), ("KLAX", "KPHX", 2),
              ("KSAN", "KPHX", 1), ("KLAS", "KPHX", 1), ("KSAN", "KLAS", 1), ("KLAX", "KABQ", 1), ("KLAX", "KTUS", 1), ("KPHX", "KABQ", 1),
              ("KOAK", "KPHX", 1)] for o, d in ((a, b), (b, a))]

def clip(path, d0, d1):
    out, acc = [], 0.0
    def at(p, q, s): return (p[0] + (q[0] - p[0]) * s, p[1] + (q[1] - p[1]) * s)
    for p, q in zip(path, path[1:]):
        L = math.dist(p, q)
        if L == 0: continue
        if acc <= d0 < acc + L: out.append(at(p, q, (d0 - acc) / L))
        if d0 < acc + L and acc < d1 and acc > d0: out.append(p)
        if acc < d1 <= acc + L: out.append(at(p, q, (d1 - acc) / L)); break
        acc += L
    return out

def span(er, path, orig, dest):
    """Along-path distances where the Center owns the flight: past the origin TRACON ring (or the Center entry),
    up to the destination TRACON ring (or the Center exit)."""
    samples, acc = [], 0.0
    for p, q in zip(path, path[1:]):
        n = max(1, int(math.dist(p, q)))
        for i in range(n): samples.append((acc + math.dist(p, q) * i / n, (p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n)))
        acc += math.dist(p, q)
    ok = [d for d, p in samples if er.in_center(p) and math.dist(p, er.airports[orig]["xy"]) >= TRACON_NM and math.dist(p, er.airports[dest]["xy"]) >= TRACON_NM]
    return (ok[0], ok[-1]) if ok else None

def scenario(er, seed=0, n=48, minutes=90, peak=False):
    """Seeded traffic. peak=True: demand rises to a peak in the middle of the window and falls again (supervisor scenarios)."""
    rng, cache, out, last = random.Random(seed), {}, [], {}
    pool = [(o, d) for o, d, w in (PAIRS if len(er.ids) == 1 else PAIRS_WEST) for _ in range(w) if o in er.airports and d in er.airports]
    for k in range(n):
        o, d = rng.choice(pool)
        if (o, d) not in cache:
            a, b = er.airports[o]["xy"], er.airports[d]["xy"]
            r = er.airway_route(a, b); cache[(o, d)] = (r[0] if r else [a, b])
        full = cache[(o, d)]; sp = span(er, full, o, d)
        if not sp: continue
        path = clip(full, *sp)
        if len(path) < 2: continue
        dist = sum(math.dist(p, q) for p, q in zip(full, full[1:]))
        east = 0 <= math.degrees(math.atan2(full[-1][0] - full[0][0], full[-1][1] - full[0][1])) % 360 < 180
        band = [25000, 27000, 29000] if dist < 260 else [31000, 33000, 35000] if dist < 400 else [35000, 37000, 39000]
        rfl = rng.choice(band) + (0 if east else 1000)
        actype = rng.choice(["B738", "B738", "A321", "E175", "B789"])
        rfl = min(rfl, TYPES[actype][3] - 2000)
        start_inside = math.dist(path[0], er.airports[o]["xy"]) < TRACON_NM + 2
        at = rng.triangular(0, minutes * 60, minutes * 30) if peak else rng.uniform(0, minutes * 60)
        key = ((o, d) if len(er.ids) > 1 else o) if start_inside else ("entry", o, d)   # WEST: 3 min per departure route, not per airport
        at = max(at, last.get(key, -1e9) + 180); last[key] = at      # departures / entries no closer than 3 min
        cs = f"{rng.choice(AIRLINES)}{rng.randint(100, 2999)}"
        while cs in {o["cs"] for o in out}: cs = f"{rng.choice(AIRLINES)}{rng.randint(100, 2999)}"   # callsigns are unique
        out.append(dict(at=round(at), cs=cs, actype=actype, orig=o, dest=d, path=path,
                        rfl=rfl, arr=er.in_center(er.airports[d]["xy"]), alt=12000 if start_inside else rfl, dep=start_inside))
    return sorted(out, key=lambda s: s["at"])


def run(er=None, brain=None, seed=0, n=48, minutes=90, max_t=4 * 3600, peak=False, supervisor=False):
    er = er or EnRoute("ZLA"); sim = ErSim(er, seed); sim.brain = brain or B0()
    if supervisor: sim.supervisor = Supervisor(sim)
    for s in scenario(er, seed, n, minutes, peak): sim.add(s)
    max_t = max(max_t, minutes * 60 + 3 * 3600)
    while not sim.finished() and sim.t < max_t: sim.step()
    return sim


def compare_table(er, seeds, n, minutes, brains=None):
    """Markdown table, totals over all flights of all seeds; per-flight values divide by the flight count."""
    brains = brains or BRAINS
    rows = [("Losses of separation / hard-SUA infringements", lambda T, F: f"{T['losses']} / {T['sua_infringements']}"),
            ("Validator rejections", lambda T, F: T["rejections"]),
            ("MIT violations at hand-off", lambda T, F: T["mit_violations"]),
            ("Arrivals at or below 11,000 ft at hand-off", lambda T, F: f"{100 * T['arrival_alt_ok'] / T['arrivals']:.1f} %"),
            ("Level flight while climbing / descending (min per flight)", lambda T, F: f"{T['level_climb_min'] / F:.2f} / {T['level_desc_min'] / F:.2f}"),
            ("Holding (min per flight)", lambda T, F: f"{T['hold_min'] / F:.2f}"),
            ("Upstream entry + departure release delay (min per flight)", lambda T, F: f"{(T['entry_delay_min'] + T['release_delay_min']) / F:.2f}"),
            ("Flight time in ZLA (min per flight)", lambda T, F: f"{T['time_min'] / F:.1f}"),
            ("Track miles / great-circle", lambda T, F: f"{T['flown_nm'] / T['great_circle_nm']:.3f}"),
            ("Fuel (relative model, kg per flight)", lambda T, F: f"{1000 * T['fuel_t'] / F:.0f}"),
            ("Instructions incl. hand-offs (per flight)", lambda T, F: f"{T['instr_per_flight'] / seeds:.1f}"),
            ("Learned brain: instructions from the net / from the shield", lambda T, F: f"{T['net_actions']:.0f} / {T['shield_fixes']:.0f}" if "net_actions" in T else "-")]
    tot = {}
    for b in brains:
        T = defaultdict(float)
        for seed in range(seeds):
            br = brains[b](); m = run(er, br, seed, n, minutes).summary(); m.update(getattr(br, "b2", {}))
            for k, v in m.items():
                if isinstance(v, (int, float)): T[k] += v
        tot[b] = T
    out = [f"| Metric ({seeds} seeds x {n} flights) | " + " | ".join(b.upper() for b in tot) + " |", "|---|" + "---|" * len(tot)]
    for T in tot.values():
        for k, v in T.items(): T[k] = int(v) if v == int(v) else v
    for name, fn in rows: out.append(f"| {name} | " + " | ".join(str(fn(T, T["flights"])) for T in tot.values()) + " |")
    return "\n".join(out)


def export_web(sims, out, every=20, extra=None, split=False):
    """All runs (same seed, different brains) into one file, so the viewer can switch brains. every: seconds between frames.
    split: frames, events and routes go to one file per run, which the viewer loads when that run is picked (CONUS: one file
    would be 56 MB)."""
    runs = {**web_runs(sims, every, cap=None if split else 12000), **(extra or {})}
    for k, r in runs.items() if split else ():
        part = {p: r.pop(p) for p in ("frames", "events", "routes")}
        r["end"], r["part"] = part["frames"][-1][0], f"{out.stem}_{k}.js"
        (out.parent / r["part"]).write_text(f"Object.assign(ERRUNS.{k}," + json.dumps(part, separators=(",", ":")) + ");\n")
    out.write_text("window.ERRUNS=" + json.dumps(runs, separators=(",", ":")) + ";\n")


def web_runs(sims, every, cap=12000):
    from .oversight import review
    runs = {}
    for sim in sims:
        frames = [fr for fr in sim.frames if fr[0] % every == 0]
        instr = [e for e in sim.ev if e["type"] in ("instr", "think", "separation_loss", "nmac", "close_call", "sua_infringement", "rejected", "unresolved", "handoff_tracon", "exit_center", "spawn")]
        sup = sim.supervisor
        runs[type(sim.brain).__name__] = dict(frames=frames, fuel=[p for p in sim.fuel_curve if p[0] % every == 0], events=instr[:cap], region=sim.er.artcc, positions=sup.timeline if sup else None, cap=sup.CAP if sup else None, metrics={**sim.summary(), **getattr(sim.brain, "b2", {})}, brain=type(sim.brain).__name__,
                                              incidents=review(sim.ev), routes={f.cs: [[round(p[0], 1), round(p[1], 1)] for p in f.path] for f in sim.fl.values()})
    return runs


if __name__ == "__main__":
    import argparse, pathlib
    ap = argparse.ArgumentParser(); ap.add_argument("--seed", type=int, default=0); ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--minutes", type=int, default=90); ap.add_argument("--brain", default="all", choices=[*BRAINS, "b2", "b2_noshield", "b3", "all"])
    ap.add_argument("--compare", type=int, metavar="SEEDS", help="print the B0 vs B1 table over seeds 0..SEEDS-1 and exit")
    ap.add_argument("--region", default="ZLA", help="ZLA, or WEST (ZLA + ZOA + ZAB, v0.3)"); ap.add_argument("--peak", action="store_true")
    ap.add_argument("--supervisor", action="store_true", help="sector supervisor opens and closes positions with the traffic")
    a = ap.parse_args()
    from .b2 import B2, B2NoShield, WEIGHTS                          # learned brain, if trained (python -m atmsim.b2_train)
    from .b3 import B3, WEIGHTS3                                    # RL fine-tune of B2 (python -m atmsim.b3_train)
    if WEIGHTS.exists(): BRAINS.update(b2=B2)
    if WEIGHTS3.exists(): BRAINS.update(b3=B3)
    if WEIGHTS.exists(): BRAINS.update(b2_noshield=B2NoShield)        # ablation: table only, not on the web map
    root = pathlib.Path(__file__).resolve().parent.parent; er, sims = EnRoute(a.region), []
    tag = "" if a.region == "ZLA" else "_" + a.region.lower()
    if a.compare:
        print(compare_table(er, a.compare, a.n, a.minutes)); raise SystemExit
    for b in ([k for k in BRAINS if k != "b2_noshield"] if a.brain == "all" else [a.brain]):
        sim = run(er, brain=BRAINS[b](), seed=a.seed, n=a.n, minutes=a.minutes, peak=a.peak, supervisor=a.supervisor); sims.append(sim)
        out = root / "runs" / f"er{tag}_{b}_s{a.seed}"; out.mkdir(parents=True, exist_ok=True)
        (out / "events.jsonl").write_text("\n".join(json.dumps(e) for e in sim.ev))
        m = sim.summary(); (out / "metrics.json").write_text(json.dumps(m, indent=1)); print(b, json.dumps(m))
    export_web(sims, root / "web" / f"enroute_run{tag}.js", every=20 if a.region == "ZLA" else 40)
