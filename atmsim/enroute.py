"""En-route world for one ARTCC, or a region of several, built from FAA open data (see fetch_enroute.py).
Frame: azimuthal-equidistant projection around the centre of the Center(s), x east / y north in nautical miles
(distances from the centre are exact; elsewhere scale error is under 0.3% within 400 NM)."""
import heapq, json, math
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
HARD_SUA = ("R", "W", "P")   # restricted, warning, prohibited: hard obstacles, always active.
# ponytail: MOAs / alert areas are advisory for IFR here (real rule: IFR may transit an active MOA only with separation).
R_NM = 3440.065
REGIONS = {"WEST": ("ZLA", "ZOA", "ZAB"),     # v0.3: Los Angeles, Oakland and Albuquerque Centers in one world
           "CONUS": ("ZLA", "ZOA", "ZAB", "ZSE", "ZLC", "ZDV", "ZMP", "ZKC", "ZFW", "ZHU", "ZME", "ZID", "ZAU", "ZOB",
                     "ZTL", "ZJX", "ZMA", "ZDC", "ZNY", "ZBW")}   # v0.5: all 20 Centers of the lower 48

def _alt(val, uom, code):
    """FAA SUA altitude -> feet MSL. ponytail: AGL/SFC limits treated as MSL (terrain ignored)."""
    if code == "UNLTD" or val in (None, "", "-9998"): return 1e6 if code == "UNLTD" or val == "-9998" else 0
    v = float(val); return v * 100 if uom == "FL" else v

def inside(p, poly):
    """Even-odd point-in-polygon; poly = list of rings (outer + holes)."""
    x, y, c = p[0], p[1], False
    for ring in poly:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1: c = not c
    return c

def seg_cross(p, q, a, b):
    def cr(o, u, v): return (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0])
    return cr(p, q, a) * cr(p, q, b) < 0 and cr(a, b, p) * cr(a, b, q) < 0

def bbox(pts): xs, ys = [p[0] for p in pts], [p[1] for p in pts]; return min(xs), max(xs), min(ys), max(ys)
def overlap(a, b): return a[0] <= b[1] and b[0] <= a[1] and a[2] <= b[3] and b[2] <= a[3]   # two bboxes touch

def path_hits(path, poly):
    """True if a polyline enters a polygon (vertex inside or edge crossing)."""
    if any(inside(p, poly) for p in path): return True
    return any(seg_cross(p, q, a, b) for p, q in zip(path, path[1:]) for ring in poly for a, b in zip(ring, ring[1:] + ring[:1]))

def hull(pts):
    """Convex hull (monotone chain), counter-clockwise."""
    pts = sorted(set(pts))
    if len(pts) < 3: return pts
    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0: h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(pts[::-1])

def length(path): return sum(math.dist(p, q) for p, q in zip(path, path[1:]))

class EnRoute:
    def __init__(self, artcc="ZLA"):
        ids = REGIONS.get(artcc, (artcc,)); multi = len(ids) > 1
        def L(n):                                                   # a region: every Center's file, duplicates (bboxes overlap) dropped
            feats = [f for a in ids for f in json.loads((DATA / f"{a}_{n}.geojson").read_text())["features"]]
            if not multi: return feats
            seen, out = set(), []
            for f in feats:
                k = json.dumps(f["properties"], sort_keys=True) + json.dumps(f["geometry"]["coordinates"][:2] if f["geometry"] else None)
                if k not in seen: seen.add(k); out.append(f)
            return out
        self.artcc, self.ids = artcc, ids
        arts = json.loads((DATA / f"{ids[0]}_artcc.geojson").read_text())["features"]   # every file holds all ARTCC outlines
        owns = {i: [f for f in arts if f["properties"]["IDENT"] == i and f["properties"]["LOCAL_TYPE"] == "ARTCC_H"] for i in ids}   # ZNY comes in two pieces
        outer = lambda g: g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
        ring = [c for o in owns.values() for c in outer(o[0]["geometry"])]
        self.lat0 = sum(c[1] for c in ring) / len(ring); self.lon0 = sum(c[0] for c in ring) / len(ring)
        P = self.polys
        self.bounds = {i: [r for f in o for r in P(f["geometry"])[0]] for i, o in owns.items()}   # high-altitude Center boundaries (pieces as even-odd rings)
        self.boundary = self.bounds[ids[0]]
        self.neighbours = defaultdict(list)
        for f in arts:
            if f["properties"]["LOCAL_TYPE"] == "ARTCC_H": self.neighbours[f["properties"]["IDENT"]] += P(f["geometry"])
        self.states = {f["properties"]["postal"]: P(f["geometry"]) for f in L("states")}
        self.sua = [dict(name=f["properties"]["NAME"], type=f["properties"]["TYPE_CODE"], polys=P(f["geometry"]),
                         floor=_alt(f["properties"]["LOWER_VAL"], f["properties"]["LOWER_UOM"], f["properties"]["LOWER_CODE"]),
                         ceil=_alt(f["properties"]["UPPER_VAL"], f["properties"]["UPPER_UOM"], f["properties"]["UPPER_CODE"]),
                         times=f["properties"]["TIMESOFUSE"]) for f in L("sua")]
        for s in self.sua: s["bb"] = bbox([q for poly in s["polys"] for ring in poly for q in ring])   # cheap reject before the polygon test
        self.points = {}                                            # ident -> xy (navaids win over same-named fixes)
        for f in L("fixes") + L("navaids"): self.points[f["properties"]["IDENT"]] = self.xy(*f["geometry"]["coordinates"][:2])
        names = {(round(p[0], 1), round(p[1], 1)): k for k, p in self.points.items()}
        self.airports = {a["ident"]: dict(a, xy=self.xy(float(a["longitude_deg"]), float(a["latitude_deg"])))
                         for i in ids for a in json.loads((DATA / f"{i}_airports.json").read_text())}
        # airway graph: segments share exact endpoint coordinates at fixes
        self.node, self.adj, self.airways = {}, defaultdict(list), []
        for f in L("routes"):
            pr = f["properties"]; pts = [self.xy(*c) for c in f["geometry"]["coordinates"]]
            level = "U" if pr["LEVEL_"] in ("U", "B") else "L"
            self.airways.append((pr["IDENT"], level, pts))
            a, b = (tuple(round(v, 4) for v in f["geometry"]["coordinates"][i]) for i in (0, -1))
            for k, p in ((a, pts[0]), (b, pts[-1])):
                self.node.setdefault(k, dict(xy=p, name=names.get((round(p[0], 1), round(p[1], 1)), "")))
            d = length(pts)
            self.adj[a].append((b, d, pr["IDENT"], level)); self.adj[b].append((a, d, pr["IDENT"], level))

    def xy(self, lon, lat):
        """Azimuthal equidistant (NM) around the Center's centroid."""
        p1, p2, dl = math.radians(self.lat0), math.radians(lat), math.radians(lon - self.lon0)
        c = math.acos(max(-1, min(1, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl))))
        if c < 1e-12: return (0.0, 0.0)
        az = math.atan2(math.sin(dl) * math.cos(p2), math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl))
        return (R_NM * c * math.sin(az), R_NM * c * math.cos(az))

    def polys(self, g):
        """GeoJSON (Multi)Polygon -> list of polygons, each a list of xy rings."""
        parts = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        return [[[self.xy(*c[:2]) for c in ring] for ring in poly] for poly in parts]

    def true_nm(self, a, b):
        """Distance between two nearby points as flown. The projection is exact along the radius from its centre and
        stretches the other direction by c/sin c (c = angular distance from the centre): up to 2 % at the edges of the
        lower 48, which would let a 4.9 NM pair pass as 5.0."""
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2; r = math.hypot(mx, my); dx, dy = b[0] - a[0], b[1] - a[1]
        if r < 1e-9: return math.hypot(dx, dy)
        c = r / R_NM; ux, uy = mx / r, my / r
        return math.hypot(dx * ux + dy * uy, (dx * uy - dy * ux) * math.sin(c) / c)

    def in_center(self, p): return inside(p, self.boundary) if len(self.ids) == 1 else self.center_of(p) is not None

    def center_of(self, p, hint=None):
        """Which of this world's Centers owns point p (None: outside all). hint = the Center to test first."""
        for i in ([hint] if hint in self.bounds else []) + [i for i in self.ids if i != hint]:
            if inside(p, self.bounds[i]): return i
        return None

    def sua_hits(self, path, alt_ft, alt_hi=None):
        """Names of hard SUA areas a path passes through at alt_ft (or anywhere in the band alt_ft..alt_hi).
        ponytail: hard SUA is treated as always active (no schedule/NOTAM)."""
        hi = alt_ft if alt_hi is None else alt_hi; pb = bbox(path)
        return [s["name"] for s in self.sua if s["type"] in HARD_SUA and s["floor"] <= hi and alt_ft < s["ceil"] and overlap(s["bb"], pb) and any(path_hits(path, p) for p in s["polys"])]

    def free_route(self, a, b, alt_ft, margin_nm=3.0, max_iter=8):
        """Shortest path a->b that avoids hard SUA active at alt_ft (a number or a list of altitudes) ("free route"): visibility graph around the
        convex hulls (inflated by margin_nm) of the areas the current path hits, iterated until clean.
        ponytail: convex hulls are conservative for concave areas; exact polygons when the extra miles matter."""
        obstacles, path, alts = {}, [a, b], alt_ft if isinstance(alt_ft, (list, tuple)) else [alt_ft]
        for _ in range(max_iter):
            pb = bbox(path)
            hit = [s for s in self.sua if s["type"] in HARD_SUA and s["name"] not in obstacles and any(s["floor"] <= x < s["ceil"] for x in alts)
                   and overlap(s["bb"], pb) and any(path_hits(path, p) for p in s["polys"])]
            if not hit: return path, length(path)
            for s in hit:
                h = hull([q for poly in s["polys"] for q in poly[0]]); cx = sum(q[0] for q in h) / len(h); cy = sum(q[1] for q in h) / len(h)
                hh = [(q[0] + (q[0] - cx) / (d := math.dist(q, (cx, cy)) or 1) * margin_nm, q[1] + (q[1] - cy) / d * margin_nm) for q in h]
                if not (inside(a, [hh]) or inside(b, [hh])): obstacles[s["name"]] = hh
            hs = list(obstacles.values()); nodes = [a, b] + [q for h in hs for q in h]; hb = [bbox(h) for h in hs]
            def clear(p, q):
                mid, sb = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), bbox((p, q))
                return not any(overlap(bb, sb) and (inside(mid, [h]) or any(seg_cross(p, q, u, v) for u, v in zip(h, h[1:] + h[:1]))) for h, bb in zip(hs, hb))
            dist, prev, pq = {0: 0.0}, {}, [(0.0, 0)]
            while pq:
                d, i = heapq.heappop(pq)
                if i == 1 or d > dist[i]: continue
                for j in range(len(nodes)):
                    if j != i and d + (w := math.dist(nodes[i], nodes[j])) < dist.get(j, math.inf) and clear(nodes[i], nodes[j]):
                        dist[j], prev[j] = d + w, i; heapq.heappush(pq, (d + w, j))
            if 1 not in dist: return None
            idx = [1]
            while idx[-1] != 0: idx.append(prev[idx[-1]])
            path = [nodes[i] for i in reversed(idx)]
        return None

    def airway_route(self, a, b, level="U", join_nm=60):
        """Shortest airway path between two xy points; joins the graph at nodes within join_nm.
        -> (polyline, [airway idents], NM) or None."""
        def near(p): return [(math.dist(p, n["xy"]), k) for k, n in self.node.items() if math.dist(p, n["xy"]) <= join_nm]
        dist, prev, pq = {}, {}, []
        for d, k in near(a): dist[k] = d; prev[k] = None; heapq.heappush(pq, (d, k))
        goal = {k: d for d, k in near(b)}; best = (math.inf, None)
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, math.inf) or d >= best[0]: continue
            if u in goal and d + goal[u] < best[0]: best = (d + goal[u], u)
            for v, w, name, lv in self.adj[u]:
                if lv == level and d + w < dist.get(v, math.inf): dist[v], prev[v] = d + w, (u, name); heapq.heappush(pq, (d + w, v))
        if best[1] is None: return None
        keys, names, k = [], [], best[1]
        while k is not None:
            keys.append(k); step = prev[k]
            if step and (not names or names[-1] != step[1]): names.append(step[1])
            k = step[0] if step else None
        keys.reverse(); names.reverse()
        return [a] + [self.node[k]["xy"] for k in keys] + [b], names, best[0]

    def center_span(self, path):
        """(entry_point, exit_point) where a polyline is inside the Center, or None if it never is."""
        pts = []
        for p, q in zip(path, path[1:]):        # sample each leg every ~5 NM
            n = max(1, int(math.dist(p, q) / 5))
            pts += [(p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n) for i in range(n)]
        pts.append(path[-1]); ins = [p for p in pts if self.in_center(p)]
        return (ins[0], ins[-1]) if ins else None


def compare(w, pairs, cruise_ft=35000):
    """Airway route vs direct for city pairs -> list of dicts (the E1 'one brain' headroom number)."""
    out = []
    for o, d in pairs:
        a, b = w.airports[o]["xy"], w.airports[d]["xy"]
        r = w.airway_route(a, b)
        direct = [a, b]
        fr = w.free_route(a, b, cruise_ft)
        out.append(dict(orig=o, dest=d, direct_nm=round(length(direct), 1), free_nm=round(fr[1], 1) if fr else None, free_path=fr[0] if fr else [], airway_nm=round(r[2], 1) if r else None,
                        airways=r[1] if r else [], airway_path=r[0] if r else [], direct_path=direct,
                        direct_sua=w.sua_hits(direct, cruise_ft), airway_sua=w.sua_hits(r[0], cruise_ft) if r else []))
    return out

PAIRS = [("KLAS", "KSAN"), ("KPHX", "KSAN"), ("KSFO", "KSAN"), ("KLAX", "KLAS"), ("KSAN", "KSFO"), ("KLAX", "KPHX")]

def export_web(w, cmp, out):
    """Write the map + comparison as window.ENROUTE for web/enroute.html (coordinates in NM, 0.1 NM precision)."""
    R = lambda pts: [[round(p[0], 1), round(p[1], 1)] for p in pts]
    P = lambda polys: [[R(r) for r in poly] for poly in polys]
    d = dict(artcc=w.artcc, owned=list(w.ids), boundary=[r for i in w.ids for r in P([w.bounds[i]])],
             centers={k: P(v) for k, v in w.neighbours.items()},
             states={k: P(v) for k, v in w.states.items()},
             airways=[[n, lv, R(pts)] for n, lv, pts in w.airways],
             sua=[dict(name=s["name"], type=s["type"], floor=s["floor"], ceil=min(s["ceil"], 99999), polys=P(s["polys"])) for s in w.sua],
             navaids=[[k, *map(lambda v: round(v, 1), p)] for k, p in w.points.items() if len(k) == 3],
             airports=[[a["ident"], round(a["xy"][0], 1), round(a["xy"][1], 1), a["type"]] for a in w.airports.values()],
             compare=[dict(c, airway_path=R(c["airway_path"]), direct_path=R(c["direct_path"]), free_path=R(c["free_path"])) for c in cmp])
    Path(out).write_text("window.ENROUTE=" + json.dumps(d, separators=(",", ":")) + ";\n")

if __name__ == "__main__":
    import sys
    region = sys.argv[1] if len(sys.argv) > 1 else "ZLA"
    w = EnRoute(region)
    print(f"{region}: {len(w.node)} airway nodes, {len(w.airways)} segments, {len(w.sua)} SUA, {len(w.airports)} airports")
    for c in compare(w, PAIRS):
        extra = c["airway_nm"] - c["direct_nm"] if c["airway_nm"] else None
        print(f'{c["orig"]}->{c["dest"]}: direct {c["direct_nm"]} NM, SUA-free direct {c["free_nm"]} NM, airways {c["airway_nm"]} NM (+{extra:.0f}) via {"-".join(c["airways"])}; '
              f'SUA at FL350 direct={c["direct_sua"]} airway={c["airway_sua"]}')
    export_web(w, compare(w, PAIRS), Path(__file__).resolve().parent.parent / "web" / ("enroute.js" if region == "ZLA" else f"enroute_{region.lower()}.js"))
