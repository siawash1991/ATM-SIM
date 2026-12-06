import unittest
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "ZLA_routes.geojson"
W = Path(__file__).parent.parent / "atmsim" / "b2_weights.json"

@unittest.skipUnless(DATA.exists() and W.exists(), "fetch ZLA and train B2 first")
class B2Learned(unittest.TestCase):
    """E4: learned policy behind the shield, on a seed it never trained on (training seeds are 100+)."""
    @classmethod
    def setUpClass(cls):
        from atmsim.enroute import EnRoute
        from atmsim.ersim import run, B1
        from atmsim.b2 import B2, Recorder
        cls.er, cls.go, cls.B1, cls.Recorder = EnRoute("ZLA"), staticmethod(run), B1, Recorder
        cls.br = B2(); cls.m = run(cls.er, cls.br, seed=6, n=60).summary()

    def test_safe_and_complete(self):
        m = self.m
        self.assertEqual(m["completed"], m["flights"]); self.assertEqual(m["losses"], 0); self.assertEqual(m["sua_infringements"], 0)
        self.assertEqual(m["rejections"], 0)

    def test_the_net_does_the_work(self):
        b = self.br.b2
        self.assertGreater(b["net_actions"], 3 * b["shield_fixes"])          # the shield is a backstop, not the controller

    def test_recording_does_not_change_b1(self):
        self.assertEqual(self.go(self.er, self.Recorder(), seed=6, n=60).summary(), self.go(self.er, self.B1(), seed=6, n=60).summary())

W3 = W.with_name("b3_weights.json")

@unittest.skipUnless(DATA.exists() and W3.exists(), "fetch ZLA and train B3 first")
class B3RL(unittest.TestCase):
    """E4: the RL fine-tune keeps the shield's guarantee on an unseen seed."""
    def test_safe_and_complete(self):
        from atmsim.enroute import EnRoute
        from atmsim.ersim import run
        from atmsim.b3 import B3
        br = B3(); m = run(EnRoute("ZLA"), br, seed=6, n=60).summary()
        self.assertEqual(m["completed"], m["flights"]); self.assertEqual(m["losses"], 0); self.assertEqual(m["sua_infringements"], 0)
        self.assertGreater(br.b2["net_actions"], 3 * br.b2["shield_fixes"])

if __name__ == "__main__": unittest.main()
