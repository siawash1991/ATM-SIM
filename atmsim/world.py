"""Airport world built from real data: OurAirports runways + OSM aeroway taxi graph + stands.
Local frame: x east, y north, metres, origin = airport reference point."""
import heapq, json, math
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
FT, NM = 0.3048, 1852.0
TERM_M = 300.0       # a stand this close to an OSM aeroway=gate node counts as a terminal stand
RWY_CLEAR_M = 40.0   # taxi edges closer than this to a runway centreline count as runway crossings/incursions

def hdg_to_vec(h):  # compass heading (deg) -> unit (x east, y north)
    r = math.radians(h); return math.sin(r), math.cos(r)

def vec_to_hdg(dx, dy): return math.degrees(math.atan2(dx, dy)) % 360

class Runway:
    def __init__(self, ident, thr, other, elev_ft):
        self.ident, self.thr, self.elev_ft = ident, thr, elev_ft
        dx, dy = other[0] - thr[0], other[1] - thr[1]
        self.length = math.hypot(dx, dy)
        self.dir = (dx / self.length, dy / self.length)       # landing direction
        self.heading = vec_to_hdg(dx, dy)
    def along(self, p):   # (s along runway from threshold, signed cross-track) in metres
        rx, ry = p[0] - self.thr[0], p[1] - self.thr[1]
        return rx * self.dir[0] + ry * self.dir[1], rx * -self.dir[1] + ry * self.dir[0]
    def point(self, s): return self.thr[0] + self.dir[0] * s, self.thr[1] + self.dir[1] * s

class World:
    def __init__(self, icao="KSAN"):
        apt = json.loads((DATA / f"{icao}_airport.json").read_text())
        self.icao, self.name = icao, apt["name"]
        self.lat0, self.lon0, self.elev_ft = float(apt["latitude_deg"]), float(apt["longitude_deg"]), float(apt["elevation_ft"])
        self._kx = 111320.0 * math.cos(math.radians(self.lat0)); self._ky = 110574.0
        self.runways = {}
        for r in json.loads((DATA / f"{icao}_runways.json").read_text()):
            if r["closed"] == "1": continue
            le = self.xy(float(r["le_latitude_deg"]), float(r["le_longitude_deg"]))
            he = self.xy(float(r["he_latitude_deg"]), float(r["he_longitude_deg"]))
            self.runways[r["le_ident"]] = Runway(r["le_ident"], le, he, float(r["le_elevation_ft"] or self.elev_ft))
            self.runways[r["he_ident"]] = Runway(r["he_ident"], he, le, float(r["he_elevation_ft"] or self.elev_ft))
        self._rcache = {}
        self.freqs = {}
        for r in json.loads((DATA / f"{icao}_freqs.json").read_text()):
            role = {"TWR": "TWR", "GND": "GND", "APP": "APP", "RMP": "RMP", "RAMP": "RMP"}.get(r["type"].upper())
            if role: self.freqs.setdefault(role, r["frequency_mhz"])
        self._load_osm(json.loads((DATA / f"{icao}_osm.json").read_text()))

    def xy(self, lat, lon): return (lon - self.lon0) * self._kx, (lat - self.lat0) * self._ky

    def _load_osm(self, osm):
        self.nodes, self.adj, self.lines, self.stands = {}, defaultdict(list), [], {}
        self.runway_nodes, gates = set(), []
        for e in osm["elements"]:
            tags, kind = e.get("tags", {}), e.get("tags", {}).get("aeroway")
            if e["type"] == "way" and kind in ("taxiway", "taxilane", "runway"):
                pts = [self.xy(g["lat"], g["lon"]) for g in e["geometry"]]
                self.lines.append((kind, [list(p) for p in pts], e["nodes"][0]))
                name = tags.get("ref") or tags.get("name") or ("RWY" if kind == "runway" else "taxilane")
                for nid, p in zip(e["nodes"], pts): self.nodes[nid] = p
                for a, b in zip(e["nodes"], e["nodes"][1:]):
                    d = math.dist(self.nodes[a], self.nodes[b])
                    k = "runway" if kind == "runway" else "taxi"
                    self.adj[a].append((b, d, name, k)); self.adj[b].append((a, d, name, k))
                    if k == "runway": self.runway_nodes.update((a, b))
            elif kind == "gate" and e["type"] == "node": gates.append(self.xy(e["lat"], e["lon"]))
            elif kind == "parking_position":
                if e["type"] == "node": p = self.xy(e["lat"], e["lon"])
                else:
                    g = [self.xy(q["lat"], q["lon"]) for q in e["geometry"]]
                    p = (sum(q[0] for q in g) / len(g), sum(q[1] for q in g) / len(g))
                self.stands[f"{e['type'][0]}{e['id']}"] = {"id": f"{e['type'][0]}{e['id']}", "ref": tags.get("ref", ""), "xy": p}
        # keep only the main connected component: the 4.5 km radius also catches NAS North Island (runway 18/36)
        main = self.components()[0]
        self.nodes = {n: p for n, p in self.nodes.items() if n in main}
        self.adj = defaultdict(list, {n: es for n, es in self.adj.items() if n in main})
        self.runway_nodes &= main
        self.lines = [(k, pts) for k, pts, n0 in self.lines if n0 in main]
        # snap stands to nearest non-runway taxi node and add a synthetic access edge
        taxi_nodes = [n for n, es in self.adj.items() if any(k == "taxi" for *_, k in es)]
        for s in list(self.stands.values()):
            n = min(taxi_nodes, key=lambda n: math.dist(self.nodes[n], s["xy"]))
            d = math.dist(self.nodes[n], s["xy"])
            if d > 150: del self.stands[s["id"]]; continue      # unreachable apron: drop
            s["term"] = any(math.dist(s["xy"], g) < TERM_M for g in gates)   # passenger-terminal stand = an OSM gate within TERM_M (cargo/GA ramps have none)
            sid = "S" + s["id"]; self.nodes[sid] = s["xy"]; s.update(node=sid, snap_m=d)
            self.adj[n].append((sid, d, "stand", "taxi")); self.adj[sid].append((n, d, "stand", "taxi"))

    def components(self):
        seen, comps = set(), []
        for n in self.adj:
            if n in seen: continue
            st, c = [n], set()
            while st:
                u = st.pop()
                if u in c: continue
                c.add(u); st += [v for v, *_ in self.adj[u]]
            seen |= c; comps.append(c)
        return sorted(comps, key=len, reverse=True)

    def exits(self, ident):
        """Runway nodes where a non-runway edge leaves; [(s_along_m, node_id)] sorted."""
        rw, out = self.runways[ident], []
        for n in self.runway_nodes:
            if any(k == "taxi" for *_, k in self.adj[n]):
                s, ct = rw.along(self.nodes[n])
                if abs(ct) < 40 and 0 < s < rw.length: out.append((s, n))
        return sorted(out)

    def exit_path(self, ident, n):
        """Greedy path from a runway exit node away from the runway until >55 m off the centreline.
        -> (nodes after n, name of first taxiway edge)"""
        rw, path, prev, first = self.runways[ident], [], None, None
        for _ in range(80):             # OSM curves are many short segments
            nb = [(abs(rw.along(self.nodes[v])[1]), v, nm) for v, _, nm, k in self.adj[n] if k == "taxi" and v != prev]
            if not nb: break
            _, v, nm = max(nb); first = first or nm; prev, n = n, v; path.append(n)
            if abs(rw.along(self.nodes[n])[1]) > 55: break
        return path, first

    def _seg_dist(self, p, q, a, b):
        """Min distance between segments pq and ab (2-D, metres)."""
        def cr(o, u, v): return (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0])
        if cr(p, q, a) * cr(p, q, b) < 0 and cr(a, b, p) * cr(a, b, q) < 0: return 0.0   # proper intersection
        def pd(x, u, v):
            dx, dy = v[0] - u[0], v[1] - u[1]; L = dx * dx + dy * dy
            t = 0 if L == 0 else max(0, min(1, ((x[0] - u[0]) * dx + (x[1] - u[1]) * dy) / L))
            return math.dist(x, (u[0] + t * dx, u[1] + t * dy))
        return min(pd(p, a, b), pd(q, a, b), pd(a, p, q), pd(b, p, q))

    def near_runway(self, u, v):
        """True if taxi edge u-v comes within RWY_CLEAR_M of any runway centreline (cached)."""
        key = frozenset((u, v))  # node ids mix ints (OSM) and strings (stand nodes)
        if key not in self._rcache:
            p, q = self.nodes[u], self.nodes[v]
            self._rcache[key] = any(self._seg_dist(p, q, r.thr, (r.thr[0] + r.dir[0] * r.length, r.thr[1] + r.dir[1] * r.length)) < RWY_CLEAR_M for r in self.runways.values())
        return self._rcache[key]

    def route_ok(self, nodes):
        """Geometric runway check for a node route (no edge within RWY_CLEAR_M of a runway)."""
        return not any(self.near_runway(u, v) for u, v in zip(nodes, nodes[1:]))

    def route(self, a, b):
        """Dijkstra on taxi edges only (never walks along or across a runway). -> (nodes, taxiway-name list, metres) or None."""
        dist, prev, pq = {a: 0.0}, {}, [(0.0, a)]
        while pq:
            d, u = heapq.heappop(pq)
            if u == b: break
            if d > dist.get(u, 1e18): continue
            for v, w, nm, k in self.adj[u]:
                if k != "taxi" or v in self.runway_nodes or self.near_runway(u, v): continue   # touching or crossing a runway: not allowed in Phase 0
                if d + w < dist.get(v, 1e18): dist[v], prev[v] = d + w, (u, nm); heapq.heappush(pq, (d + w, v))
        if b not in dist: return None
        nodes, names = [b], []
        while nodes[-1] != a:
            u, nm = prev[nodes[-1]]; nodes.append(u)
            if nm not in ("stand",) and (not names or names[-1] != nm): names.append(nm)
        return nodes[::-1], names[::-1], dist[b]
