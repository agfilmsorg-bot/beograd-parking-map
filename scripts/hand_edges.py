"""Apply data/hand/edges.json to data/geo.json: replace single border stretches by hand (see the file's note)."""
import json, math, pathlib, sys
R = pathlib.Path(__file__).resolve().parent.parent
LAT0, LON0 = 44.81, 20.46
ML = 111320.0
MO = ML * math.cos(math.radians(LAT0))
def d(p, q): return math.hypot((p[1] - q[1]) * MO, (p[0] - q[0]) * ML)
def plen(ps): return sum(d(ps[i], ps[i + 1]) for i in range(len(ps) - 1))

def apply(rings, a, b, pts):
    for ri, ring in enumerate(rings):
        closed = ring[0] == ring[-1]
        rr = ring[:-1] if closed else ring[:]
        ia = min(range(len(rr)), key=lambda i: d(rr[i], a)); ib = min(range(len(rr)), key=lambda i: d(rr[i], b))
        if d(rr[ia], a) > 25 or d(rr[ib], b) > 25 or ia == ib:
            continue
        n = len(rr); R0 = rr[ia:] + rr[:ia]; jb = (ib - ia) % n
        fwd, back = R0[:jb + 1], R0[jb:] + [R0[0]]
        if plen(fwd) <= plen(back):
            new = [R0[0]] + [list(p) for p in pts] + R0[jb:]
        else:
            new = R0[:jb + 1] + [list(p) for p in reversed(pts)]
        rings[ri] = new + [new[0]]
        return round(d(rr[ia], a)), round(d(rr[ib], b)), round(min(plen(fwd), plen(back))), round(plen([rr[ia]] + pts + [rr[ib]]))
    return None

def osm_pts(name, a, b):
    """The OSM street line between the points nearest a and b (ways merged), from a to b."""
    from shapely.geometry import LineString, Point
    from shapely.ops import linemerge, substring
    O = json.loads((R / "data" / "osm" / "streets.json").read_text(encoding="utf-8"))
    rec = O[name]
    XY = lambda la, lo: ((lo - LON0) * MO, (la - LAT0) * ML)
    lines = [LineString([XY(*rec["nodes"][r]) for r in refs if r in rec["nodes"]]) for refs in rec["ways"].values() if len(refs) > 1]
    m = linemerge(lines); cands = list(getattr(m, "geoms", [m]))
    A, B = Point(XY(*a)), Point(XY(*b))
    L = min(cands, key=lambda l: l.distance(A) + l.distance(B))
    ta, tb = L.project(A), L.project(B)
    seg = substring(L, min(ta, tb), max(ta, tb))
    cs = list(seg.coords)
    if ta > tb: cs = cs[::-1]
    out = [[round(LAT0 + y / ML, 6), round(LON0 + x / MO, 6)] for x, y in cs]
    print(f"  osm {name}: {len(out)} points, {round(seg.length)} m, ends {round(L.distance(A))}/{round(L.distance(B))} m off")
    return out

def main():
    gp = R / "data" / "geo.json"; G = json.loads(gp.read_text(encoding="utf-8"))
    H = json.loads((R / "data" / "hand" / "edges.json").read_text(encoding="utf-8"))
    for e in H["edges"]:
        for k in e["keys"]:
            key = "outlines_draw" if k == "draw" else "outlines"
            if key == "outlines_draw" and e["z"] not in G[key]:
                G[key][e["z"]] = json.loads(json.dumps(G["outlines"][e["z"]]))
            pts = e["pts"] if "osm" not in e else osm_pts(e["osm"], e.get("from", e["a"]), e.get("to", e["b"]))
            res = apply(G[key][e["z"]], e["a"], e["b"], pts)
            if res is None:
                sys.exit(f"hand edge did not apply: {e['z']} {k} {e['why']}")
            print(f"  hand edge {e['z']} {k}: snap {res[0]}/{res[1]} m, {res[2]} m replaced by {res[3]} m")
    for z, ls in H.get("spurs_add", {}).items():
        G.setdefault("spurs", {}).setdefault(z, []).extend(x["line"] for x in ls)
        print(f"  hand spur {z}: {len(ls)} line(s)")
    for z, v in H.get("stripdraw", {}).items():
        G.setdefault("stripdraw", {})[z] = v["lines"]
    gp.write_text(json.dumps(G, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

if __name__ == "__main__":
    main()
