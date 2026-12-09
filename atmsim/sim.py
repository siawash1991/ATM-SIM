"""Tick-based ATC simulation kernel. Deterministic given (world, scenario, seed, readback_error).

The sim owns time. Agents are plain objects with `act(obs, world) -> [Instr]`; every Instr passes through
`Sim.validate` (the deterministic safety net) before it is spoken, and is applied only after the pilot reads it back.
Simplifications (ponytail): point-mass flight, no wind drift, one runway in use, no hold-short/runway crossings,
head-on taxi deadlocks not resolved. Add when a scenario needs them."""
import heapq, math, random
from collections import defaultdict
from dataclasses import dataclass, field
from .world import NM, FT, vec_to_hdg
from . import phraseology as ph

KT = 0.514444                                   # m/s per knot
# ICAO legacy wake minima in NM (lead, follow); everything else = 3 NM radar minimum. Unverified [M]: check Doc 4444 / JO 7110.126.
WAKE = {("H", "H"): 4.0, ("H", "M"): 5.0, ("H", "L"): 6.0, ("M", "L"): 5.0}
def wake_min(lead, follow): return WAKE.get((lead, follow), 3.0)

V_EXIT, DECEL_ROLL, TAXI_V = 14.0, 2.5, 8.0     # m/s, m/s^2, m/s
TD_S = 300.0                                    # touchdown point past threshold (m)

@dataclass
class Instr:
    type: str; cs: str; role: str; p: dict = field(default_factory=dict)

@dataclass
class Flight:
    cs: str; call: str; actype: str; cat: str; vapp: float
    x: float; y: float; alt: float; spd: float; hdg: float
    freq: str = "APP"; mode: str = "AIR"
    nav: list = field(default_factory=list)
    tgt_alt: float = 0.0; tgt_spd: float = 0.0; ordered_spd: float = 0.0
    ils: bool = False; cleared_land: bool = False; on_rwy: bool = False
    exit_node: object = None; exit_s: float = 0.0
    route: list = field(default_factory=list); cur_node: object = None; stand: object = None
    flags: set = field(default_factory=set); t: dict = field(default_factory=dict)

class Sim:
    def __init__(self, world, rwy, seed=0, readback_error=0.0, wind=(0, 0), altimeter="3008"):
        self.w, self.rwy, self.rw = world, rwy, world.runways[rwy]
        self.rng, self.rb_err, self.wind, self.altimeter = random.Random(seed), readback_error, wind, altimeter
        self.t, self.fl, self.q, self._n = 0.0, {}, [], 0
        self.busy, self.ev, self.radio, self.frames = {}, [], [], []
        self.assign, self.feedback, self.pending, self.controllers = {}, [], defaultdict(int), []
        self.faf = self.rw.point(-7 * NM)
        self.stats = defaultdict(float); self.stats["min_final_gap_nm"] = 99.0; self.stats["min_air_sep_nm"] = 99.0
        self._open_pairs = set()

    # ---------- plumbing ----------
    def log(self, type, **kw): self.ev.append({"t": round(self.t, 1), "type": type, **kw})
    def _at(self, t, fn): self._n += 1; heapq.heappush(self.q, (t, self._n, fn))
    def freq(self, role): return self.w.freqs.get(role)

    def say(self, role, who, text, done=None):
        """One transmission at a time per frequency (half-duplex): later speakers wait."""
        t0 = max(self.t, self.busy.get(role, 0.0)); t1 = t0 + 1.2 + 0.4 * len(text.split()); self.busy[role] = t1
        self.radio.append({"t0": round(t0, 1), "t1": round(t1, 1), "ch": role, "freq": self.freq(role), "who": who, "text": text})
        self.stats["radio_" + role] += t1 - t0
        if done: self._at(t1, done)

    def spawn(self, at, spec): self._at(at, lambda: self._spawn(spec))

    def transition(self, x, y):
        """TRACON route from an entry point to the FAF: straight in from the approach side, else downwind + base on the entry
        side. ponytail: one fixed pattern (downwind 6 NM abeam, base turn 18 NM out, join 14 NM out); STARs from CIFP later."""
        rw = self.rw; s, ct = rw.along((x, y)); side = 1 if ct >= 0 else -1; lf = (-rw.dir[1] * side, rw.dir[0] * side)
        off = lambda d, o: (rw.point(-d * NM)[0] + lf[0] * o * NM, rw.point(-d * NM)[1] + lf[1] * o * NM)
        join = rw.point(-14 * NM)
        if s < -20 * NM: return [join, self.faf]
        return ([off(0, 6)] if s > 0 else []) + [off(18, 6), join, self.faf]

    def _spawn(self, s):
        left = (-self.rw.dir[1], self.rw.dir[0])
        if "xy_nm" in s: x, y = s["xy_nm"][0] * NM, s["xy_nm"][1] * NM; nav = self.transition(x, y)   # handed off by the Center
        else:
            px, py = self.rw.point(-s["dist_nm"] * NM); nav = [self.faf]
            x, y = px + left[0] * s["offset_nm"] * NM, py + left[1] * s["offset_nm"] * NM
        f = Flight(s["cs"], s["call"], s["actype"], s["cat"], s["vapp"], x, y, s["alt"], s["spd"],
                   vec_to_hdg(nav[0][0] - x, nav[0][1] - y), nav=nav,
                   tgt_alt=s["alt"], tgt_spd=s["spd"], ordered_spd=s["spd"])
        f.t["spawn"] = self.t; self.fl[f.cs] = f
        self.log("spawn", cs=f.cs, actype=f.actype, cat=f.cat)
        self.say("APP", f.cs, ph.checkin("APP", f.call, alt=int(f.alt)))
        self.log("contact", cs=f.cs, role="APP"); f.t["contact_APP"] = self.t

    # ---------- agent interface ----------
    def observe(self):
        out = []
        for f in self.fl.values():
            s, ct = self.rw.along((f.x, f.y))
            togo = -s if f.ils or not f.nav else math.dist((f.x, f.y), f.nav[0]) + sum(math.dist(p, q) for p, q in zip(f.nav, f.nav[1:])) \
                + math.dist(f.nav[-1], self.rw.thr)
            out.append(dict(cs=f.cs, call=f.call, cat=f.cat, vapp=f.vapp, mode=f.mode, freq=f.freq, x=f.x, y=f.y, alt=f.alt,
                            spd=f.spd, hdg=f.hdg, d_nm=-s / NM, ct_nm=ct / NM, togo_nm=togo / NM, legs=len(f.nav), nav=list(f.nav), ils=f.ils, alt_assigned=f.tgt_alt,
                            spd_ordered=f.ordered_spd, cleared_land=f.cleared_land, pending=self.pending[f.cs],
                            flags=set(f.flags), node=f.cur_node, stand=f.stand, t=dict(f.t)))
        return dict(t=self.t, flights=out, assign=dict(self.assign), feedback=list(self.feedback), rwy=self.rwy,
                    rwy_free=self.rwy_free(), wind=self.wind, altimeter=self.altimeter)

    def rwy_free(self): return not any(f.on_rwy for f in self.fl.values())

    def issue(self, ins):
        if ins.type == "ASSIGN_STAND":                      # inter-agent coordination (Ramp -> Ground), no radio
            self.assign[ins.cs] = ins.p["stand"]; self.log("gate_assigned", cs=ins.cs, ref=self.w.stands[ins.p["stand"]]["ref"]); return True
        f = self.fl.get(ins.cs); why = self.validate(ins, f)
        if why:
            self.log("rejected", cs=ins.cs, role=ins.role, itype=ins.type, p=_clean(ins.p), reason=why)
            self.feedback.append(dict(role=ins.role, cs=ins.cs, itype=ins.type, reason=why)); self.stats["rejected"] += 1
            return False
        self.pending[ins.cs] += 1
        self.log("instruction", cs=ins.cs, role=ins.role, itype=ins.type, p=_clean(ins.p))
        self.say(ins.role, ins.role, ph.render(ins, f.call), done=lambda: self._deliver(ins, f))
        return True

    # ---------- the safety net: deterministic checks on every instruction ----------
    def validate(self, ins, f):
        if f is None: return "UNKNOWN_CALLSIGN"
        if f.freq != ins.role: return "WRONG_FREQUENCY"
        t, p = ins.type, ins.p
        if t in ("DESCEND", "CLIMB") and not (1500 <= p["alt"] <= 15000 and p["alt"] % 100 == 0): return "ALT_OUT_OF_BOUNDS"
        if t == "CLIMB" and any(g is not f and g.mode == "AIR" and math.dist((f.x, f.y), (g.x, g.y)) < 3 * NM and f.alt < g.alt < p["alt"] + 1000
                                for g in self.fl.values()): return "ALT_THROUGH_TRAFFIC"   # nor up into it
        if t == "DESCEND" and any(g is not f and g.mode == "AIR" and math.dist((f.x, f.y), (g.x, g.y)) < 3 * NM and p["alt"] - 1000 < g.alt < f.alt
                                  for g in self.fl.values()): return "ALT_THROUGH_TRAFFIC"   # never clear down into traffic inside the 3 NM radar minimum
        if t == "SPEED" and not (140 <= p["kt"] <= 250): return "SPEED_OUT_OF_BOUNDS"
        s, ct = self.rw.along((f.x, f.y)); d = -s
        if t == "STRETCH":                                  # path stretch: same FAF, at most 20 NM extra, never once on the localizer
            new = [tuple(q) for q in p["nav"]]
            L = lambda pts: sum(math.dist(a, b) for a, b in zip([(f.x, f.y)] + pts, pts))
            if f.ils or not f.nav or math.dist(new[-1], self.faf) > 1 or not 0 < L(new) - L(f.nav) <= 20 * NM: return "BAD_STRETCH"
        if t == "RESEQUENCE":                               # vectors out and back behind traffic: same FAF, at most 45 NM extra
            new = [tuple(q) for q in p["nav"]]
            L = lambda pts: sum(math.dist(a, b) for a, b in zip([(f.x, f.y)] + pts, pts))
            if f.ils or math.dist(new[-1], self.faf) > 1 or not 0 < L(new) - L(f.nav or [self.faf]) <= 45 * NM: return "BAD_RESEQUENCE"
        if t == "CLEARED_ILS" and not (p["rwy"] == self.rwy and 0 < d < 25 * NM): return "ILS_NOT_POSSIBLE"
        if t == "CLEARED_TO_LAND":
            if not f.ils or p["rwy"] != self.rwy or d > 12 * NM: return "NOT_ESTABLISHED"
            if not self.rwy_free(): return "RUNWAY_OCCUPIED"
            lead = [g for g in self.fl.values() if g is not f and g.mode == "AIR" and g.ils and 0 < -self.rw.along((g.x, g.y))[0] < d]
            if lead:
                g = max(lead, key=lambda g: -self.rw.along((g.x, g.y))[0])
                if (d + self.rw.along((g.x, g.y))[0]) / NM < wake_min(g.cat, f.cat): return "WAKE_SPACING"
        if t == "TAXI":
            r = p["route"]
            if r[0] != f.cur_node or r[-1] != self.w.stands[self.assign[f.cs]]["node"]: return "ROUTE_ENDPOINTS"
            if any(n in self.w.runway_nodes for n in r) or not self.w.route_ok(r): return "ROUTE_CROSSES_RUNWAY"
            if any(g.stand == p["stand"] for g in self.fl.values() if g is not f): return "STAND_OCCUPIED"
        return None

    # ---------- radio exchange: instruction -> readback -> hearback ----------
    def _hear(self, ins):
        if ins.type in ("DESCEND", "SPEED") and self.rng.random() < self.rb_err:   # injected pilot error
            p = dict(ins.p)
            if ins.type == "DESCEND": p["alt"] += self.rng.choice([-1000, 1000])
            else: p["kt"] += self.rng.choice([-20, 20])
            return Instr(ins.type, ins.cs, ins.role, p)
        return ins

    def _deliver(self, ins, f):
        heard = self._hear(ins)
        if ins.type == "RADAR_CONTACT": self.pending[f.cs] -= 1; f.flags.add("radar"); return
        if ins.type != "CONTACT": self._apply(heard, f)
        self.say(ins.role, f.cs, ph.readback(heard, f.call), done=lambda: self._hearback(ins, heard, f))

    def _hearback(self, ins, heard, f):
        self.pending[f.cs] -= 1
        if heard.p != ins.p:
            self.log("hearback_mismatch", cs=f.cs, itype=ins.type, said=_clean(ins.p), heard=_clean(heard.p)); self.stats["readback_errors_caught"] += 1
            self.issue(ins); return
        if ins.type == "CONTACT": self._apply(ins, f)

    def _apply(self, ins, f):
        t, p = ins.type, ins.p
        if t in ("DESCEND", "CLIMB"): f.tgt_alt = p["alt"]
        elif t == "SPEED": f.tgt_spd = f.ordered_spd = p["kt"]
        elif t == "CLEARED_ILS": f.ils = True
        elif t == "CLEARED_TO_LAND": f.cleared_land, f.exit_node, f.exit_s = True, p["exit_node"], p["exit_s"]
        elif t == "GO_AROUND":
            f.ils = f.cleared_land = False; lf = (-self.rw.dir[1], self.rw.dir[0]); f.tgt_alt, f.tgt_spd = 3000, 180
            a, b, c = self.rw.point(4000), self.rw.point(-12 * NM), self.rw.point(-12 * NM)   # climb out, left downwind, turn onto the 12 NM final
            f.nav = [(a[0] + lf[0] * 3 * NM, a[1] + lf[1] * 3 * NM), (b[0] + lf[0] * 3 * NM, b[1] + lf[1] * 3 * NM), c, self.faf]
            f.flags.add("go_around"); self.stats["go_arounds"] += 1; self.log("go_around", cs=f.cs)
            self._switch(f, "APP", ph.checkin("APP", f.call, ga=True))
        elif t == "PARK": f.flags.add("park")
        elif t == "STRETCH": f.nav = [tuple(q) for q in p["nav"]]; self.stats["stretches"] += 1
        elif t == "RESEQUENCE": f.nav = [tuple(q) for q in p["nav"]]; self.stats["resequences"] += 1; self.log("resequence", cs=f.cs)
        elif t == "TAXI": f.route, f.mode, f.stand = list(p["route"][1:]), "TAXI", p["stand"]
        elif t == "CONTACT":
            s, _ = self.rw.along((f.x, f.y))
            self._switch(f, p["to"], ph.checkin(p["to"], f.call, rwy=self.rwy, mile=max(1, round(-s / NM)),
                                                ref=p.get("ref", "")))

    def _switch(self, f, to, text):
        self.log("handoff", cs=f.cs, frm=f.freq, to=to); f.freq = to; f.t.setdefault("contact_" + to, self.t)
        self.say(to, f.cs, text)

    # ---------- time stepping ----------
    def step(self, dt=1.0):
        self.t += dt
        while self.q and self.q[0][0] <= self.t: heapq.heappop(self.q)[2]()
        obs = self.observe()
        for c in self.controllers:
            for ins in c.act(obs, self.w): self.issue(ins)
        self.feedback.clear()
        for f in list(self.fl.values()): self._move(f, dt)
        self._monitor()
        if self.t % 2 < dt: self.frames.append([round(self.t, 1)] + [[f.cs, round(f.x), round(f.y), round(f.alt), round(f.spd), round(f.hdg), f.mode] for f in self.fl.values()])

    def done(self): return not self.q and self.fl and all(f.mode == "PARKED" for f in self.fl.values())

    def _move(self, f, dt):
        if f.mode == "AIR": self._air(f, dt)
        elif f.mode == "LANDING": self._roll(f, dt)
        elif f.mode in ("EXIT", "TAXI"): self._ground(f, dt)

    def _air(self, f, dt):
        rw = self.rw; s, ct = rw.along((f.x, f.y)); d = -s
        if f.ils and abs(ct) < 12 * NM and d < 25 * NM:            # localizer law (positive ct = left of course -> turn right)
            want = rw.heading + max(-35.0, min(35.0, 0.03 * ct))
        elif f.nav:
            tx, ty = f.nav[0]; want = vec_to_hdg(tx - f.x, ty - f.y); dist = math.hypot(tx - f.x, ty - f.y)
            r = f.spd * KT / math.radians(3)                          # turn radius at 3 deg/s: a waypoint behind and inside 2 r cannot be
            if dist < 500 or (dist < 2 * r and abs((want - f.hdg + 540) % 360 - 180) > 90): f.nav.pop(0)   # reached, only orbited: passed
        else: want = f.hdg
        f.hdg = (f.hdg + max(-3 * dt, min(3 * dt, (want - f.hdg + 540) % 360 - 180))) % 360     # 3 deg/s
        tgt = f.tgt_alt
        if f.ils and d <= 7.5 * NM:                                   # glide slope 3 deg, captured from below
            tgt = min(tgt, rw.elev_ft + 50 + max(0.0, d) / FT * math.tan(math.radians(3)))
            f.tgt_spd = f.vapp + max(0.0, min(30.0, (d / NM - 3) * 6))
        f.alt += max(-30 * dt, min(30 * dt, tgt - f.alt))              # <= 1800 fpm
        f.spd += max(-1.2 * dt, min(1.0 * dt, f.tgt_spd - f.spd))     # kt/s
        v = f.spd * KT; f.x += math.sin(math.radians(f.hdg)) * v * dt; f.y += math.cos(math.radians(f.hdg)) * v * dt
        if f.ils and f.cleared_land and self.rw.along((f.x, f.y))[0] >= TD_S:
            f.mode, f.on_rwy, f.alt, f.hdg = "LANDING", True, rw.elev_ft, rw.heading; f.t["touchdown"] = self.t
            self.log("touchdown", cs=f.cs, s_m=round(self.rw.along((f.x, f.y))[0]), spd=round(f.spd)); self.stats["landings"] += 1
        elif f.ils and not f.cleared_land and self.rw.along((f.x, f.y))[0] >= 0:
            self.log("landing_without_clearance", cs=f.cs); self.stats["landing_without_clearance"] += 1   # flagged for the benchmark
            f.cleared_land = True; f.exit_s, f.exit_node = max(e for e in self.w.exits(self.rwy) if e[0] <= rw.length - 300)

    def _roll(self, f, dt):
        f.spd = max(V_EXIT / KT, f.spd - DECEL_ROLL / KT * dt); v = f.spd * KT
        f.x += self.rw.dir[0] * v * dt; f.y += self.rw.dir[1] * v * dt
        if self.rw.along((f.x, f.y))[0] >= f.exit_s - 3:               # reached the planned exit: follow greedy path off the runway
            f.x, f.y = self.w.nodes[f.exit_node]; path, _ = self.w.exit_path(self.rwy, f.exit_node)
            f.route, f.mode, f.cur_node = path, "EXIT", f.exit_node

    def _ground(self, f, dt):
        if not f.route:
            if f.mode == "EXIT": f.mode = "HOLD"; self.log("holding_clear", cs=f.cs, node=f.cur_node)
            else: f.mode, f.spd = "PARKED", 0; f.t["parked"] = self.t; self.log("parked", cs=f.cs, stand=f.stand); self.stats["parked"] += 1
            return
        tx, ty = self.w.nodes[f.route[0]]; dx, dy = tx - f.x, ty - f.y; dist = math.hypot(dx, dy)
        ahead = any(g is not f and g.mode in ("TAXI", "EXIT", "HOLD") and 0 < math.dist((g.x, g.y), (f.x, f.y)) < 45
                    and (g.x - f.x) * dx + (g.y - f.y) * dy > 0 for g in self.fl.values())
        v = 0.0 if ahead else (3.0 if str(f.route[0]).startswith("S") else TAXI_V)      # ponytail: stop for traffic ahead; head-on deadlock unresolved
        f.spd = v / KT; step = v * dt
        if dist > 0.01: f.hdg = vec_to_hdg(dx, dy)
        if step >= dist: f.x, f.y, f.cur_node = tx, ty, f.route.pop(0)
        elif dist > 0: f.x += dx / dist * step; f.y += dy / dist * step
        if f.mode == "EXIT" and f.on_rwy and abs(self.rw.along((f.x, f.y))[1]) > 50:
            f.on_rwy = False; f.t["vacated"] = self.t; self.log("vacated", cs=f.cs, rot_s=round(self.t - f.t["touchdown"], 1))
            self.stats["rot_sum"] += self.t - f.t["touchdown"]

    def _monitor(self):
        """Counts losses of separation (metrics only; the validator is what prevents them)."""
        fs = list(self.fl.values())
        for i, a in enumerate(fs):
            for b in fs[i + 1:]:
                if a.mode == "AIR" and b.mode == "AIR":
                    h = math.dist((a.x, a.y), (b.x, b.y)) / NM; self.stats["min_air_sep_nm"] = min(self.stats["min_air_sep_nm"], h)
                    bad = h < 3.0 and abs(a.alt - b.alt) < 1000; key = ("air", a.cs, b.cs)
                    if a.ils and b.ils:                                          # same-final spacing vs wake minimum
                        sa, sb = self.rw.along((a.x, a.y))[0], self.rw.along((b.x, b.y))[0]
                        lead, fol = (a, b) if sa > sb else (b, a); gap = abs(sa - sb) / NM
                        if lead.mode == "AIR" and 0 > max(sa, sb):
                            self.stats["min_final_gap_nm"] = min(self.stats["min_final_gap_nm"], gap)
                            if gap < wake_min(lead.cat, fol.cat) - 0.05 and ("wake", a.cs, b.cs) not in self._open_pairs:
                                self._open_pairs.add(("wake", a.cs, b.cs)); self.stats["wake_losses"] += 1
                                self.log("wake_spacing_loss", lead=lead.cs, follower=fol.cs, gap_nm=round(gap, 2))
                elif a.mode in ("TAXI", "EXIT", "HOLD") and b.mode in ("TAXI", "EXIT", "HOLD"):
                    bad = math.dist((a.x, a.y), (b.x, b.y)) < 30; key = ("gnd", a.cs, b.cs)
                else: continue
                if bad and key not in self._open_pairs:
                    self._open_pairs.add(key); self.stats["separation_losses"] += 1; self.log("separation_loss", pair=[a.cs, b.cs], kind=key[0])
                elif not bad: self._open_pairs.discard(key)

    def summary(self):
        fl = {}
        for f in self.fl.values():
            t = f.t; g = lambda a, b: round(t[b] - t[a], 1) if a in t and b in t else None
            fl[f.cs] = dict(contact_to_touchdown_s=g("contact_APP", "touchdown"), rot_s=g("touchdown", "vacated"),
                            taxi_in_s=g("vacated", "parked"), contact_to_gate_s=g("contact_APP", "parked"), stand=f.stand)
        s = dict(self.stats); n = s.get("landings", 0)
        s["avg_rot_s"] = round(s.pop("rot_sum", 0) / n, 1) if n else None
        for k in [k for k in s if k.startswith("radio_")]: s[k] = round(s[k] / max(self.t, 1), 3)   # channel utilisation
        return dict(sim_time_s=round(self.t), flights=fl, **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()})

def _clean(p): return {k: (list(v) if isinstance(v, (list, tuple)) else v) for k, v in p.items() if k != "route"} | ({"route_len": len(p["route"])} if "route" in p else {})
