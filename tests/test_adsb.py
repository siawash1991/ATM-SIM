"""v0.4 real traffic: leg splitting, route simplification and the scenario, on a synthetic trace (no download needed)."""
import unittest
from atmsim.adsb import legs_of, rdp, scenario, BOX
from atmsim.enroute import EnRoute


def trace(t0, pts, cs="SWA123", typ="B738"):
    """pts: (s after t0, lat, lon, alt or 'ground', gs); the callsign rides on every 10th point, as in real traces."""
    return dict(icao="a00001", t=typ, timestamp=t0,
                trace=[[s, la, lo, al, gs, 0, 0, 0, {"flight": cs, "tas": 300} if i % 10 == 0 else None] for i, (s, la, lo, al, gs) in enumerate(pts)])


class TestAdsb(unittest.TestCase):
    def test_rdp_keeps_corners_only(self):
        line = [(float(i), 0.0) for i in range(50)] + [(49.0, float(j)) for j in range(1, 50)]
        self.assertEqual(rdp(line, 1.0), [(0.0, 0.0), (49.0, 0.0), (49.0, 49.0)])

    def test_ground_stop_splits_and_trims(self):
        # LAX gate 1 h, fly to LAS, sit 20 min (no gap > 30 min), fly back: two legs, gate time dropped
        lax, las = (33.94, -118.41), (36.08, -115.15)
        pts = [(s, *lax, "ground", 0) for s in range(0, 3600, 60)]
        pts += [(3600 + 60 * k, lax[0] + (las[0] - lax[0]) * k / 40, lax[1] + (las[1] - lax[1]) * k / 40, 30000 if 3 < k < 37 else 1000 * k if k <= 3 else 1000 * (40 - k), 400) for k in range(41)]
        pts += [(6060 + 60 * k, *las, "ground", 0) for k in range(20)]
        pts += [(7300 + 60 * k, las[0] + (lax[0] - las[0]) * k / 40, las[1] + (lax[1] - las[1]) * k / 40, 30000 if 3 < k < 37 else 1500 + 1000 * min(k, 40 - k), 400) for k in range(41)]
        legs = legs_of(trace(1796774400.0, pts), BOX["WEST"])
        self.assertEqual(len(legs), 2)
        self.assertLess(legs[0]["pts"][-1][0] - legs[0]["pts"][0][0], 3 * 3600)
        self.assertEqual(legs[0]["st"], "B738")

    def test_turboprop_and_private_left_out(self):
        pts = [(60 * k, 34 + k * 0.05, -118, 25000, 300) for k in range(30)]
        self.assertEqual(legs_of(trace(0.0, pts, typ="DH8D"), BOX["WEST"]), [])
        self.assertEqual(legs_of(trace(0.0, pts, cs="N123AB"), BOX["WEST"]), [])

    def test_scenario_from_real_leg(self):
        er = EnRoute("WEST")
        sfo, lax = (37.62, -122.38), (33.94, -118.41)
        pts = [[600 + 60 * k, sfo[0] + (lax[0] - sfo[0]) * k / 60, sfo[1] + (lax[1] - sfo[1]) * k / 60,
                0 if k == 0 or k == 60 else min(35000, 2500 * k, 2500 * (60 - k)), 420, 440] for k in range(61)]
        specs, real = scenario(er, dict(legs=[dict(icao="x", cs="UAL1", t="A320", st="B738", pts=pts)]), 0, 1)
        self.assertEqual(len(specs), 1); s = specs[0]
        self.assertEqual((s["orig"], s["dest"], s["dep"], s["arr"], s["rfl"]), ("KSFO", "KLAX", True, True, 35000))
        self.assertGreater(real["UAL1"]["nm"], 200); self.assertGreater(real["UAL1"]["kg"], 0)


if __name__ == "__main__":
    unittest.main()
