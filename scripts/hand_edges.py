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
    # listed street parts beyond the official map's outline, reviewed one by one (edges.json listed_review):
    # draw -> a listed segment (answers) and a street line (drawing); unclear -> "check the signs"; beyond -> nothing
    from shapely.geometry import LineString as _LS
    XY = lambda la, lo: ((lo - LON0) * MO, (la - LAT0) * ML)
    RV = H.get("listed_review", {}).get("parts", [])
    G["listonly"] = [{"z": x["z"], "s": x["s"], "c": x["c"], "p": x["p"]} for x in RV if x["verdict"] == "unclear"]
    # street lines inside a filled zone where list and map disagree: "check the signs" for the holders concerned
    G["signsin"] = [{"z": x["z"], "inz": x.get("inz", []), "kind": x["kind"], "s": x["s"], "c": x["c"], "p": x["p"]} for x in H.get("signs_in", [])]
    drawn = {}
    for x in RV:
        if x["verdict"] != "draw":
            continue
        G["segments"].append({"z": x["z"], "s": x["s"], "c": x["c"], "e": x.get("e"), "p": x["p"]})
        L = _LS([XY(*q) for q in x["p"]])
        # one street line where a divided street has two carriageways close together
        if any(L.hausdorff_distance(o) < 30 for o in drawn.get(x["z"], [])):
            continue
        # drawn only as an arm of the zone: long enough, attached to its outline, not a loop (else answers only, like yard drives)
        from shapely.geometry import Polygon as _PG, Point as _PT
        from shapely.ops import unary_union as _UU
        rings = (G.get("outlines_draw") or {}).get(x["z"]) or G["outlines"].get(x["z"]) or []
        O = _UU([_PG([XY(*q) for q in r]).buffer(0) for r in rings]) if rings else None
        a0, a1 = _PT(L.coords[0]), _PT(L.coords[-1])
        if L.length < 60 or a0.distance(a1) < 15 or O is None or min(O.exterior.distance(a0) if O.geom_type == "Polygon" else O.boundary.distance(a0), O.boundary.distance(a1)) > 30:
            continue
        drawn.setdefault(x["z"], []).append(L)
        # no break between the zone and the line: an end within 45 m of the outline is joined to it
        line = [list(q) for q in x["p"]]
        B_ = O.boundary
        for end in (0, -1):
            P0 = _PT(XY(*line[end])); dd = B_.distance(P0)
            if 2 < dd <= 45:
                q = B_.interpolate(B_.project(P0))
                qq = [round(LAT0 + q.y / ML, 6), round(LON0 + q.x / MO, 6)]
                if end == 0: line.insert(0, qq)
                else: line.append(qq)
        G.setdefault("spurs", {}).setdefault(x["z"], []).append(line)
    print(f"  listed review: {sum(1 for x in RV if x['verdict']=='draw')} parts drawn ({sum(len(v) for v in drawn.values())} lines), {len(G['listonly'])} check-the-signs, {sum(1 for x in RV if x['verdict']=='beyond')} beyond the list")
    for z, ls in H.get("spurs_add", {}).items():
        G.setdefault("spurs", {}).setdefault(z, []).extend(x["line"] for x in ls)
        print(f"  hand spur {z}: {len(ls)} line(s)")
    for z, v in H.get("stripdraw", {}).items():
        G.setdefault("stripdraw", {})[z] = v["lines"]
    gp.write_text(json.dumps(G, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

if __name__ == "__main__":
    main()
