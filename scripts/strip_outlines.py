"""Shapes for subzones that the official maps draw as single streets or parking areas (4.x, 3.12, 3.20 ...).

The band follows the listed street pieces (data/geo.json segments), with flat ends and closed gaps, so it
reads as one calm corridor with an outline and a light fill. Where the official map is georeferenced
(data/pdf/georef.json, map rendered to /tmp/pr2/<zone>.png),
and the script reports how much of the listed band that map colours too (the drawing itself stays on the list).
Writes data/strip_outlines.json {zone: rings} and prints how much of each band the official map keeps.
Run by build_geo.py after it writes data/geo.json (and on its own after that): it replaces the drawn outline
of these zones and keeps the listed band as "vstrip", which the page uses for its can/can't answers."""
import json, math, sys
from pathlib import Path
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from build_geo import xy, ll

STRIP_ZONES = ["3.12", "3.20", "3.0.7", "4.1", "4.2", "4.3", "4.5", "4.7", "4.8", "2.0.31"]
HALF = 8         # half width of a street band, metres (same as the band the answers use)
CLOSE = 9        # gaps narrower than 2 x CLOSE are closed (crossings, short breaks)
MIN_AREA = 450   # smaller leftovers are dropped
NEAR = 40        # an official corridor counts when it runs within this many metres of a listed piece


def rings_of(g):
    polys = [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))
    out = []
    for p in polys:
        if p.geom_type != "Polygon" or p.area < MIN_AREA:
            continue
        out.append([[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in p.exterior.coords)])
        # holes (the blocks between corridors) are kept as extra rings; the page fills a zone's rings even-odd
        for h in p.interiors:
            if Polygon(h).area >= MIN_AREA:
                out.append([[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in h.coords)])
    return out


def mask_polygon(z, geo):
    """The official map's own coloured corridors as a polygon: data/pdf/<zone>_network.png (traced once from the
    map), placed by data/pdf/georef.json. Street names printed inside the corridors are closed over."""
    png = ROOT / "data" / "pdf" / f"{z}_network.png"
    if z not in geo or not png.exists():
        return None
    import cv2, numpy as np
    m = (cv2.imread(str(png), 0) > 0).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    M = np.array(geo[z])
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    to_xy = lambda c: [xy(*(np.array([q[0][0], q[0][1], 1.0]) @ M)) for q in cv2.approxPolyDP(c, 1.0, True)]
    polys = []
    for i, c in enumerate(cs):
        if hier[0][i][3] != -1 or cv2.contourArea(c) < 60:
            continue
        holes = [to_xy(cs[j]) for j in range(len(cs)) if hier[0][j][3] == i and cv2.contourArea(cs[j]) > 30]
        polys.append(Polygon(to_xy(c), [h for h in holes if len(h) >= 3]).buffer(0))
    g = unary_union(polys)
    return g.buffer(1.5, join_style=1).buffer(-1.5, join_style=1) if not g.is_empty else None


def osm_inside(poly, minlen=15):
    """OSM street centrelines (data/osm/streets.json) where they run inside a polygon, as (name, [[lat, lon]...])."""
    osm = json.loads((ROOT / "data" / "osm" / "streets.json").read_text(encoding="utf-8"))
    box = poly.envelope
    out = []
    for name, rec in osm.items():
        for refs in rec["ways"].values():
            pts = [xy(*rec["nodes"][r]) for r in refs if r in rec["nodes"]]
            if len(pts) < 2:
                continue
            l = LineString(pts)
            if not l.intersects(box):
                continue
            g = l.intersection(poly)
            for part in getattr(g, "geoms", [g]):
                if part.geom_type == "LineString" and part.length >= minlen:
                    out.append((name, [list(ll(x, y)) for x, y in part.coords]))
    return out


def even_strips(lines_ll, band, prune=50, half=8):
    """Even street strips from the OSM pieces inside the official map's corridors.
    Dead ends shorter than `prune` metres (yard driveways) are dropped; each piece between crossings is
    "listed" when at least half of it lies in the listed band. Returns (all, listed, unlisted, on_lines, off_lines)."""
    from shapely.ops import linemerge
    from shapely.geometry import MultiLineString
    noded = unary_union([LineString([xy(*c) for c in p]) for _, p in lines_ll if len(p) > 1])
    key = lambda c: (round(c[0] / 3), round(c[1] / 3))

    def chains(es):
        m = linemerge(MultiLineString(es)) if es else None
        return [g for g in getattr(m, "geoms", [m]) if g is not None and g.length > 0.5] if m is not None else []
    pieces = chains([g for g in getattr(noded, "geoms", [noded]) if g.length > 0.5])
    # drop dead-end chains (yard driveways, stubs at the map's edge); a chain is measured between crossings
    for _ in range(4):
        deg = {}
        for e in pieces:
            for c in (e.coords[0], e.coords[-1]):
                deg[key(c)] = deg.get(key(c), 0) + 1
        keep = [e for e in pieces if not (e.length < prune and (deg[key(e.coords[0])] == 1 or deg[key(e.coords[-1])] == 1))]
        if len(keep) == len(pieces):
            break
        pieces = chains(keep)
    near = band.buffer(3)
    on = [g for g in pieces if g.intersection(near).length >= 0.5 * g.length]
    off = [g for g in pieces if g.intersection(near).length < 0.5 * g.length]
    smooth = lambda g: g.buffer(9, join_style=1).buffer(-9, join_style=1).buffer(-2, join_style=1).buffer(2, join_style=1)
    strip = lambda ls: unary_union([l.buffer(half, cap_style=2, join_style=1) for l in ls]) if ls else Polygon()
    allg = smooth(strip(pieces))
    ong = smooth(strip(on)).intersection(allg) if on else Polygon()
    offg = allg.difference(ong.buffer(0.3)) if on else allg
    offg = offg.buffer(-0.6).buffer(0.6)
    return allg, ong, offg, on, off


def pdf_area(z, geo):
    png = Path(f"/tmp/pr2/{z}.png")
    if z not in geo or not png.exists():
        return None
    import cv2, numpy as np
    from pdf_outlines import masks
    im = cv2.imread(str(png))
    m = masks(im)["4" if z.startswith("4") else z[0]]
    if z.startswith("3"):   # street zones of group 3 are painted a paler green than the area zones (3.12)
        hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV); H, S, V = [hsv[..., i].astype(int) for i in range(3)]
        pale = ((H >= 46) & (H <= 64) & (S >= 45) & (S <= 120) & (V > 180)).astype(np.uint8) * 255
        pale[:, :790] = 0; pale[:60] = 0; pale[1810:] = 0; pale[:, 2560:] = 0
        m = cv2.bitwise_or(m, pale)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    M = np.array(geo[z])
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    to_xy = lambda c: [xy(*(np.array([p[0][0], p[0][1], 1.0]) @ M)) for p in c]
    polys = []
    for i, c in enumerate(cs):
        if hier[0][i][3] != -1 or cv2.contourArea(c) < 40 or len(c) < 3:
            continue   # holes are handled with their outer ring
        holes = [to_xy(cs[j]) for j in range(len(cs)) if hier[0][j][3] == i and len(cs[j]) >= 3]
        polys.append(Polygon(to_xy(c), holes).buffer(0))
    return unary_union(polys)


def main():
    G = json.loads((ROOT / "data" / "geo.json").read_text(encoding="utf-8"))
    geo = json.loads((ROOT / "data" / "pdf" / "georef.json").read_text())
    out, rep, pdfonly = {}, {}, {}
    stripon, stripoff, striplines = {}, {}, {}
    stripdraw = {}

    sp = ROOT / "data" / "pdf_strips.json"
    OFFICIAL = {k: v for k, v in json.loads(sp.read_text(encoding="utf-8")).items() if not k.startswith("_")} if sp.exists() else {}
    for z in STRIP_ZONES:
        lines = [LineString([xy(*c) for c in s["p"]]) for s in G["segments"] if s["z"] == z and len(s["p"]) > 1]
        if not lines:
            continue
        band = unary_union([l.buffer(HALF, cap_style=1, join_style=1) for l in lines])
        band = band.buffer(CLOSE, join_style=1).buffer(-CLOSE, join_style=1)
        pdf = pdf_area(z, geo)
        shape = band
        if pdf is not None and not pdf.is_empty:
            # the official map's own corridors, where they run along a listed piece of this subzone
            near = unary_union(lines).buffer(NEAR)
            cut = pdf.intersection(near)
            kept = band.intersection(cut.buffer(6)).area / band.area if band.area else 0
            rep[z] = f"official map covers {kept:.0%} of the listed band"
            # the drawing stays on the listed band, and of it only what the official map colours too:
            # a listed street the map leaves white (3.12 Ideja, the far end of Kraljice Drage) is not drawn,
            # and the page answers "можно" there with a note to check the signs (as for the 4.2 yard drives)
            if z not in OFFICIAL:
                pz = pdf.buffer(25)   # the georeference of these small maps can be ~20 m off
                # street names printed on the map break the colour: close gaps under 60 m along each street
                def cover(l):
                    c = l.intersection(pz)
                    c = l.intersection(c.buffer(30)) if not c.is_empty else c
                    from shapely.ops import linemerge as _lm
                    try: c = _lm(c) if c.geom_type == "MultiLineString" else c
                    except Exception: pass
                    return [g for g in getattr(c, "geoms", [c]) if g.geom_type == "LineString" and g.length >= 40]
                on_map = [g for l in lines for g in cover(l)]
                if on_map:
                    shape = unary_union([l.buffer(HALF, cap_style=1, join_style=1) for l in on_map]).buffer(CLOSE, join_style=1).buffer(-CLOSE, join_style=1)
                    stripdraw[z] = [[[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in g.simplify(1.5).coords)] for g in on_map]
                    rep[z] += f"; drawn where the map colours it: {sum(g.length for g in on_map):.0f} of {sum(l.length for l in lines):.0f} m"
        else:
            rep[z] = "no georeferenced official map: listed band only"
        # where the official map's own corridors were traced (data/pdf_strips.json), draw like the map:
        # its corridors plus the listed pieces; the corridors the list doesn't name are kept apart ("pdfonly"),
        # where the page draws a dashed edge and answers "check the signs"
        if z in OFFICIAL:
            # even strips along the official corridors only: no yard tails, one edge style per piece between crossings
            offp = mask_polygon(z, geo) or unary_union([Polygon([xy(*c) for c in o["outer"]], [[xy(*c) for c in h] for h in o["holes"]]).buffer(0) for o in OFFICIAL[z]])
            # the answers keep the shape they were checked with (the official corridors, lightly smoothed)
            ansg = offp.buffer(5, join_style=1).buffer(-5, join_style=1).buffer(-3, join_style=1).buffer(3, join_style=1).simplify(2.0)
            # even bands of one width along the street centrelines inside the official corridors; two carriageways
            # of one boulevard close into one band
            allg0, _, _, on, off = even_strips(osm_inside(offp.buffer(10)), band, half=9)
            ev = lambda g: g.buffer(18, join_style=1).buffer(-18, join_style=1).simplify(3.0, preserve_topology=True).buffer(0)
            allg = ev(allg0)
            ong = ev(unary_union([l.buffer(9, cap_style=2, join_style=1) for l in on])).intersection(allg) if on else Polygon()
            ong = unary_union([g for g in getattr(ong, "geoms", [ong]) if g.geom_type == "Polygon" and g.area > 400]) if on else ong
            # listed pieces that the official map colours too, but whose corridor the traced network missed
            # (4.3: Narodnih heroja 45-63A, Milutina Milankovića 17-29): list and map agree, so they are drawn
            if pdf is not None and not pdf.is_empty:
                agree = [l for l in lines if l.difference(allg.buffer(4)).length >= 30 and l.intersection(pdf.buffer(8)).length >= .5 * l.length]
                if agree:
                    extra = ev(unary_union([l.buffer(9, cap_style=2, join_style=1) for l in agree]).intersection(pdf.buffer(8)))
                    extra = unary_union([g for g in getattr(extra, "geoms", [extra]) if g.geom_type == "Polygon" and g.area > 300])
                    if not extra.is_empty:
                        allg = allg.union(extra).buffer(0); ong = ong.union(extra).buffer(0)
                        on = list(on) + [l.intersection(extra.buffer(2)) for l in agree]
                        on = [g for x in on for g in getattr(x, "geoms", [x]) if g.geom_type == "LineString"]
                        rep[z] = rep.get(z, "") + f"; {round(extra.area)} m2 of listed and coloured corridor added"
            offg = allg.difference(ong.buffer(0.3)).buffer(-0.6).buffer(0.6)
            shape = allg
            only = ansg.difference(band.buffer(2))
            pdfonly[z] = rings_of(only.buffer(-0.5).buffer(0.5))
            stripon[z], stripoff[z] = rings_of(ong), rings_of(offg)
            sl = lambda ls: [[[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in l.simplify(1.5).coords)] for l in ls]
            # the solid "free" line: listed pieces only, without the short turning lanes and ramps at crossings
            from shapely.geometry import Point
            straight = lambda l: Point(l.coords[0]).distance(Point(l.coords[-1])) >= 0.85 * l.length
            striplines[z] = {"on": sl([l for l in on if l.length >= 35 and (l.length >= 90 or straight(l))]), "off": sl(off)}
            tails = band.difference(allg.buffer(4)).area
            rep[z] += (f"; drawn like the official map: {len(on)} listed pieces, {len(off)} not in the list, "
                       f"{only.area / allg.area:.0%} of the drawing answers 'check the signs', {tails:.0f} m2 of listed band not drawn")
        shape = shape.simplify(1.2)
        out[z] = rings_of(shape)
        rep[z] += f", {len(out[z])} parts"
    (ROOT / "data" / "strip_outlines.json").write_text(json.dumps(out), encoding="utf-8")
    # geo.json: the drawn shape replaces the outline; the listed band stays as "vstrip" for the can/can't answers,
    # so a nicer drawing never changes what the site says
    V = G.get("vstrip") or {z: G["outlines"][z] for z in G.get("strip", []) if z in G["outlines"]}
    G["vstrip"] = V
    G["pdfonly"] = {z: r for z, r in pdfonly.items() if r}
    G["stripon"], G["stripoff"], G["striplines"] = stripon, stripoff, striplines
    G["stripdraw"] = stripdraw
    for z, rings in out.items():
        if rings and z in V:
            G["outlines"][z] = rings
    (ROOT / "data" / "geo.json").write_text(json.dumps(G, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for z, r in rep.items():
        print(z, r)


if __name__ == "__main__":
    main()
