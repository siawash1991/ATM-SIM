"""B3 (E4): the B2 network fine-tuned by reinforcement learning, flown behind the same safety shield.

Starts from B2's weights (imitation of B1 + DAgger) and is trained (`python -m atmsim.b3_train`, needs torch) to lower a
per-flight cost instead of copying B1:  fuel + 500 kg per MIT violation at its hand-off + 1000 kg if it reaches the TRACON too high
+ 1000 kg per loss of separation it is part of + 30 kg per instruction the shield had to give it + 5 kg per vetoed net action
+ 2 kg per net instruction (workload). Each flight is one agent of a shared policy; credit is per flight (its own cost), and the
baseline is the same flight's mean cost over the other rollouts of the same seed (leave-one-out). The shield stays on in training
and in use, so the policy learns what is efficient inside the safe set, not how to be safe.
A first run with 300 / 200 kg for MIT / too high learned to trade hand-off altitude for fuel (96.4 % arrivals at altitude,
-11 kg fuel per flight on seeds 0-11): the penalties have to price the constraint, not just mention it.
ponytail: whole-episode credit per flight (no per-step value function); fine for ~10 decisions per flight, revisit if it stalls."""
import math, random
from pathlib import Path
from .b2 import B2, Net, CLASSES
from .ersim import B0

WEIGHTS3 = Path(__file__).with_name("b3_weights.json")
C_MIT, C_ALT, C_LOSS, C_FIX, C_VETO, C_INSTR = 500.0, 1000.0, 1000.0, 30.0, 5.0, 2.0


class B3(B2):
    """Deployed B3: B2's machinery with the RL-tuned weights (greedy)."""
    def __init__(self, shield=True, net=None): super().__init__(shield=shield, net=net or Net(WEIGHTS3))


class Rollout(B2):
    """Training rollout: sample the class from the policy (softmax) and log (own, nb, class, logp, callsign) per decision."""
    def __init__(self, net, seed, keep_none=0.05):
        super().__init__(shield=True, net=net); self.rng, self.keep_none, self.log, self.instr = random.Random(seed), keep_none, [], {}

    def choose(self, f, own, nb):
        lg = self.net.logits(own, nb); m = max(lg); e = [math.exp(v - m) for v in lg]; z = sum(e)
        r, k = self.rng.random() * z, 0
        while k < len(e) - 1 and r >= e[k]: r -= e[k]; k += 1
        if k or self.rng.random() < self.keep_none:                    # NONE decisions kept 1 in 20 (weighted back in training)
            self.log.append((own, nb, k, math.log(e[k] / z), f.cs))
        return CLASSES[k]

    def do(self, sim, f, c, tick):
        n0 = sim.stats["instructions"]; ok = super().do(sim, f, c, tick)
        self.instr[f.cs] = self.instr.get(f.cs, 0) + sim.stats["instructions"] - n0
        return ok


def flight_costs(sim, br):
    """Per-callsign cost of one finished run (see module doc)."""
    c = {cs: f.s["fuel_kg"] for cs, f in sim.fl.items()}
    last = {}
    for e in sim.ev:
        if e["type"] == "handoff_tracon":
            f = sim.fl[e["cs"]]; p = last.get(f.stream)
            if p is not None and (e["t"] - p) * 250 / 3600 < B0.MIT_NM - 0.5: c[f.cs] += C_MIT
            last[f.stream] = e["t"]
            if not e["ok"]: c[f.cs] += C_ALT
        elif e["type"] == "separation_loss": c[e["a"]] += C_LOSS; c[e["b"]] += C_LOSS
    for cs in c:
        c[cs] += C_FIX * br.fixes.get(cs, 0) + C_VETO * br.vetoes.get(cs, 0) + C_INSTR * getattr(br, "instr", {}).get(cs, 0)
    return c
