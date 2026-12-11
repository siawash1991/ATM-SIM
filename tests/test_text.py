import unittest
from pathlib import Path

DATA = Path(__file__).parent.parent / "data" / "ZLA_routes.geojson"


class Parse(unittest.TestCase):
    def test_lines(self):
        from atmsim.textbrain import parse
        picks, bad = parse("AAL12 ALT_WANT\n- ual5: spd_meter.\n\nDAL1 FLY_AWAY\nXYZ9 HOLD\nAAL12 HOLD\nSKW64+ DIRECT\nsure, here you go", {"AAL12", "UAL5", "SKW64+"})
        self.assertEqual(picks, {"AAL12": "ALT_WANT", "UAL5": "SPD_METER", "SKW64+": "DIRECT"})
        self.assertEqual(bad, 4)                                     # unknown action, unknown callsign, repeat, chatter

    def test_cache_replays(self):
        import hashlib, json, tempfile
        from atmsim.textbrain import Chat
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "c.jsonl"; f.write_text(json.dumps({"k": hashlib.sha256(b"m\nS\nP").hexdigest(), "reply": "AAL1 HOLD"}) + "\n")
            self.assertEqual(Chat("http://127.0.0.1:9/v1", "m", cache=f)("S", "P"), "AAL1 HOLD")   # nothing listens on port 9


@unittest.skipUnless(DATA.exists(), "fetch ZLA first")
class TextBrainRun(unittest.TestCase):
    """T0: the scripted text model through the whole round trip (describe -> text -> parse -> primitives -> shield)."""
    def test_safe_and_complete(self):
        from atmsim.enroute import EnRoute
        from atmsim.ersim import run
        from atmsim.textbrain import TextBrain
        br = TextBrain(); m = run(EnRoute("ZLA"), br, seed=6, n=60).summary()
        self.assertEqual(m["completed"], m["flights"]); self.assertEqual(m["losses"], 0); self.assertEqual(m["sua_infringements"], 0)
        self.assertGreater(br.b2["prompts"], 100); self.assertGreater(br.b2["net_actions"], 50); self.assertEqual(br.b2["bad_lines"], 0)



if __name__ == "__main__": unittest.main()
