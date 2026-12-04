"""Serve a finished ATM-SIM run as a dump1090/readsb-style aircraft.json for
Gods Eye View's "Local ADS-B" layer.  Real-time 1x, looping.  Stdlib only.

    python3 bridge_gev.py [runs/demo] [--port 8090]
    GEV .env:  LOCAL_RECEIVER_FEEDS=1090=http://localhost:8090/aircraft.json

Every aircraft here is SIMULATED (registration "SIMULATED", desc says so, hex in F-range).
"""
import argparse, bisect, hashlib, json, math, os, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
CAT = {"H": "A5", "M": "A3", "L": "A1"}   # ADS-B emitter category; GEV wants ^[A-D][0-7]$
GROUND = {"HOLD", "TAXI", "EXIT", "PARKED"}
GAP = 20.0                                 # seconds of empty sky before the loop restarts


def hexid(cs):  # deterministic 6-hex, kept in F0xxxx-FFxxxx to stay away from busy real blocks
    return "f%05x" % (int(hashlib.sha1(cs.encode()).hexdigest(), 16) & 0xFFFFF)


def lerp_deg(a, b, u):
    return (a + ((b - a + 180) % 360 - 180) * u) % 360


class Feed:
    def __init__(self, run):
        r = json.load(open(os.path.join(run, "replay.json")))
        apt = json.load(open(os.path.join(HERE, "data", "KSAN_airport.json")))
        self.lat0, self.lon0 = float(apt["latitude_deg"]), float(apt["longitude_deg"])
        self.kx = 111320.0 * math.cos(math.radians(self.lat0)); self.ky = 110574.0
        self.frames = r["frames"]; self.ts = [f[0] for f in self.frames]
        self.cat = {e["cs"]: e["cat"] for e in r["events"] if e["type"] == "spawn"}
        self.typ = {e["cs"]: e["actype"] for e in r["events"] if e["type"] == "spawn"}
        self.span = self.ts[-1] + GAP
        self.t0 = time.time()

    def at(self, t):
        i = bisect.bisect_right(self.ts, t) - 1
        if i < 0 or t > self.ts[-1]:
            return []
        cur = {a[0]: a for a in self.frames[i][1:]}
        nxt = {a[0]: a for a in self.frames[min(i + 1, len(self.frames) - 1)][1:]}
        u = 0 if i + 1 >= len(self.ts) else (t - self.ts[i]) / (self.ts[i + 1] - self.ts[i])
        out = []
        for cs, a in cur.items():
            b = nxt.get(cs, a)
            x, y, alt, gs = (a[k] + (b[k] - a[k]) * u for k in (1, 2, 3, 4))
            out.append(dict(
                hex=hexid(cs), flight=cs, r="SIMULATED",
                lat=round(self.lat0 + y / self.ky, 6), lon=round(self.lon0 + x / self.kx, 6),
                alt_baro="ground" if a[6] in GROUND else round(alt), gs=round(gs, 1),
                track=round(lerp_deg(a[5], b[5], u), 1), category=CAT.get(self.cat.get(cs), "A3"),
                t=self.typ.get(cs, ""), desc="SIMULATED (ATM-SIM)", seen=0.0, seen_pos=0.0))
        return out

    def json(self):
        now = time.time()
        return json.dumps(dict(now=now, messages=0, aircraft=self.at((now - self.t0) % self.span)))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("run", nargs="?", default=os.path.join(HERE, "runs", "demo"))
    p.add_argument("--port", type=int, default=8090)
    a = p.parse_args()
    feed = Feed(a.run)

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?")[0] not in ("/aircraft.json", "/data/aircraft.json"):
                self.send_error(404); return
            body = feed.json().encode()
            self.send_response(200)
            for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(body))),
                         ("Cache-Control", "no-store"), ("Access-Control-Allow-Origin", "*")):
                self.send_header(k, v)
            self.end_headers(); self.wfile.write(body)
        def log_message(self, *_): pass

    print(f"serving {a.run} ({feed.span:.0f}s loop) on http://127.0.0.1:{a.port}/aircraft.json")
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()


if __name__ == "__main__":
    main()
