import unittest
from pathlib import Path
from atmsim.enroute import EnRoute, compare, hull, inside, path_hits, length

class Geometry(unittest.TestCase):
    def test_primitives(self):
        sq = [[(0, 0), (10, 0), (10, 10), (0, 10)]]
        self.assertTrue(inside((5, 5), sq)); self.assertFalse(inside((15, 5), sq))
        self.assertTrue(path_hits([(-5, 5), (15, 5)], sq)); self.assertFalse(path_hits([(-5, 15), (15, 15)], sq))
        self.assertEqual(sorted(hull([(0, 0), (10, 0), (10, 10), (0, 10), (5, 5)])), [(0, 0), (0, 10), (10, 0), (10, 10)])

@unittest.skipUnless((Path(__file__).parent.parent / "data" / "ZLA_routes.geojson").exists(), "run fetch_enroute.py ZLA first")
class ZLA(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.w = EnRoute("ZLA")

    def test_airports_inside_center(self):
        for a in ("KLAX", "KSAN", "KLAS"): self.assertTrue(self.w.in_center(self.w.airports[a]["xy"]), a)
        self.assertFalse(self.w.in_center(self.w.airports["KSFO"]["xy"]))   # Oakland Center

    def test_route_ordering_and_sua_clearance(self):
        for c in compare(self.w, [("KLAS", "KSAN"), ("KPHX", "KSAN")]):
            self.assertLessEqual(c["direct_nm"], c["free_nm"]); self.assertLessEqual(c["free_nm"], c["airway_nm"])
            self.assertTrue(c["direct_sua"])                                   # both direct lines cross restricted areas at FL350
            self.assertEqual(self.w.sua_hits(c["free_path"], 35000), [])
            self.assertAlmostEqual(length(c["free_path"]), c["free_nm"], places=0)

if __name__ == "__main__": unittest.main()
