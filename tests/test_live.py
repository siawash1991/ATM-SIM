import unittest
from atmsim.enroute import EnRoute
from atmsim.live import inverse


class Live(unittest.TestCase):
    def test_inverse_projection_round_trip(self):
        """live.inverse undoes EnRoute.xy (azimuthal equidistant), so the map draws aircraft where the sim flew them."""
        class W: lat0, lon0 = 38.5, -96.2
        ll = inverse(W.lat0, W.lon0)
        for lon, lat in [(-117.19, 32.73), (-73.78, 40.64), (-122.31, 47.45), (-80.29, 25.79), (-96.2, 38.5)]:
            x, y = EnRoute.xy(W, lon, lat)
            self.assertAlmostEqual(ll(x, y)[0], lon, places=2); self.assertAlmostEqual(ll(x, y)[1], lat, places=2)


if __name__ == "__main__":
    unittest.main()
