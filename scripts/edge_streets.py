"""Border pieces of a subzone that run along one of its own listed streets (data/geo.json "edgeok").

The page draws a subzone's border solid where a listed street of that subzone runs along it and dashed
elsewhere ("нельзя"). It finds that street by distance (20 m), which misses wide boulevards and outlines
traced from the official maps a little off the centreline. Here the street along each border point is found
by name: the nearest OSM street that runs parallel within 35 m; when that same street is listed for this
subzone close by (70 m, and no other subzone's listing of it is closer), the border point counts as listed.
Consecutive points become polylines, which the page adds to its listed pieces when it builds the border."""
import json, math, sys
from pathlib import Path
from shapely.geometry import LineString, Point
from shapely.strtree import STRtree
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_geo import xy, ll
ROOT = Path(__file__).resolve().parent.parent

def main():
    gp = ROOT / "data" / "geo.json"
    G = json.loads(gp.read_text(encoding="utf-8"))
    osm = json.loads((ROOT / "data" / "osm" / "streets.json").read_text(encoding="utf-8"))
    pieces, names = [], []
    for nm, rec in osm.items():
        for refs in rec["ways"].values():
            pts = [xy(*rec["nodes"][r]) for r in refs if r in rec["nodes"]]
            for i in range(1, len(pts)):
                if pts[i] != pts[i - 1]:
                    pieces.append(LineString([pts[i - 1], pts[i]])); names.append(nm)
    tree = STRtree(pieces)
    segs = [(s, LineString([xy(*c) for c in s["p"]])) for s in G["segments"]]
    # a listed piece's OSM name(s): the street it was cut from (renamed streets keep the list's name in "c")
    by_name = {}
    for s, L in segs:
        nms = {s["c"]}
        for j in tree.query(L.buffer(2)):
            if pieces[j].within(L.buffer(2)) or L.buffer(2).intersection(pieces[j]).length > 5:
                nms.add(names[j])
        for nm in nms:
            by_name.setdefault(nm, []).append((s, L))
    strip = set(G.get("strip", []))
    _pp = ROOT / "data" / "pdf_outlines.json"
    pdf_out = set(json.loads(_pp.read_text(encoding="utf-8"))) if _pp.exists() else set()   # outline is the map's own colour
    own_segs = {}
    for s, L in segs:
        own_segs.setdefault(s["z"], []).append((s, L))
    import check_pdf as C
    samp = {}
    def sampler(z):
        if z not in samp:
            samp[z] = C.sampler(z) if z in C.geo and Path(f"/tmp/pr2/{z}.png").exists() else None
        return samp[z]
    out = []
    for key in ("outlines", "outlines_draw"):
        for z, rings in (G.get(key) or {}).items():
            if z in strip:
                continue
            for ring in rings:
                P = [xy(*c) for c in ring]
                dense = []
                for i in range(1, len(P)):
                    (x0, y0), (x1, y1) = P[i - 1], P[i]
                    n = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / 6))
                    for k in range(n):
                        dense.append((x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, x1 - x0, y1 - y0))
                flags = []
                for x, y, dx, dy in dense:
                    p = Point(x, y); L0 = math.hypot(dx, dy) or 1
                    best = None
                    for j in tree.query(p.buffer(35)):
                        g = pieces[j]; d = g.distance(p)
                        if d > 35: continue
                        (ax, ay), (bx, by) = g.coords
                        ex, ey = bx - ax, by - ay; Le = math.hypot(ex, ey) or 1
                        if abs((ex * dx + ey * dy) / (Le * L0)) < .8: continue
                        if best is None or d < best[0]: best = (d, names[j])
                    ok = False
                    if best:
                        cand = by_name.get(best[1], [])
                        own = min((L.distance(p) for s, L in cand if s["z"] == z), default=1e9)
                        oth = min((L.distance(p) for s, L in cand if s["z"] != z), default=1e9)
                        ok = own <= 70 and own < oth
                    if not ok and best:
                        # third way: the street along the border is listed only for this subzone (any house numbers)
                        # and the official map colours the border there (3.13 Bulevar Crvene Armije, listed 1-11Đ)
                        zs = {s2["z"] for s2, L in by_name.get(best[1], [])}
                        f = sampler(z)
                        ok = zs == {z} and (z in pdf_out or (f is not None and f(*ll(x, y)) > .3))
                    if not ok:
                        # second way: a listed piece of this subzone runs parallel within 40 m, no other subzone's
                        # listed piece is as close, and the official map colours that piece as the subzone
                        ob = None
                        for s2, L in own_segs.get(z, []):
                            d = L.distance(p)
                            if d > 40: continue
                            t = L.project(p); a2 = L.interpolate(max(0, t - 5)); b2 = L.interpolate(min(L.length, t + 5))
                            ex, ey = b2.x - a2.x, b2.y - a2.y; Le = math.hypot(ex, ey) or 1
                            if abs((ex * dx + ey * dy) / (Le * L0)) < .8: continue
                            if ob is None or d < ob[0]: ob = (d, L.interpolate(t))
                        if ob:
                            other = min((L.distance(p) for z2, lst in own_segs.items() if z2 != z for s2, L in lst if L.distance(p) < ob[0] + 10), default=1e9)
                            f = sampler(z)
                            ok = other >= ob[0] + 10 and (f is None or f(*ll(ob[1].x, ob[1].y)) > .3)
                    flags.append(ok)
                # runs of listed points; drop runs shorter than 12 m
                run = []
                def flush():
                    if len(run) >= 3:
                        out.append({"z": z, "p": [[round(a, 6), round(b, 6)] for a, b in (ll(px, py) for px, py in run)]})
                for f, (x, y, _, _) in zip(flags, dense):
                    if f: run.append((x, y))
                    else: flush(); run = []
                flush()
    G["edgeok"] = out
    gp.write_text(json.dumps(G, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("edge pieces along own listed streets:", len(out))

if __name__ == "__main__":
    main()
