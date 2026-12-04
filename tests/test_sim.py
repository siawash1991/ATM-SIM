"""Smallest checks that fail if the kernel/agents/safety-net break. Run: python3 -m unittest discover -s tests"""
import json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from run import run, FLIGHTS, metar
from atmsim.world import World
from atmsim.sim import Sim, Instr
from atmsim.agents import Approach, Tower, Ground, Ramp

def fresh(seed=0, rb=0.0):
    w = World("KSAN"); wd, ws, alt, _ = metar(); sim = Sim(w, "27", seed=seed, readback_error=rb, wind=(wd, ws), altimeter=alt)
    sim.controllers = [Approach(), Tower(), Ground(), Ramp()]
    for f in FLIGHTS: sim.spawn(f["at"], {k: v for k, v in f.items() if k != "at"})
    return sim

class T(unittest.TestCase):
    def test_baseline_end_to_end(self):
        sim, m = run("test")
        self.assertEqual(m["parked"], 3); self.assertEqual(m["landings"], 3)
        for k in ("separation_losses", "wake_losses", "rejected", "go_arounds", "landing_without_clearance"): self.assertEqual(m.get(k, 0), 0, k)
        td = sorted(sim.fl.values(), key=lambda f: f.t["touchdown"])
        self.assertEqual([f.cs for f in td], [f["cs"] for f in FLIGHTS])                 # FCFS order kept
        for a, b in zip(td, td[1:]): self.assertLess(a.t["vacated"], b.t["touchdown"])   # never two aircraft on the runway
        self.assertEqual(len({f.stand for f in sim.fl.values()}), 3)                     # distinct stands

    def test_validator_rejects_landing_clearance_on_occupied_runway(self):
        sim = fresh()
        while not (any(f.on_rwy for f in sim.fl.values()) and sim.fl["UAL789"].ils and sim.fl["UAL789"].freq == "TWR"): sim.step()
        ok = sim.issue(Instr("CLEARED_TO_LAND", "UAL789", "TWR", dict(rwy="27", wind_dir=0, wind_kt=0, exit_node=1, exit_s=1400, exit_name="C5", side="right")))
        self.assertFalse(ok); self.assertEqual(sim.ev[-1]["reason"], "RUNWAY_OCCUPIED")

    def test_validator_rejects_wrong_frequency_and_bad_speed(self):
        sim = fresh()
        while "SWA1234" not in sim.fl: sim.step()
        self.assertFalse(sim.issue(Instr("DESCEND", "SWA1234", "TWR", {"alt": 3000}))); self.assertEqual(sim.ev[-1]["reason"], "WRONG_FREQUENCY")
        self.assertFalse(sim.issue(Instr("SPEED", "SWA1234", "APP", {"kt": 90, "dir": "reduce"}))); self.assertEqual(sim.ev[-1]["reason"], "SPEED_OUT_OF_BOUNDS")

    def test_hearback_catches_injected_readback_errors(self):
        sim, m = run("test_rb", seed=1, readback_error=0.5)
        self.assertGreater(m["readback_errors_caught"], 0); self.assertEqual(m["parked"], 3)

    def test_assigned_stands_are_terminal_and_routes_clear_runway(self):
        sim, m = run("test", seed=0)
        for st in (sim.w.stands[i] for i in sim.assign.values()):
            self.assertTrue(st["term"]); self.assertGreater(sim.w.runways["27"].along(st["xy"])[1], 0)    # terminals are south of 09/27
        a = sim.w.runways["27"].along; self.assertFalse(sim.w.route_ok([n for n in sim.w.nodes if abs(a(sim.w.nodes[n])[1]) < 5][:2]))

    def test_deterministic(self):
        a, b = run("test_a", seed=3, readback_error=0.3)[1], run("test_b", seed=3, readback_error=0.3)[1]
        self.assertEqual(a, b)

if __name__ == "__main__": unittest.main()
