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
    def act(self, obs, w):
        out, rw = [], w.runways[obs["rwy"]]
        air = sorted((f for f in obs["flights"] if f["mode"] == "AIR"), key=lambda f: f["d_nm"])
        for i, f in enumerate(air):
            if f["freq"] != "APP" or f["pending"]: continue
            cs, d = f["cs"], f["d_nm"]
            if "radar" not in f["flags"]: out.append(Instr("RADAR_CONTACT", cs, "APP", {"altimeter": obs["altimeter"]})); continue
            want = 2000 if d <= 10 else 3000 if d <= 15 else 5000 if d <= 22 else 99999
            if d > 0 and f["alt_assigned"] > want + 50 and want < 99999: out.append(Instr("DESCEND", cs, "APP", {"alt": want})); continue
            lead = next((g for g in reversed(air[:i]) if g["d_nm"] > 0), None)       # nearest aircraft ahead on the arrival flow
            base = 250 if d > 18 else 210 if d > 12 else 180; spd = base
            if lead:                                    # FCFS; target gap = (wake minimum + 1 NM ROT buffer) x1.3 (leader slows on final)
                ratio = (d - lead["d_nm"]) / ((wake_min(lead["cat"], f["cat"]) + 1.0) * 1.3)
                if ratio < 1: spd = max(140, round(min(base, lead["spd"]) * ratio, -1))
            if d > 9 and abs(spd - f["spd_ordered"]) >= 20:
                out.append(Instr("SPEED", cs, "APP", {"kt": int(spd), "dir": "reduce" if spd < f["spd"] else "increase"})); continue
            if not f["ils"] and 0 < d <= 14 and ("go_around" not in f["flags"] or d >= 8) and abs(f["ct_nm"]) <= 6 and abs((f["hdg"] - rw.heading + 540) % 360 - 180) < 60:
                out.append(Instr("CLEARED_ILS", cs, "APP", {"rwy": obs["rwy"]})); continue
            if f["ils"] and d <= 9: out.append(Instr("CONTACT", cs, "APP", {"to": "TWR", "freq": w.freqs.get("TWR")}))
        return out
