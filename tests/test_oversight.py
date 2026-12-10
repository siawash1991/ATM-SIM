import json, pathlib, tempfile, unittest
from atmsim import oversight, bench
from atmsim.ersim import run, B1
from atmsim.enroute import EnRoute
from atmsim.b2 import B2NoShield

ER = EnRoute("ZLA")


class Oversight(unittest.TestCase):
    def test_finds_explains_and_files_losses(self):
        sim = run(ER, B2NoShield(), seed=1, n=60, minutes=90)          # the ablation: known to lose separation on this seed
        inc = oversight.review(sim.ev)
        los = [i for i in inc if i["kind"] == "LOS"]
        self.assertEqual(len(los), sim.stats["losses"]); self.assertGreater(len(los), 0)
        self.assertTrue(all(i["sev"] == "B" and i["cause"] and i["why"] for i in los))
        self.assertIn("B LOS", oversight.report(inc, "t"))
        bad = [i for i in inc if i["sev"] in "AB"]                     # every A/B incident is filed (LOS, NMAC, SUA)
        with tempfile.TemporaryDirectory() as d:
            oversight.REGRESSIONS, oversight.LESSONS = pathlib.Path(d) / "r", pathlib.Path(d) / "l"
            rid = oversight.file_incidents(inc, "X", "tactical", 1, 60, 90)
            reg = json.loads((oversight.REGRESSIONS / f"{rid}.json").read_text())
            self.assertEqual((reg["seed"], len(reg["found"])), (1, len(bad)))
            self.assertEqual(len(list(oversight.LESSONS.glob("*.md"))), len({"-".join(i["cs"]) for i in bad}))   # one lesson per pair
            oversight.file_incidents(inc, "X", "tactical", 1, 60, 90)   # filing twice adds nothing
            self.assertEqual(len(json.loads((oversight.REGRESSIONS / f"{rid}.json").read_text())["found"]), len(bad))

    def test_reasoning_and_close_calls_logged_without_changing_the_run(self):
        sim = run(ER, B1(), seed=0, n=60, minutes=90)
        self.assertEqual(sim.stats["losses"], 0)
        self.assertTrue(any(e["type"] == "think" and e["text"].startswith("First contact") for e in sim.ev))
        cc = [e for e in sim.ev if e["type"] == "close_call"]
        self.assertTrue(cc and all(5.0 <= e["nm"] < 6.0 and e["ft"] < 1000 for e in cc))


class Bench(unittest.TestCase):
    def test_one_run_and_score(self):
        r = bench.one(("B1", "atmsim.ersim:B1", "smoke", 3, 12, 20))
        s = bench.score([r])
        self.assertEqual((s["runs"], s["flights"], s["safety"]), (1, 12, 0))
        self.assertIn("fuel_kg", s)


if __name__ == "__main__":
    unittest.main()
