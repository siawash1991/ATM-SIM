import json, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent

@unittest.skipUnless((ROOT / "data" / "ZLA_routes.geojson").exists() and (ROOT / "data" / "KSAN_metar.json").exists(), "fetch ZLA and KSAN data first")
class CenterToGate(unittest.TestCase):
    """E5: flights the Center hands off to the KSAN TRACON are flown on by the Phase 0 chain to a gate."""
    @classmethod
    def setUpClass(cls):
        import run as phase0
        from atmsim.ersim import run, B1
        sim = run(None, B1(), seed=0, n=60)
        d = Path(tempfile.mkdtemp()); (d / "events.jsonl").write_text("\n".join(json.dumps(e) for e in sim.ev))
        cls.t0, cls.fl = phase0.from_enroute(d)
        cls.n_handoffs = sum(1 for e in sim.ev if e["type"] == "handoff_tracon" and e["dest"] == "KSAN")
        cls.sim, cls.m = phase0.run("test_chain", flights=cls.fl, t0=cls.t0)

    def test_every_handoff_reaches_a_gate(self):
        self.assertGreater(self.n_handoffs, 5)
        self.assertEqual(len(self.fl), self.n_handoffs)
        self.assertEqual(self.m["parked"], self.n_handoffs)
        self.assertEqual(self.m.get("rejected", 0), 0)
        self.assertEqual(self.m.get("separation_losses", 0), 0); self.assertEqual(self.m.get("wake_losses", 0), 0)

    def test_transition_matches_entry_side(self):
        rw = self.sim.rw
        east, west = rw.point(-25 * 1852), rw.point(20 * 1852)          # approach side vs departure side of runway 27
        self.assertEqual(len(self.sim.transition(*east)), 2)            # straight in: join point, FAF
        self.assertEqual(len(self.sim.transition(*west)), 4)            # downwind abeam, base turn, join point, FAF

    def test_tracon_regressions(self):
        """Approach losses found after v0.2 (facilities/SCT/lessons): a leader slowed into a crossing follower (B0 traffic, seed 1);
        two downwind arrivals merged at equal track miles (B1, seed 10); an ILS clearance cut a stretch short (B1, seed 17); an
        arrival refused the ILS with no other instruction flew on and never landed (B1, seed 19: now resequenced)."""
        import run as phase0
        from atmsim.ersim import run, B0, B1
        for brain, seed in ((B0, 1), (B1, 10), (B1, 17), (B1, 19)):
            sim = run(None, brain(), seed=seed, n=60)
            d = Path(tempfile.mkdtemp()); (d / "events.jsonl").write_text("\n".join(json.dumps(e) for e in sim.ev))
            t0, fl = phase0.from_enroute(d)
            _, m = phase0.run(f"test_chain_{seed}", flights=fl, t0=t0)
            self.assertEqual((m.get("separation_losses", 0), m.get("wake_losses", 0), m["parked"]), (0, 0, len(fl)), (brain.__name__, seed))

if __name__ == "__main__": unittest.main()
