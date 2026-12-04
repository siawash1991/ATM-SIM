"""En-route kernel (E2): flights inside one ARTCC from departure-TRACON exit to arrival-TRACON entry, controlled by a
pluggable "brain" (B0 = today's sector-tactical style). Units: NM, ft, kt, s; frame = EnRoute (azimuthal equidistant NM).

Like the airport sim, every instruction goes through `ErSim.issue` -> `validate` (deterministic safety net) before it is applied,
and a truth monitor counts real separation losses independently of what any controller believes.

ponytail: point mass with instant turns, no wind, TRACONs are 30 NM rings, sectors are synthetic (FAA sector maps are not
public), fuel from a fixed per-type fuel-flow table (swap in OpenAP), linear-extrapolation conflict probe."""
import json, math, random
from dataclasses import dataclass, field
from .sim import Instr
from .enroute import EnRoute, inside, path_hits, HARD_SUA

SEP_NM, SEP_FT = 5.0, 1000.0
TRACON_NM = 30.0          # TRACON approximated as a ring around the airport
HANDOFF_ALT = 11000       # arrival crossing restriction at the TRACON boundary
STRATUM = 24000           # sector split: FL240 and above = high sector
DT = 4.0
ROD = 2300.0              # idle descent rate, fpm
HOLD_R = 4.0              # holding circle radius, NM
# type: (wake cat, cruise ground speed kt, cruise fuel flow kg/h, ceiling ft)  -- rough public figures, relative use only
TYPES = {"B738": ("M", 450, 2500, 41000), "A321": ("M", 450, 2600, 39000), "E175": ("M", 430, 1800, 41000), "B789": ("H", 485, 5600, 43000)}
FUEL_K = {"C": 2.0, "R": 1.0, "D": 0.35, "H": 1.1}   # phase multipliers on cruise fuel flow (climb/cruise/descent/hold)

def roc(alt): return 2500.0 if alt < 10000 else 2000.0 if alt < 25000 else 1100.0      # climb rate, fpm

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
        v = self.cruise if self.alt >= STRATUM else 250 if self.alt < 10000 else 320 + (self.alt - 10000) / (STRATUM - 10000) * (self.cruise - 320)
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
        self.loss_open, self.sua_seen = set(), set()
        self.stats = dict(losses=0, sua_infringements=0, rejections=0, instructions=0, handoffs=0, mit_violations=0, min_mit_nm=99.0, entry_delay_min=0.0)
        self.last_handoff = {}
        seeds = [a for a in ("KLAX", "KLAS", "KSAN", "KPSP") if a in er.airports]
        self.sector_seeds = {a: er.airports[a]["xy"] for a in seeds}
        self.sua_box = [(s, min(p[0] for poly in s["polys"] for p in poly[0]), max(p[0] for poly in s["polys"] for p in poly[0]),
                         min(p[1] for poly in s["polys"] for p in poly[0]), max(p[1] for poly in s["polys"] for p in poly[0])) for s in er.sua if s["type"] in HARD_SUA]

    def log(self, type, **kw): self.ev.append({"t": round(self.t), "type": type, **kw})

    # ---------- traffic ----------
    def add(self, spec): self.queue.append(spec); self.queue.sort(key=lambda s: s["at"])

    def _spawn(self, sp):
        cat, cruise, ff, ceil = TYPES[sp["actype"]]
        a = dict(cs=sp["cs"], actype=sp["actype"], cat=cat, orig=sp["orig"], dest=sp["dest"], path=sp["path"], rfl=sp["rfl"],
                 cruise=cruise, ff=ff, ceil=ceil, arr=sp["arr"], x=sp["path"][0][0], y=sp["path"][0][1], alt=sp["alt"], t0=self.t)
        f = Flight(**a); f.cleared = f.want = f.alt
        if f.arr:                                                    # corner post = quadrant of the TRACON entry point
            dx, dy = (f.path[-1][0] - self.er.airports[f.dest]["xy"][0], f.path[-1][1] - self.er.airports[f.dest]["xy"][1])
            f.stream = f"{f.dest}-{'N' if dy >= 0 else 'S'}{'E' if dx >= 0 else 'W'}"
        f.at_cruise = f.alt >= f.rfl - 100; f.gs = f.target_gs()
        f.hdg = math.degrees(math.atan2(f.path[1][0] - f.x, f.path[1][1] - f.y)) % 360
        f.sector = self.sector_of(f); self.fl[f.cs] = f
        self.log("spawn", cs=f.cs, actype=f.actype, orig=f.orig, dest=f.dest, alt=round(f.alt), rfl=f.rfl, sector=f.sector)

    def sector_of(self, f):
        name = min(self.sector_seeds, key=lambda k: math.dist(self.sector_seeds[k], (f.x, f.y))) if self.sector_seeds else "ZLA"
        return f"{name[1:]}-{'H' if f.alt >= STRATUM else 'L'}"

    # ---------- instructions: validate (safety net) then apply ----------
    def validate(self, i):
        f = self.fl.get(i.cs)
        if not f or f.done: return "UNKNOWN_CALLSIGN"
        if i.type == "ALT":
            alt = i.p["alt"]
            if not (1000 <= alt <= f.ceil) or alt % 1000: return "ALT_OUT_OF_BOUNDS"
            lo, hi = min(f.alt, alt), max(f.alt, alt)
            for g in self.fl.values():   # never clear through/into a level occupied by traffic that is already within 5 NM
                if g is not f and not g.done and math.dist((f.x, f.y), (g.x, g.y)) < SEP_NM and lo - SEP_FT < g.alt < hi + SEP_FT and abs(alt - f.alt) > 1:
                    return "ALT_THROUGH_TRAFFIC"
        if i.type == "SPEED" and i.p["kt"] and not (220 <= i.p["kt"] <= f.cruise * 1.05): return "SPEED_OUT_OF_BOUNDS"
        if i.type == "HOLD":
            h = math.radians(f.hdg); cx, cy = f.x + HOLD_R * math.cos(h), f.y - HOLD_R * math.sin(h)
            circle = [(cx + HOLD_R * math.cos(k * math.pi / 8), cy + HOLD_R * math.sin(k * math.pi / 8)) for k in range(17)]
            lo, hi = min(f.alt, f.cleared), max(f.alt, f.cleared)
            if any(s["type"] in HARD_SUA and s["floor"] < hi + 1 and s["ceil"] > lo and any(path_hits(circle, p) for p in s["polys"]) for s in self.er.sua): return "HOLD_IN_SUA"
        if i.type == "VECTOR":
            h = math.radians(i.p["hdg"]); d = f.gs * i.p["dur"] / 3600
            leg = [(f.x, f.y), (f.x + d * math.sin(h), f.y + d * math.cos(h))]
            if self.er.sua_hits(leg, f.alt): return "VECTOR_INTO_SUA"
        return None

    def issue(self, i, text=""):
        why = self.validate(i)
        if why: self.stats["rejections"] += 1; self.log("rejected", cs=i.cs, itype=i.type, reason=why, p=i.p); return False
        f = self.fl[i.cs]; f.s["instr"] += 1; self.stats["instructions"] += 1
        if i.type == "ALT":
            f.cleared = i.p["alt"]
            if f.cleared < f.alt - 1 and f.cleared < f.rfl - 100: f.descending = True; f.at_cruise = True
        elif i.type == "SPEED": f.spd_cmd = i.p["kt"] or 0.0
        elif i.type == "HOLD":
            h = math.radians(f.hdg); cx, cy = f.x + HOLD_R * math.cos(h), f.y - HOLD_R * math.sin(h)
            f.hold = (cx, cy, math.atan2(f.y - cy, f.x - cx))
        elif i.type == "RESUME": f.hold = None
        elif i.type == "VECTOR": f.vector = (i.p["hdg"], self.t + i.p["dur"])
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
        vs = f.vs(); f.alt = min(f.cleared, f.alt + vs * DT / 60) if vs > 0 else max(f.cleared, f.alt + vs * DT / 60) if vs < 0 else f.alt
        if f.alt >= f.rfl - 100: f.at_cruise = True
        ph = f.phase(); f.s["fuel_kg"] += f.ff * FUEL_K[ph] * (1.15 if ph == "R" and f.alt < 20000 else 1.0) * DT / 3600
        if ph == "H": f.s["hold_s"] += DT
        elif vs == 0 and not f.at_cruise: f.s["level_climb_s"] += DT
        elif vs == 0 and f.descending and f.arr and f.alt > HANDOFF_ALT + 100: f.s["level_desc_s"] += DT
        sec = self.sector_of(f)
        if sec != f.sector: self.stats["handoffs"] += 1; f.s["instr"] += 1; self.log("handoff", cs=f.cs, frm=f.sector, to=sec); f.sector = sec

    def _finish(self, f):
        f.done = True
        if f.arr:
            prev = self.last_handoff.get(f.stream)
            if prev is not None:
                gap = (self.t - prev) * 250 / 3600; self.stats["min_mit_nm"] = round(min(self.stats["min_mit_nm"], gap), 1)
                if gap < B0.MIT_NM - 0.5: self.stats["mit_violations"] += 1
            self.last_handoff[f.stream] = self.t
        self.log("handoff_tracon" if f.arr else "exit_center", cs=f.cs, alt=round(f.alt), gs=round(f.gs), dest=f.dest,
                 ok=bool(not f.arr or f.alt <= HANDOFF_ALT + 500))

    def _monitor(self):
        act = [f for f in self.fl.values() if not f.done]
        for i, f in enumerate(act):
            for g in act[i + 1:]:
                k = (f.cs, g.cs); bad = math.dist((f.x, f.y), (g.x, g.y)) < SEP_NM and abs(f.alt - g.alt) < SEP_FT - 1
                if bad and k not in self.loss_open:
                    self.loss_open.add(k); self.stats["losses"] += 1
                    self.log("separation_loss", a=f.cs, b=g.cs, nm=round(math.dist((f.x, f.y), (g.x, g.y)), 2), ft=round(abs(f.alt - g.alt)))
                elif not bad: self.loss_open.discard(k)
        if int(self.t) % 20 == 0:
            for f in act:
                for s, x0, x1, y0, y1 in self.sua_box:
                    if x0 <= f.x <= x1 and y0 <= f.y <= y1 and s["floor"] <= f.alt < s["ceil"] and (f.cs, s["name"]) not in self.sua_seen \
                            and any(inside((f.x, f.y), p) for p in s["polys"]):
                        self.sua_seen.add((f.cs, s["name"])); self.stats["sua_infringements"] += 1; self.log("sua_infringement", cs=f.cs, sua=s["name"])

    def step(self):
        while self.queue and self.queue[0]["at"] <= self.t:
            sp = self.queue.pop(0)
            if any(math.dist(sp["path"][0], (g.x, g.y)) < 2 * SEP_NM and abs(sp["alt"] - g.alt) < SEP_FT for g in self.active()):
                sp["at"] += 30; self.stats["entry_delay_min"] += 0.5; self.add(sp); break   # upstream keeps it until the hand-off is clean
            self._spawn(sp)
        if self.brain: self.brain.act(self)
        for f in list(self.fl.values()):
            if not f.done: self._move(f)
        self._monitor()
        if int(self.t) % 20 == 0:
            self.frames.append([int(self.t)] + [[f.cs, round(f.x, 1), round(f.y, 1), round(f.alt / 100), round(f.gs), round(f.hdg), f.phase(), f.sector]
                                                for f in self.fl.values() if not f.done])
        self.t += DT

    def active(self): return [f for f in self.fl.values() if not f.done]
    def finished(self): return not self.queue and not self.active()

    def summary(self):
        fs = list(self.fl.values()); n = max(1, len(fs)); arr = [f for f in fs if f.arr]
        tot = lambda k: sum(f.s[k] for f in fs)
        gc = sum(math.dist(f.path[0], f.path[-1]) for f in fs)
        return dict(flights=len(fs), completed=sum(f.done for f in fs), **self.stats,
                    level_climb_min=round(tot("level_climb_s") / 60, 1), level_desc_min=round(tot("level_desc_s") / 60, 1),
                    hold_min=round(tot("hold_s") / 60, 1), fuel_t=round(tot("fuel_kg") / 1000, 2),
                    flown_nm=round(tot("flown_nm")), great_circle_nm=round(gc), track_ratio=round(tot("flown_nm") / max(gc, 1), 3),
                    instr_per_flight=round((self.stats["instructions"] + self.stats["handoffs"]) / n, 2),
                    arrivals=len(arr), arrival_alt_ok=sum(1 for e in self.ev if e["type"] == "handoff_tracon" and e["ok"]))


# ---------- B0: today's sector-tactical controllers ----------
class B0:
    """Sector controllers as one object (ownership = f.sector). Today's habits, on purpose (speed restrictions stay until hand-off):
    filed airways, 5-min conflict probe, altitude-first resolution, low/high stratum hand-off with a coordination delay
    (step climbs/descents), descent started by distance, miles-in-trail at the TRACON boundary by speed then holding."""
    PROBE_S, LOOK_S, MIT_NM, METER_NM, COORD_S, BUF_NM = 12, 300, 10.0, 150.0, 90, 0.5

    def __init__(self): self.next_probe = 0.0

    # --- probe ---
    @staticmethod
    def pos(f, t, cleared=None, hdg=None):
        c = f.cleared if cleared is None else cleared
        vs = roc(f.alt) if c > f.alt + 1 else -ROD if c < f.alt - 1 else 0
        alt = min(c, f.alt + vs * t / 60) if vs > 0 else max(c, f.alt + vs * t / 60)
        if f.hold: return f.hold[0], f.hold[1], alt
        d = f.gs * t / 3600
        if hdg is not None or f.vector:                              # straight line on a vector
            h = math.radians(hdg if hdg is not None else f.vector[0]); return f.x + d * math.sin(h), f.y + d * math.cos(h), alt
        p = (f.x, f.y)                                              # otherwise follow the cleared route through its waypoints
        for q in f.path[f.wp:]:
            L = math.dist(p, q)
            if d <= L: return p[0] + (q[0] - p[0]) * d / L, p[1] + (q[1] - p[1]) * d / L, alt
            d -= L; p = q
        return p[0], p[1], alt

    def conflict(self, f, g, cleared=None, hdg=None):
        if math.dist((f.x, f.y), (g.x, g.y)) > (f.gs + g.gs) * self.LOOK_S / 3600 + SEP_NM + 2 * HOLD_R: return None
        sep = SEP_NM + self.BUF_NM + (HOLD_R if f.hold or g.hold else 0)
        for t in range(0, self.LOOK_S + 1, 10):
            a, b = self.pos(f, t, cleared, hdg), self.pos(g, t)
            if math.dist(a[:2], b[:2]) < sep and abs(a[2] - b[2]) < SEP_FT - 1: return t
        return None

    def clean(self, sim, f, cleared=None, hdg=None):
        return all(self.conflict(f, g, cleared, hdg) is None for g in sim.active() if g is not f)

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
                    if sim.t >= f.efc: sim.issue(Instr("RESUME", f.cs, f.sector, {}), f"{f.cs}, resume own navigation")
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
                if self.clean(sim, m, hdg=h) and sim.issue(Instr("VECTOR", m.cs, m.sector, {"hdg": round(h), "dur": 180}),
                                                         f"{m.cs}, turn {'right' if dh > 0 else 'left'} heading {round(h):03d}, vectors for traffic"):
                    self.busy.add(m.cs); return True
        sim.log("unresolved", a=f.cs, b=g.cs); return False

    def act(self, sim):
        if sim.t < self.next_probe: return
        self.next_probe = sim.t + self.PROBE_S
        act, self.busy = sim.active(), set()
        for f in act: self.update_want(sim, f)
        self.meter(sim)
        for i, f in enumerate(act):                                  # safety first
            for g in act[i + 1:]:
                if f.cs not in self.busy and g.cs not in self.busy and self.conflict(f, g) is not None: self.resolve(sim, f, g)
        for f in act:                                                # then move toward intent when the probe is clean
            if abs(f.cleared - f.want) < 1 or f.cs in self.busy: continue
            step = 1000 if f.want > f.cleared else -1000
            for l in range(int(f.want), int(f.cleared), -step):      # furthest clean level toward the wanted one
                if self.clean(sim, f, cleared=l):
                    self.say_alt(sim, f, l, "intent"); break


# ---------- scenario ----------
PAIRS = [("KSFO", "KLAX", 3), ("KLAS", "KLAX", 3), ("KPHX", "KLAX", 3), ("KSFO", "KSAN", 2), ("KLAS", "KSAN", 2), ("KPHX", "KSAN", 2),
         ("KLAX", "KLAS", 2), ("KSAN", "KLAS", 1), ("KLAX", "KPHX", 2), ("KSAN", "KPHX", 1), ("KLAX", "KSFO", 2), ("KSAN", "KSFO", 1),
         ("KSFO", "KLAS", 1), ("KLAS", "KSFO", 1)]
AIRLINES = ["SWA", "UAL", "AAL", "DAL", "ASA", "SKW", "JBU", "NKS"]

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

def scenario(er, seed=0, n=48, minutes=90):
    rng, cache, out, last = random.Random(seed), {}, [], {}
    pool = [(o, d) for o, d, w in PAIRS for _ in range(w) if o in er.airports and d in er.airports]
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
        at = rng.uniform(0, minutes * 60)
        key = (o if start_inside else ("entry", o, d))
        at = max(at, last.get(key, -1e9) + 180); last[key] = at      # departures / entries no closer than 3 min
        out.append(dict(at=round(at), cs=f"{rng.choice(AIRLINES)}{rng.randint(100, 2999)}", actype=actype, orig=o, dest=d, path=path,
                        rfl=rfl, arr=er.in_center(er.airports[d]["xy"]), alt=12000 if start_inside else rfl))
    return sorted(out, key=lambda s: s["at"])


def run(er=None, brain=None, seed=0, n=48, minutes=90, max_t=4 * 3600):
    er = er or EnRoute("ZLA"); sim = ErSim(er, seed); sim.brain = brain or B0()
    for s in scenario(er, seed, n, minutes): sim.add(s)
    while not sim.finished() and sim.t < max_t: sim.step()
    return sim


def export_web(sim, out):
    instr = [e for e in sim.ev if e["type"] in ("instr", "separation_loss", "sua_infringement", "rejected", "unresolved", "handoff_tracon", "exit_center", "spawn")]
    d = dict(frames=sim.frames, events=instr[:4000], metrics=sim.summary(), brain=type(sim.brain).__name__,
             routes={f.cs: [[round(p[0], 1), round(p[1], 1)] for p in f.path] for f in sim.fl.values()})
    out.write_text("window.ERRUN=" + json.dumps(d, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    import argparse, pathlib
    ap = argparse.ArgumentParser(); ap.add_argument("--seed", type=int, default=0); ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--minutes", type=int, default=90); a = ap.parse_args()
    root = pathlib.Path(__file__).resolve().parent.parent
    sim = run(seed=a.seed, n=a.n, minutes=a.minutes)
    out = root / "runs" / f"er_b0_s{a.seed}"; out.mkdir(parents=True, exist_ok=True)
    (out / "events.jsonl").write_text("\n".join(json.dumps(e) for e in sim.ev))
    m = sim.summary(); (out / "metrics.json").write_text(json.dumps(m, indent=1)); print(json.dumps(m, indent=1))
    export_web(sim, root / "web" / "enroute_run.js")
