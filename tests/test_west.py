import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent


class Fuel(unittest.TestCase):
    def test_openap_table(self):
        from atmsim.fuel import kg_per_h
        for t in ("B738", "A321", "E175", "B789"):
            self.assertGreater(kg_per_h(t, 5000, 250, "C"), kg_per_h(t, 5000, 250, "R"))     # climb > level > idle descent
            self.assertGreater(kg_per_h(t, 5000, 250, "R"), kg_per_h(t, 5000, 250, "D"))
            self.assertEqual(kg_per_h(t, 12000, 240, "H"), kg_per_h(t, 12000, 240, "R"))    # holding = level at holding speed
        # per nautical mile, a level-off at 11,000 ft costs more than cruise at FL350: what the old fixed table could not see
        self.assertGreater(kg_per_h("B738", 11000, 300, "R") / 300, 1.3 * kg_per_h("B738", 35000, 450, "R") / 450)
        self.assertLess(kg_per_h("B789", 35000, 480, "R"), 9000); self.assertGreater(kg_per_h("E175", 35000, 430, "R"), 1000)


@unittest.skipUnless(all((ROOT / "data" / f"{c}_routes.geojson").exists() for c in ("ZLA", "ZOA", "ZAB")), "fetch ZLA, ZOA and ZAB first")
class West(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from atmsim.enroute import EnRoute
        from atmsim.ersim import run, B0
        cls.w = EnRoute("WEST")
        cls.sim = run(cls.w, B0(), seed=1, n=90, minutes=90, peak=True, supervisor=True)

    def test_three_centers(self):
        for a, c in (("KSFO", "ZOA"), ("KLAX", "ZLA"), ("KPHX", "ZAB"), ("KABQ", "ZAB")):
            self.assertEqual(self.w.center_of(self.w.airports[a]["xy"]), c, a)
        self.assertIsNone(self.w.center_of(self.w.xy(-87.9, 41.98)))                     # Chicago: outside the region

    def test_gate_to_gate_across_centers(self):
        m = self.sim.summary()
        self.assertEqual((m["completed"], m["losses"], m["sua_infringements"]), (m["flights"], 0, 0))
        self.assertGreater(m["center_handoffs"], 30)
        self.assertLess(m["freq_changes"], m["handoffs"])                                 # combined positions need fewer frequency changes

    def test_supervisor_follows_traffic(self):
        tl = self.sim.supervisor.timeline; n = [len(d) for t, d in tl]
        self.assertEqual(n[0], 3)                                                        # one position per Center when it is quiet
        self.assertGreater(max(n), 3); self.assertEqual(n[-1], 3)                         # split at the peak, combined again after
        self.assertTrue(any(e["type"] == "think" and e["role"] == "SUP" and "split" in e["text"] for e in self.sim.ev))


if __name__ == "__main__":
    unittest.main()
