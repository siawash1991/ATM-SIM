"""B2 (E4): one learned policy over every flight, imitating B1, flown behind a safety shield.

Every 12 s probe cycle the network looks at each flight (own state + its 8 nearest neighbours, through attention) and picks one
of the manoeuvre classes below. Each class is executed by a small deterministic primitive that fills in the number (which level,
which speed); the net decides *whether* and *what*. Kept algorithmic, as in B1: the first-contact plan (direct route + slot) and
the end of a hold. Shield (on by default): every net action is probed (B1's 8-minute 4D probe) before it is said, and any conflict
still predicted afterwards is resolved by B1's resolver. The kernel's validator stays on either way.

Training (`python -m atmsim.b2_train`, needs torch + numpy) records B1 on seeds 100+ and fits the net; inference here is plain
Python on the exported JSON weights, so the simulator core stays standard-library only.
Imitation is behaviour cloning plus DAgger rounds (Dagger below: the net flies, B1 labels the states it reaches); B3 (b3.py) then
fine-tunes these weights by RL. ponytail: separation is not learned well by imitation (more losses without the shield after DAgger),
so the shield stays mandatory; a learned resolver would need its own reward, not more labels."""
import json, math
from pathlib import Path
from .sim import Instr
from .ersim import B0, B1, SEP_NM, HANDOFF_ALT, desc_nm

CLASSES = ["NONE", "ALT_WANT", "ALT_STEP", "LEVEL_OFF", "ALT_UP", "ALT_DOWN", "SPD_RESUME", "SPD_METER", "SPD_250", "SPD_M30",
           "SPD_M60", "SPD_P20", "VEC_R20", "VEC_L20", "VEC_R35", "VEC_L35", "STRETCH", "HOLD", "DIRECT"]
SAY = dict(ALT_WANT="climb or descend to the wanted level", ALT_STEP="step toward the wanted level", LEVEL_OFF="level off for traffic",
           ALT_UP="2000 ft up for traffic", ALT_DOWN="2000 ft down for traffic", SPD_RESUME="resume normal speed", SPD_METER="speed to meet the arrival slot",
           SPD_250="250 kt for the descent profile", SPD_M30="30 kt slower", SPD_M60="60 kt slower", SPD_P20="20 kt faster",
           VEC_R20="20° right", VEC_L20="20° left", VEC_R35="35° right", VEC_L35="35° left", STRETCH="path stretch for spacing",
           HOLD="hold", DIRECT="direct to the hand-off point")    # reasoning text for the inspector
K, NB_NM = 8, 100.0                       # neighbours per flight, search radius
WEIGHTS = Path(__file__).with_name("b2_weights.json")
clip = lambda v, a=-2.0, b=2.0: max(a, min(b, v))


# ---------- observation ----------
def observe(br, sim, act, tick):
    """Per flight: own features, up to K neighbour feature rows (nearest first). `br` is a B1 (or B2) brain: its probe and slots are sensors."""
    T = br.LOOK_S
    conf = {}
    for f, g in br.pairs(sim, act):
        t = br.conflict(f, g)
        if t is not None: conf[(f.cs, g.cs)] = conf[(g.cs, f.cs)] = t
    obs = {}
    for f in act:
        cf = [t for (a, b), t in conf.items() if a == f.cs]
        rem = f.remaining(); dn = desc_nm(f.alt, f.cruise, f.spd_cmd)
        slot = [0.0] * 5
        if tick and f.arr and f.cs in br.sta and not f.hold:
            tgo, e_fast = br.sta[f.cs] - sim.t, br.eta_s(f, f.cruise)            # side-effect free view of B1.slot_tgo
            late = e_fast > tgo + 30
            if rem <= br.TACT_NM:
                mine = br.eta_now.get(f.cs, sim.t + e_fast)
                lead = max([e for cs, e in br.eta_now.items() if cs != f.cs and sim.fl[cs].stream == f.stream and e <= mine] + [sim.last_handoff.get(f.stream, -1e9)])
                tgo = max(tgo, lead + br.NEED_S - sim.t)
            cap, early = (0, 0.0) if late else br.cap_for(f, tgo, e_fast)
            slot = [1.0, clip((tgo - e_fast) / 600), clip(early / 600), cap / f.cruise, float(bool(cap) and abs(cap - (f.spd_cmd or f.cruise)) >= 8)]
        sua = float(bool(tick and obs_sua(sim, f)))
        want_clean = float(abs(f.want - f.cleared) >= 1 and br.clean(sim, f, cleared=f.want))
        own = [float(f.arr), float(f.vs() > 0), float(f.vs() < 0), float(f.descending), float(f.at_cruise), float(bool(f.hold)), float(bool(f.vector)),
               float(f.cs in br.stretched), f.alt / 40000, (f.cleared - f.alt) / 10000, (f.want - f.cleared) / 10000, (f.rfl - f.alt) / 10000,
               f.gs / 500, f.cruise / 500, f.spd_cmd / 500, float(not f.spd_cmd), min(rem, 400) / 400,
               clip((rem - dn - br.TOD_NM) / 100) if f.arr else 0.0, float(rem <= br.TACT_NM), float(rem <= 45), float(rem > 80),
               float(br.spd_lock.get(f.cs, 0) > sim.t), float(tick), *slot, max(0.0, f.efc - sim.t) / 600 if f.hold else 0.0, sua,
               float(f.arr and f.descending and not f.hold and rem < dn and (f.spd_cmd or 999) > 260),
               1 - min(cf) / T if cf else 0.0, len(cf) / 3, want_clean, float(not f.at_cruise and not f.descending)]
        h = math.radians(f.hdg); ux, uy = math.sin(h), math.cos(h)                 # own heading frame: along, cross
        vf = (f.gs * ux, f.gs * uy); nb = []
        for g in sorted((g for g in sim.nearby((f.x, f.y), NB_NM) if g is not f), key=lambda g: math.dist((f.x, f.y), (g.x, g.y)))[:K]:
            d = math.dist((f.x, f.y), (g.x, g.y))
            if d > NB_NM: break
            dx, dy = g.x - f.x, g.y - f.y; gh = math.radians(g.hdg); vx, vy = g.gs * math.sin(gh) - vf[0], g.gs * math.cos(gh) - vf[1]
            t = conf.get((f.cs, g.cs)); same = f.arr and g.arr and f.stream == g.stream
            nb.append([(dx * ux + dy * uy) / 50, (dx * uy - dy * ux) / 50, clip((g.alt - f.alt) / 5000), (g.cleared - g.alt) / 10000,
                       (vx * ux + vy * uy) / 500, (vx * uy - vy * ux) / 500, 1 - t / T if t is not None else 0.0, float(t is not None),
                       float(abs((f.hdg - g.hdg + 180) % 360 - 180) < 45), float(same), float(g.arr), float(bool(g.hold)),
                       float(same and g.remaining() < rem), d / 100, float((g.vs() > 0) - (g.vs() < 0))])
        obs[f.cs] = (own, nb)
    return obs, conf

D_OWN, D_NB = 35, 15


def obs_sua(sim, f): return sim.er.sua_hits([(f.x, f.y)] + f.path[f.wp:], min(f.alt, f.cleared), max(f.alt, f.cleared, f.rfl if not f.descending else 0))


# ---------- B1's instruction -> class (for recording) ----------
def label(i, text, f):
    if i.type == "ROUTE": return None if "hand-off point" in text else "STRETCH" if "stretch" in text else "DIRECT"
    if i.type == "HOLD": return "HOLD"
    if i.type == "RESUME": return None
    if i.type == "VECTOR":
        dh = (i.p["hdg"] - f.hdg + 180) % 360 - 180
        return ("VEC_R" if dh > 0 else "VEC_L") + ("20" if abs(dh) <= 25 else "35")
    if i.type == "ALT":
        why = i.p.get("why")
        if why == "cco/cdo" or abs(i.p["alt"] - f.want) < 1 and why == "intent": return "ALT_WANT"
        if why == "intent": return "ALT_STEP"
        return "LEVEL_OFF" if f.vs() != 0 else "ALT_UP" if i.p["alt"] > f.alt else "ALT_DOWN"
    if i.type == "SPEED":
        kt = i.p["kt"]
        if not kt: return "SPD_RESUME"
        if "profile" in text: return "SPD_250"
        if "spacing" in text or "continuous" in text:
            dv = kt - f.gs
            return "SPD_P20" if dv > 0 else "SPD_M60" if dv < -45 else "SPD_M30"
        return "SPD_METER"
    return None


class Recorder(B1):
    """B1, plus a log of (observation, what B1 said to each flight this cycle). NONE samples are kept with probability keep_none."""
    def __init__(self, keep_none=0.05, seed=0):
        super().__init__(); self.samples, self.keep_none = [], keep_none
        import random; self.rng = random.Random(seed)

    def act(self, sim):
        if sim.t < self.next_probe: return
        said, real, self.obs = {}, sim.issue, {}                     # plan / resume (said before the observation) are not labelled
        def issue(i, text=""):
            ok = real(i, text)
            if ok and i.cs not in said and i.cs in self.obs:
                s = self.snap[i.cs]; s.want = sim.fl[i.cs].want; said[i.cs] = label(i, text, s)   # want as updated this cycle
            return ok
        sim.issue = issue
        try: super().act(sim)
        finally: sim.issue = real
        for cs, (own, nb) in self.obs.items():
            c = said.get(cs) or "NONE"
            if c != "NONE" or self.rng.random() < self.keep_none: self.samples.append((own, nb, CLASSES.index(c)))

    def begin(self, sim):
        act, tick = super().begin(sim)
        self.obs, _ = observe(self, sim, act, tick)
        self.snap = {f.cs: _Snap(f) for f in act}                    # state before this cycle's instructions (for labelling)
        return act, tick

class _Snap:
    def __init__(self, f): self.hdg, self.gs, self.alt, self.want, self._vs = f.hdg, f.gs, f.alt, f.want, f.vs()
    def vs(self): return self._vs


# ---------- inference (plain Python) ----------
def _lin(W, b, x): return [sum(w * v for w, v in zip(row, x)) + c for row, c in zip(W, b)]
def _relu(x): return [v if v > 0 else 0.0 for v in x]

class Net:
    def __init__(self, path=WEIGHTS):
        w = json.loads(Path(path).read_text()); self.w, self.meta = w["w"], w["meta"]
        self.mu_o, self.sd_o, self.mu_n, self.sd_n = (self.meta[k] for k in ("mu_own", "sd_own", "mu_nb", "sd_nb"))

    def logits(self, own, nb):
        W = self.w
        x = [(v - m) / s for v, m, s in zip(own, self.mu_o, self.sd_o)]
        ho = _relu(_lin(W["o2.w"], W["o2.b"], _relu(_lin(W["o1.w"], W["o1.b"], x))))
        a = [0.0] * len(ho)
        if nb:
            hn = [_relu(_lin(W["n2.w"], W["n2.b"], _relu(_lin(W["n1.w"], W["n1.b"], [(v - m) / s for v, m, s in zip(r, self.mu_n, self.sd_n)])))) for r in nb]
            q = _lin(W["q.w"], W["q.b"], ho); sc = [sum(u * v for u, v in zip(q, _lin(W["k.w"], W["k.b"], h))) / math.sqrt(len(q)) for h in hn]
            m = max(sc); e = [math.exp(s - m) for s in sc]; z = sum(e)
            for wt, h in zip(e, hn):
                v = _lin(W["v.w"], W["v.b"], h); a = [ai + wt / z * vi for ai, vi in zip(a, v)]
        out = _lin(W["h2.w"], W["h2.b"], _relu(_lin(W["h1.w"], W["h1.b"], ho + a)))
        out[0] += self.meta.get("none_bias", 0.0)                     # undo the NONE down-sampling of the training set
        return out


# ---------- the brain ----------
class B2(B1):
    """Learned policy (imitation of B1) + deterministic primitives + safety shield (probe veto, then B1's resolver)."""
    def __init__(self, shield=True, net=None):
        super().__init__(); self.shield, self.net = shield, net or Net()
        self.b2 = dict(net_actions=0, vetoed=0, shield_fixes=0)
        self.fixes, self.vetoes = {}, {}                              # per callsign (B3's credit assignment reads these)

    def ok(self, sim, f, **opt): return not self.shield or self.clean(sim, f, **opt)

    def act(self, sim):
        if sim.t < self.next_probe: return
        act, tick = self.begin(sim)
        obs, conf = observe(self, sim, act, tick)
        for f in act: self.update_want(sim, f)
        self.ask(sim, act, obs, conf, tick)
        moved = set()
        for f in act:
            if f.cs in self.busy: continue
            c = self.choose(f, *obs[f.cs])
            if c == "NONE": continue
            n0 = sim.stats["instructions"]
            if self.do(sim, f, c, tick):
                self.busy.add(f.cs); moved.add(f.cs); self.b2["net_actions"] += sim.stats["instructions"] - n0
                sim.think(f.sector, f"Policy: {SAY.get(c, c)} for {f.cs}.", cs=[f.cs])
            else:
                self.b2["vetoed"] += 1; self.vetoes[f.cs] = self.vetoes.get(f.cs, 0) + 1
                sim.think(f.sector, f"Policy wanted {SAY.get(c, c)} for {f.cs}; not said (the probe saw a conflict, or nothing to do).", cs=[f.cs])
        if tick:                                                       # bookkeeping B1 does in replan: keep the slot table honest
            for f in act:
                if f.arr and f.cs in self.sta and not f.hold:
                    tgo, e_fast = self.slot_tgo(sim, f)                # a lost slot is replaced (as B1.replan)
                    if f.cs in moved: continue
                    cap, early = self.cap_for(f, tgo, e_fast)
                    if early > 60 and (f.cs in self.stretched or f.remaining() <= 80): self.reslot(f, sim.t + tgo - early)
        if self.shield:
            n0 = sim.stats["instructions"]
            for f in act:                                              # B1.replan's SUA rule: a route that runs into active SUA in the
                if tick and not f.vector and f.cs not in moved and obs_sua(sim, f) and (d := self.direct(sim, f)):   # band is re-cleared
                    sim.issue(Instr("ROUTE", f.cs, f.sector, {"path": [list(q) for q in d]}), f"{f.cs}, re-cleared direct")   # (B3 SKW6453+, R-4401D)
            for f, g in self.pairs(sim, act):
                if f.cs not in self.busy and g.cs not in self.busy and (tc := self.conflict(f, g)) is not None:
                    sim.think(f.sector, f"Shield: {f.cs} and {g.cs} still lose separation in {tc} s after the policy. B1 resolver takes over.", cs=[f.cs, g.cs])
                    n1 = sim.stats["instructions"]; self.resolve(sim, f, g); d = sim.stats["instructions"] - n1
                    for cs in (f.cs, g.cs): self.fixes[cs] = self.fixes.get(cs, 0) + d
            self.b2["shield_fixes"] += sim.stats["instructions"] - n0

    def ask(self, sim, act, obs, conf, tick): pass                  # once per cycle before choose(); a text brain asks its model here

    def choose(self, f, own, nb):
        lg = self.net.logits(own, nb); return CLASSES[max(range(len(lg)), key=lg.__getitem__)]

    def do(self, sim, f, c, tick):
        """Execute class c for flight f; return True if something was said."""
        alt = lambda l, why: HANDOFF_ALT - 1000 <= l <= f.ceil and abs(l - f.cleared) >= 1 and self.ok(sim, f, cleared=l) and self.say_alt(sim, f, l, why)
        if c == "ALT_WANT": return alt(f.want, "cco/cdo")
        if c == "ALT_STEP":
            step = 1000 if f.want > f.cleared else -1000
            return any(alt(l, "intent") for l in range(int(f.want), int(f.cleared), -step))
        if c == "LEVEL_OFF":
            up = f.vs() > 0
            ls = sorted({round(f.alt / 1000) * 1000 + k * 1000 for k in range(-2, 3)}, key=lambda l: abs(l - f.alt))
            return f.vs() != 0 and any(alt(l, "traffic") for l in ls if (l - f.alt if up else f.alt - l) > -1000)
        if c in ("ALT_UP", "ALT_DOWN"): return f.vs() == 0 and alt(round(f.alt / 1000) * 1000 + (2000 if c == "ALT_UP" else -2000), "traffic")
        if c == "SPD_RESUME": return bool(f.spd_cmd) and self.ok(sim, f, spd=f.cruise) and sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": 0}), f"{f.cs}, resume normal speed")
        if c == "SPD_250": return f.arr and (f.spd_cmd or 999) > 260 and sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": 250}), f"{f.cs}, reduce speed 250 knots, descend via profile")
        if c in ("SPD_M30", "SPD_M60", "SPD_P20"):
            v = round(f.gs + {"SPD_M30": -30, "SPD_M60": -60, "SPD_P20": 20}[c])
            if not 250 <= v <= f.cruise or not self.ok(sim, f, spd=v): return False
            ok = sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": v}), f"{f.cs}, maintain {v} knots for spacing")
            if ok: self.spd_lock[f.cs] = sim.t + 180
            return ok
        if c == "SPD_METER":
            if not (tick and f.arr and f.cs in self.sta and not f.hold) or self.spd_lock.get(f.cs, 0) > sim.t: return False
            tgo, e_fast = self.slot_tgo(sim, f); cap, _ = self.cap_for(f, tgo, e_fast)
            cur = f.spd_cmd or 0
            if f.descending and not (cap and cap < (cur or f.cruise) - 8): return False
            if cap and not self.ok(sim, f, spd=cap): return False
            if not ((cap == 0 and cur) or (cap and abs(cap - (cur or f.cruise)) >= 8)): return False
            return sim.issue(Instr("SPEED", f.cs, f.sector, {"kt": cap}), f"{f.cs}, " + (f"maintain {cap:.0f} knots" if cap else "resume normal speed"))
        if c.startswith("VEC_"):
            dh = (20 if c.endswith("20") else 35) * (1 if c[4] == "R" else -1)
            h = (f.hdg + dh) % 360; vi = Instr("VECTOR", f.cs, f.sector, {"hdg": round(h), "dur": self.VEC_S})
            return not f.hold and not sim.validate(vi) and self.ok(sim, f, hdg=h) and \
                sim.issue(vi, f"{f.cs}, turn {'right' if dh > 0 else 'left'} heading {round(h):03d} for traffic, then direct")
        if c == "STRETCH":
            if not (tick and f.arr and f.cs in self.sta and f.cs not in self.stretched and not f.hold and f.remaining() > 80): return False
            tgo, e_fast = self.slot_tgo(sim, f); cap, early = self.cap_for(f, tgo, e_fast)
            if early > 60 and self.stretch(sim, f, early * cap / 3600 * 0.9): self.stretched.add(f.cs); self.say_speed(sim, f, cap); return True
            return False
        if c == "HOLD":
            if not (tick and f.arr and f.cs in self.sta and not f.hold): return False
            tgo, e_fast = self.slot_tgo(sim, f); cap, early = self.cap_for(f, tgo, e_fast)
            return early > 60 and (self.hold_ok(sim, f) if self.shield else not sim.validate(Instr("HOLD", f.cs, f.sector, {}))) and self.hold(sim, f, early)
        if c == "DIRECT":
            d = self.direct(sim, f); pts = [(f.x, f.y)] + (d or [])
            if not d or sum(math.dist(p, q) for p, q in zip(pts, pts[1:])) >= f.remaining() - 1 and not obs_sua(sim, f): return False
            return sim.issue(Instr("ROUTE", f.cs, f.sector, {"path": [list(q) for q in d]}), f"{f.cs}, re-cleared direct")
        return False


class B2NoShield(B2):
    """Ablation: the net alone (validator still on, no probe veto, no resolver fallback)."""
    def __init__(self): super().__init__(shield=False)


class Dagger(B2):
    """DAgger sampler: the learner (B2, current weights) flies; every probe cycle B1 is asked, on a throw-away copy of the
    world and of the planner state, what it would say there. Labels come from B1, states from the learner."""
    def __init__(self, keep_none=0.05, seed=0, shield=True):
        super().__init__(shield=shield); self.samples, self.keep_none = [], keep_none
        import random; self.rng = random.Random(seed)

    def act(self, sim):
        if sim.t < self.next_probe: return
        import copy
        memo = {id(sim.er): sim.er, id(sim.sua_box): sim.sua_box, id(self.net): self.net, id(sim.ev): [], id(sim.frames): []}
        s2 = copy.deepcopy(sim, memo); e = s2.brain                 # the brain copy keeps the learner's slots, locks, stretches
        e.__class__ = Recorder; e.samples, e.keep_none, e.rng = self.samples, self.keep_none, self.rng
        Recorder.act(e, s2)                                          # B1's answer in this state, appended to self.samples
        super().act(sim)
