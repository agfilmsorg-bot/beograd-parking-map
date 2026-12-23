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


def pdf_area(z, geo):
    png = Path(f"/tmp/pr2/{z}.png")
    if z not in geo or not png.exists():
        return None
    import cv2, numpy as np
    from pdf_outlines import masks
    im = cv2.imread(str(png))
    m = masks(im)["4" if z.startswith("4") else z[0]]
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
            # the drawing stays on the listed band: an official corridor that the list doesn't name for this
            # subzone would look like "можно" where the site answers "нельзя"; the share is only reported
        else:
            rep[z] = "no georeferenced official map: listed band only"
        # where the official map's own corridors were traced (data/pdf_strips.json), draw like the map:
        # its corridors plus the listed pieces; the corridors the list doesn't name are kept apart ("pdfonly"),
        # where the page draws a dashed edge and answers "check the signs"
        if z in OFFICIAL:
            off = unary_union([Polygon([xy(*c) for c in o["outer"]], [[xy(*c) for c in h] for h in o["holes"]]).buffer(0) for o in OFFICIAL[z]])
            shape = unary_union([off, band]).buffer(6, join_style=1).buffer(-6, join_style=1)
            only = off.difference(band.buffer(2))
            pdfonly[z] = rings_of(only.buffer(-0.5).buffer(0.5))
            rep[z] += f"; drawn like the official map, {only.area / off.area:.0%} of its corridors not in the list"
        shape = shape.simplify(1.2)
        out[z] = rings_of(shape)
        rep[z] += f", {len(out[z])} parts"
    (ROOT / "data" / "strip_outlines.json").write_text(json.dumps(out), encoding="utf-8")
    # geo.json: the drawn shape replaces the outline; the listed band stays as "vstrip" for the can/can't answers,
    # so a nicer drawing never changes what the site says
    V = G.get("vstrip") or {z: G["outlines"][z] for z in G.get("strip", []) if z in G["outlines"]}
    G["vstrip"] = V
    G["pdfonly"] = {z: r for z, r in pdfonly.items() if r}
    for z, rings in out.items():
        if rings and z in V:
            G["outlines"][z] = rings
    (ROOT / "data" / "geo.json").write_text(json.dumps(G, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for z, r in rep.items():
        print(z, r)


if __name__ == "__main__":
    main()
