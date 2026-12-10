"""v0.5: the lower 48 in one world (true distances, ZNY in two pieces, neighbour grid)."""
import math, random, unittest
from types import SimpleNamespace
from atmsim.enroute import EnRoute, R_NM
from atmsim.ersim import ErSim


def gc_nm(lat1, lon1, lat2, lon2):
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    return 2 * R_NM * math.asin(math.sqrt(math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2))


class Conus(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.er = EnRoute("CONUS")

    def test_twenty_centers_and_new_york(self):
        self.assertEqual(len(self.er.ids), 20)
        for a in ("KJFK", "KEWR", "KLGA"): self.assertEqual(self.er.center_of(self.er.airports[a]["xy"]), "ZNY")

    def test_true_distance_at_the_edges(self):
        """The projection stretches up to 2 % at Seattle or Boston; true_nm must not."""
        for lat, lon in ((47.4, -122.3), (42.4, -71.0), (25.8, -80.3)):
            for brg in (0, 45, 90):
                lat2, lon2 = lat + 5 / 60 * math.cos(math.radians(brg)), lon + 5 / 60 * math.sin(math.radians(brg)) / math.cos(math.radians(lat))
                a, b = self.er.xy(lon, lat), self.er.xy(lon2, lat2)
                self.assertAlmostEqual(self.er.true_nm(a, b) / gc_nm(lat, lon, lat2, lon2), 1.0, delta=0.002)

    def test_grid_is_a_superset_in_order(self):
        sim, rnd = ErSim(self.er, 0), random.Random(1)
        for i in range(400):
            sim.fl[f"T{i}"] = SimpleNamespace(cs=f"T{i}", x=rnd.uniform(-1300, 1300), y=rnd.uniform(-800, 800), gs=450.0, done=False)
        act = sim.active()
        for f in act[:50]:
            for r in (6, 100, 180):
                got = sim.nearby((f.x, f.y), r)
                self.assertTrue({g.cs for g in act if math.dist((f.x, f.y), (g.x, g.y)) < r} <= {g.cs for g in got})
                self.assertEqual([g.cs for g in got], [g.cs for g in act if g in got])   # same order as active()


class Meet(unittest.TestCase):
    def test_between_samples(self):
        from atmsim.ersim import meet
        o = (0.0, 0.0, 0.0)
        self.assertTrue(meet(o, (3.73, 0, -1137), o, (6.06, 0, -720), 6.0))     # B1 regression s1: inside 6 NM / 1000 ft only in between
        self.assertFalse(meet(o, (10, 0, 0), o, (12, 0, 0), 5.0))              # opening, never inside
        self.assertFalse(meet(o, (1, 0, 3000), o, (1, 0, 2000), 5.0))          # close laterally, never within 1000 ft
        self.assertTrue(meet(o, (-5, 1, 0), o, (5, 1, 0), 2.0))                # passes through between the ends


if __name__ == "__main__":
    unittest.main()
