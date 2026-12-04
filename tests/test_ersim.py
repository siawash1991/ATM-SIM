import unittest
from pathlib import Path
from atmsim.sim import Instr

DATA = Path(__file__).parent.parent / "data" / "ZLA_routes.geojson"

@unittest.skipUnless(DATA.exists(), "run fetch_enroute.py ZLA first")
class B0Baseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atmsim.enroute import EnRoute
        from atmsim.ersim import run
        cls.er, cls.go = EnRoute("ZLA"), staticmethod(run)
        cls.sim = run(cls.er, seed=6, n=60)

    def test_everyone_handed_off_safely(self):
        m = self.sim.summary()
        self.assertEqual(m["completed"], m["flights"]); self.assertEqual(m["losses"], 0); self.assertEqual(m["sua_infringements"], 0)
        self.assertGreater(m["level_climb_min"] + m["level_desc_min"], 0)          # B0 = step climbs/descents by design

    def test_deterministic(self):
        self.assertEqual(self.go(self.er, seed=6, n=60).summary(), self.sim.summary())

    def test_validator(self):
        from atmsim.ersim import ErSim, scenario
        sim = ErSim(self.er, 0); sp = scenario(self.er, 0, 5)[0]; sp["at"] = 0; sim.add(sp); sim.step()
        cs = sp["cs"]
        self.assertFalse(sim.issue(Instr("ALT", cs, "X", {"alt": 60000}))); self.assertEqual(sim.ev[-1]["reason"], "ALT_OUT_OF_BOUNDS")
        self.assertFalse(sim.issue(Instr("SPEED", cs, "X", {"kt": 120}))); self.assertEqual(sim.ev[-1]["reason"], "SPEED_OUT_OF_BOUNDS")
        self.assertFalse(sim.issue(Instr("ALT", "NOPE", "X", {"alt": 20000})))

if __name__ == "__main__": unittest.main()
