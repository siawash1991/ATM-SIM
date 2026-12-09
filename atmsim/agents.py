"""Scripted baseline controllers (the rule-based baseline every LLM agent will be compared against).
Interface: act(obs, world) -> [Instr]. An LLM agent implements the same method."""
import math
from .sim import Instr, wake_min, KT, V_EXIT, DECEL_ROLL, TD_S
from .world import NM

class Ramp:      # also the gate manager: assigns stands, then clears the final approach to the stand
    role = "RMP"
    def act(self, obs, w):
        out, taken = [], set(obs["assign"].values())
        if not hasattr(self, "dist"):       # taxi distance from the nearest usable exit (>=1300 m down the runway) to each terminal stand
            srcs = [w.exit_path(obs["rwy"], n)[0][-1:] for s, n in w.exits(obs["rwy"]) if s >= 1300]
            self.dist = {i: min((r[2] for src in srcs if src and (r := w.route(src[0], st["node"]))), default=None)
                         for i, st in w.stands.items() if st["term"]}
        for f in obs["flights"]:
            if f["cs"] not in obs["assign"]:
                cand = [(d, i) for i, d in self.dist.items() if d is not None and i not in taken and w.stands[i]["ref"]]
                if cand: sid = min(cand)[1]; taken.add(sid); out.append(Instr("ASSIGN_STAND", f["cs"], "RMP", {"stand": sid}))
            elif f["freq"] == "RMP" and f["mode"] == "TAXI" and "park" not in f["flags"] and not f["pending"]:
                st = w.stands[obs["assign"][f["cs"]]]
                out.append(Instr("PARK", f["cs"], "RMP", {"ref": st["ref"], "stand": st["id"]}))
        return out

class Ground:
    role = "GND"
    def __init__(self): self.tried, self.handed = set(), set()
    def act(self, obs, w):
        out = []
        for fb in obs["feedback"]:                     # a rejected taxi route may be retried next tick with fresh state
            if fb["role"] == "GND" and fb["itype"] == "TAXI": self.tried.discard(fb["cs"])
        for f in obs["flights"]:
            if f["freq"] != "GND" or f["pending"] or f["cs"] not in obs["assign"]: continue
            st = w.stands[obs["assign"][f["cs"]]]
            if f["mode"] == "HOLD" and f["cs"] not in self.tried:
                self.tried.add(f["cs"]); r = w.route(f["node"], st["node"])
                if r: out.append(Instr("TAXI", f["cs"], "GND", {"route": r[0], "names": r[1], "ref": st["ref"], "stand": st["id"]}))
            elif f["mode"] == "TAXI" and f["cs"] not in self.handed and math.dist((f["x"], f["y"]), st["xy"]) < 200:
                self.handed.add(f["cs"]); out.append(Instr("CONTACT", f["cs"], "GND", {"to": "RMP", "freq": w.freqs.get("RMP"), "ref": st["ref"]}))
        return out

class Tower:
    role = "TWR"
    def __init__(self): self.cont, self.handed = {}, set()
    def _exit(self, f, obs, w):
        """First runway exit far enough down the runway for this aircraft's rollout, with a taxi route to its stand."""
        v = f["vapp"] * KT; need = TD_S + (v * v - V_EXIT ** 2) / (2 * DECEL_ROLL) + 120
        rw, st = w.runways[obs["rwy"]], w.stands[obs["assign"][f["cs"]]]
        for s, n in w.exits(obs["rwy"]):
            if s < need: continue
            path, name = w.exit_path(obs["rwy"], n)
            if path and abs(w.runways[obs["rwy"]].along(w.nodes[path[-1]])[1]) > 55 and w.route(path[-1], st["node"]):
                side = "left" if rw.along(w.nodes[path[0]])[1] > 0 else "right"
                return dict(exit_node=n, exit_s=s, exit_name=name or "taxiway", side=side)
    def _safe(self, f, obs):
        if not obs["rwy_free"]: return False
        lead = [g for g in obs["flights"] if g is not f and g["mode"] == "AIR" and g["ils"] and 0 < g["d_nm"] < f["d_nm"]]
        return not lead or f["d_nm"] - max(lead, key=lambda g: g["d_nm"])["d_nm"] >= wake_min(max(lead, key=lambda g: g["d_nm"])["cat"], f["cat"])
    def act(self, obs, w):
        out, t = [], obs["t"]
        for f in obs["flights"]:
            if f["freq"] != "TWR" or f["pending"]: continue
            cs = f["cs"]
            if f["mode"] == "AIR" and f["ils"] and not f["cleared_land"] and cs in obs["assign"]:
                if f["d_nm"] <= 1.0: out.append(Instr("GO_AROUND", cs, "TWR"))
                elif f["d_nm"] <= 2.5:
                    e = self._exit(f, obs, w)
                    if e and self._safe(f, obs): out.append(Instr("CLEARED_TO_LAND", cs, "TWR", dict(rwy=obs["rwy"], wind_dir=obs["wind"][0], wind_kt=obs["wind"][1], **e)))
                    elif t - self.cont.get(cs, -99) > 20: self.cont[cs] = t; out.append(Instr("CONTINUE", cs, "TWR"))
            elif "vacated" in f["t"] and cs not in self.handed:
                self.handed.add(cs); out.append(Instr("CONTACT", cs, "TWR", {"to": "GND", "freq": w.freqs.get("GND")}))
        return out

class Approach:
    role = "APP"
    def __init__(self): self.stretched, self.seq, self.cleared, self.reseq = {}, {}, {}, {}

    @staticmethod
    def stretches(f, need_nm, rw):
        """Candidate path stretches giving f about need_nm (then 1.5x) extra track miles, preferred first: a downwind is extended
        (base turn moved out), a straight-in gets a dog-leg, away from the centreline first."""
        nav, out = [tuple(q) for q in f["nav"]], []
        for k in (1.0, 1.5):
            e = min(need_nm * k, 15) * NM
            if f["legs"] >= 3:                                        # [.., base, join, FAF]: move the base turn further out
                b, n2 = nav[-3], list(nav); n2[-3] = (b[0] - rw.dir[0] * e / 2, b[1] - rw.dir[1] * e / 2)
                out.append(dict(kind="downwind", nav=[list(q) for q in n2])); continue
            p, q = (f["x"], f["y"]), nav[0]; L = math.dist(p, q)
            if L < 3 * NM: continue
            h = math.sqrt(((L + e) / 2) ** 2 - (L / 2) ** 2); nx, ny = (q[1] - p[1]) / L, -(q[0] - p[0]) / L
            mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            for d in sorted(((mx + j * h * nx, my + j * h * ny) for j in (1, -1)), key=lambda c: -abs(rw.along(c)[1])):
                out.append(dict(kind="vector", hdg=round(math.degrees(math.atan2(d[0] - p[0], d[1] - p[1])) % 360), nav=[list(d)] + [list(v) for v in nav]))
        L = lambda pts: sum(math.dist(a, b) for a, b in zip([(f["x"], f["y"])] + pts, pts))
        return [c for c in out if 0 < L([tuple(q) for q in c["nav"]]) - L(nav) <= 20 * NM]   # = validator rule

    @staticmethod
    def resequences(f, need_nm, rw, faf):
        """Vectors out and back when there is no room on final: turn out to 5 NM beside the centreline, fly outbound to D,
        turn back onto the centreline 4 NM inside D, then the FAF. D grows until the extra track covers need_nm; both sides."""
        x, y, d = f["x"], f["y"], max(f["d_nm"], 3.0)
        off = lambda s_nm, o: (rw.point(-s_nm * NM)[0] - rw.dir[1] * o * NM, rw.point(-s_nm * NM)[1] + rw.dir[0] * o * NM)
        L = lambda pts: sum(math.dist(a, b) for a, b in zip([(x, y)] + pts, pts)) / NM
        base = L([tuple(faf)] if not f["nav"] else [tuple(q) for q in f["nav"]])
        side0 = 1 if f["ct_nm"] >= 0 else -1                      # turn out on the side it is already on first
        out = []
        for D in (d + 4, d + 7, d + 10, d + 14):
            for side in (side0, -side0):
                nav = [off(d + 2, 5 * side), off(D, 5 * side), rw.point(-(D - 4) * NM), tuple(faf)]
                if L(nav) - base >= need_nm:
                    h = round(math.degrees(math.atan2(nav[0][0] - x, nav[0][1] - y)) % 360)
                    turn = "left" if (h - f["hdg"] + 540) % 360 - 180 < 0 else "right"
                    out.append(dict(nav=[list(q) for q in nav], hdg=h, turn=turn))
        return out

    @staticmethod
    def pos(g, t, nav=None, alt=None, spd=None):
        """Where g is after t seconds: along its cleared route (or straight on, once on the localizer) at its current speed,
        climbing/descending at 1800 fpm towards its assigned (or a proposed) altitude, at its assigned (or a proposed) speed."""
        nav = g["nav"] if nav is None else nav; a0, a1 = g["alt"], g["alt_assigned"] if alt is None else alt
        z = a0 + max(-30 * t, min(30 * t, a1 - a0)); d = (spd or g["spd_ordered"] or g["spd"]) * KT * t; p = (g["x"], g["y"])   # at the assigned speed: a leader told to slow is slow
        if not g["ils"]:
            for q in nav:
                L = math.dist(p, q)
                if d <= L: return p[0] + (q[0] - p[0]) * d / L, p[1] + (q[1] - p[1]) * d / L, z
                d -= L; p = q
        h = math.radians(g["hdg"]); return p[0] + math.sin(h) * d, p[1] + math.cos(h) * d, z

    def conflict(self, f, air, nav=None, alt=None, look_s=180, sep_nm=5.0, spd=None):
        """Route-following 3-minute probe: would f (with a proposed route or altitude) come within sep_nm and 1000 ft of anyone?
        ponytail: constant speeds, instant turns; good enough at TRACON speeds, a proper 4D model if margins get tight."""
        for g in air:
            if g is f: continue
            if alt is not None and math.dist((f["x"], f["y"]), (g["x"], g["y"])) < 3 * NM and alt - 1000 < g["alt"] < f["alt"]: return True   # = validator rule
            for t in range(0, look_s + 1, 10):
                a, b = self.pos(f, t, nav, alt, spd), self.pos(g, t)
                if math.dist(a[:2], b[:2]) < sep_nm * NM and abs(a[2] - b[2]) < 1000: return True
        return False

    def act(self, obs, w):
        out, rw, t = [], w.runways[obs["rwy"]], obs["t"]
        air = [f for f in obs["flights"] if f["mode"] == "AIR"]
        for f in air:                                   # landing order is fixed at first contact (estimated landing time), so a
            key = (f["cs"], "go_around" in f["flags"])  # stretch never swaps who follows whom; a go-around is sequenced again
            if key not in self.seq: self.seq[key] = t + f["togo_nm"] / max(f["spd"], 140) * 3600 if f["togo_nm"] > 0 else t
            f["alt_assigned"] = self.cleared.get(f["cs"], f["alt_assigned"])   # what I have cleared, even if not read back yet
        sq = lambda f: self.seq[(f["cs"], "go_around" in f["flags"])]
        air.sort(key=sq)
        for i, f in enumerate(air):
            if f["freq"] != "APP" or f["pending"]: continue
            cs, d, g2 = f["cs"], f["d_nm"], f["togo_nm"]                   # g2: track miles to the threshold along the cleared route
            if "radar" not in f["flags"]: out.append(Instr("RADAR_CONTACT", cs, "APP", {"altimeter": obs["altimeter"]})); continue
            want = 2000 if g2 <= 10 else 3000 if g2 <= 15 else 5000 if g2 <= 25 else 7000 if g2 <= 35 else 99999
            if f["legs"] >= 3 and not f["ils"]: want = max(want, 8000)     # downwind stays 1000 ft above straight-in traffic until the base turn
            if g2 > 0 and f["alt_assigned"] > want + 50 and want < 99999:
                if not self.conflict(f, air, alt=want):
                    self.cleared[cs] = f["alt_assigned"] = want; out.append(Instr("DESCEND", cs, "APP", {"alt": want})); continue
            foe = [g for g in air[:i] if not (f["ils"] and g["ils"]) and self.conflict(f, [g], sep_nm=3.5)]
            if foe and not f["ils"]:                    # speed alone cannot open a converging pair: the later one in the sequence goes
                top = max(max(g["alt"], g["alt_assigned"]) for g in foe)     # 1000 ft above the other until the probe is clean
                for l in (int(top // 1000 + 1) * 1000, int(top // 1000 + 2) * 1000):
                    if l <= 15000 and abs(l - f["alt_assigned"]) > 50 and not self.conflict(f, air, alt=l, sep_nm=3.5):
                        self.cleared[cs] = f["alt_assigned"] = l
                        out.append(Instr("CLIMB" if l > f["alt"] + 50 else "DESCEND", cs, "APP", {"alt": l})); break
                else: l = None
                if l: continue
            lead = next((g for g in reversed(air[:i]) if g["togo_nm"] > 0), None)   # previous in the landing sequence
            near = max((g for g in air if g is not f and 0 < g["togo_nm"] <= g2), key=lambda g: g["togo_nm"], default=None)   # physically ahead
            gap = lambda g: (g2 - g["togo_nm"]) / ((wake_min(g["cat"], f["cat"]) + 1.0) * 1.3)
            base = 250 if g2 > 18 else 210 if g2 > 12 else 180; spd = base
            if near and (not lead or gap(near) < gap(lead)): lead = near          # space behind whichever is tighter
            if lead:                                    # target gap = (wake minimum + 1 NM ROT buffer) x1.3 (leader slows on final)
                ratio = gap(lead)
                if ratio < 1.5: spd = max(140, min(base, round(lead["spd"], -1)))   # not faster than the leader until well clear
                if ratio < 1: spd = max(140, round(spd * ratio, -1))
            # Spacing by track miles is right at the merge, not before it: after a stretch, two aircraft can share a downwind
            # 5 NM apart while their track miles differ by 10. So every speed is also probed on real positions (2 min, 3.5 NM):
            # never close on converging traffic ahead, and (below) never change speed into a new conflict;
            # (Found by recomputing the E5 table: B0 traffic seed 1, a leader slowed into a crossing follower, 1.69 NM.)
            tight = [g for g in air if g is not f and not (f["ils"] and g["ils"]) and g["togo_nm"] < g2 and self.conflict(f, [g], look_s=120, sep_nm=3.5)]
            if tight: spd = max(140, min(spd, round(min(g["spd"] for g in tight) - 10, -1)))
            if lead and ratio < 0.8 and g2 > 18 and t - self.stretched.get(cs, -1e9) > 120:   # speed cannot open this gap: stretch the path
                need = (wake_min(lead["cat"], f["cat"]) + 1.0) * 1.3 - (g2 - lead["togo_nm"]) + 1.0
                st = next((c for c in self.stretches(f, need, rw) if not self.conflict(f, air, nav=[tuple(q) for q in c["nav"]])), None)
                if st: self.stretched[cs] = t; out.append(Instr("STRETCH", cs, "APP", st)); continue
            if g2 > 7 and abs(spd - f["spd_ordered"]) >= 10:
                now = f["spd_ordered"] or f["spd"]                 # a speed change must not create a conflict: speeding up, with anyone;
                near = air if spd > now else air[:i]                # slowing down, with traffic ahead (followers fix their own)
                if self.conflict(f, near, sep_nm=3.5, spd=spd) and not self.conflict(f, near, sep_nm=3.5, spd=now): continue
                out.append(Instr("SPEED", cs, "APP", {"kt": int(spd), "dir": "reduce" if spd < f["spd"] else "increase"})); continue
            ahead = [g for g in air if g is not f and 0 < (g["d_nm"] if g["ils"] else g["togo_nm"]) < d]     # joining the localizer cuts any stretch short:
            spaced = all(d - (g["d_nm"] if g["ils"] else g["togo_nm"]) >= wake_min(g["cat"], f["cat"]) + 1.0 for g in ahead) and \
                all(g["d_nm"] - d >= wake_min(f["cat"], g["cat"]) + 1.0 for g in air if g is not f and g["ils"] and g["d_nm"] >= d)   # clear only with the spacing there, ahead and behind
            if not f["ils"] and not spaced and f["legs"] <= 1 and 0 < d <= 14 and t - self.reseq.get(cs, -1e9) > 180:
                # the ILS was refused for lack of spacing and no route is left to absorb it: vectors out and back, behind the traffic
                short = [wake_min(g["cat"], f["cat"]) + 1.0 - (d - (g["d_nm"] if g["ils"] else g["togo_nm"])) for g in ahead] + \
                        [g["d_nm"] - d + wake_min(g["cat"], f["cat"]) + 1.0 for g in air if g is not f and g["ils"] and g["d_nm"] >= d]
                rs = next((c for c in self.resequences(f, max(short) + 2.0, rw, rw.point(-7 * NM))   # FAF: 7 NM final (= Sim.faf)
                           if not self.conflict(f, air, nav=[tuple(q) for q in c["nav"]], sep_nm=3.5)), None)
                if rs:
                    self.reseq[cs] = t; self.seq.pop((cs, "go_around" in f["flags"]), None)   # landing order is decided again
                    out.append(Instr("RESEQUENCE", cs, "APP", dict(rs, rwy=obs["rwy"]))); continue
            if not f["ils"] and spaced and 0 < d <= 14 and ("go_around" not in f["flags"] or d >= 8) and abs(f["ct_nm"]) <= 6 and abs((f["hdg"] - rw.heading + 540) % 360 - 180) < 60:
                out.append(Instr("CLEARED_ILS", cs, "APP", {"rwy": obs["rwy"]})); continue
            if f["ils"] and d <= 9: out.append(Instr("CONTACT", cs, "APP", {"to": "TWR", "freq": w.freqs.get("TWR")}))
        return out
