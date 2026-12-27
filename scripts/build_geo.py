#!/usr/bin/env python3
"""Turn the official street list (data/zones.json) into map geometry.

For every street entry of every subzone:
  - find the street in OpenStreetMap (data/osm/streets.json) by name,
  - keep only the part of Belgrade where that subzone lies,
  - if the entry lists house numbers, cut the street between the first and
    last matching address (data/osm/addresses.json),
  - write the street pieces per subzone to data/geo.json.

Needs: shapely (pip install shapely).
OSM data © OpenStreetMap contributors, ODbL.
"""
import json, math, re, sys, unicodedata
from pathlib import Path
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.ops import linemerge, unary_union, substring

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
LAT0, LON0 = 44.81, 20.46
ML = 111320.0
MO = ML * math.cos(math.radians(LAT0))


def xy(la, lo):
    return ((lo - LON0) * MO, (la - LAT0) * ML)


def ll(x, y):
    return (LAT0 + y / ML, LON0 + x / MO)


C2L = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "dj", "е": "e", "ж": "z", "з": "z", "и": "i",
       "ј": "j", "к": "k", "л": "l", "љ": "lj", "м": "m", "н": "n", "њ": "nj", "о": "o", "п": "p", "р": "r",
       "с": "s", "т": "t", "ћ": "c", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "c", "џ": "dz", "ш": "s"}


def fold(s):
    s = s.lower()
    s = "".join(C2L.get(ch, ch) for ch in s)
    s = s.replace("dž", "dz").replace("č", "c").replace("ć", "c").replace("š", "s").replace("ž", "z").replace("đ", "dj")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("dj", "d")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    return s


# streets the official list still calls by an older name; the new name is OpenStreetMap's, confirmed by its old_name tag
RENAMED_RAW = {
    ("Savska", False): "Bulevar kralja Aleksandra I Karađorđevića",
    ("Bulevar Kr. A. I Karađorđevića", False): "Bulevar kralja Aleksandra I Karađorđevića",
    ("Hvarska", False): "Miroslava Radojčića",
    ("Železnička", False): "Taškentska",   # renamed; the official 3.12 map still says Železnička
    ("Riječka", False): "Kneginje Julije",
    ("Stanka Vraza", False): "Milana Vukosa",
    ("Igmanska", False): "Jovana Ćirilova",
    ("Šibenička", False): "Majora Ive Fregla",
    ("Cara Nikolaja Drugog", False): "Cara Nikolaja II",
    ("Braće Krsmanovića", False): "Braće Krsmanović",
    ("Štrosmajerova", True): "Kneza Pavla Karađorđevića",
    ("Štrosmajerova", False): "Kneza Pavla Karađorđevića",
    ("Petra Zrinjskog", True): "Princeze Olivere",
    ("Petra Zrinjskog", False): "Princeze Olivere",
}


def loose(s):
    return fold(s).replace("dz", "d").replace("j", "")


# single list rows whose houses now carry another street's name
ENTRY_ALIAS = {"TADEUŠA KOŠĆUŠKA (26-42A)": "Pjarona de Mondezira"}
# a renamed street whose new OSM name also covers other streets: keep only the stretch the official map colours
CLIP_BOX = {"ŽELEZNIČKA": (44.8104, 20.4498, 44.8124, 20.4540)}   # old Železnička = Taškentska from Hercegovačka to Karađorđeva
RENAMED = {(fold(k), z): v for (k, z), v in RENAMED_RAW.items()}


CYR_ORDER = "абвгдђежзијклљмнњопрстћуфхцчџш"
LAT_LETTER = {"a": "а", "b": "б", "v": "в", "g": "г", "d": "д", "đ": "ђ", "e": "е", "ž": "ж", "z": "з", "i": "и",
              "j": "ј", "k": "к", "l": "л", "m": "м", "n": "н", "o": "о", "p": "п", "r": "р", "s": "с", "t": "т",
              "ć": "ћ", "u": "у", "f": "ф", "h": "х", "č": "ч", "š": "ш"}


def parse_hn(s):
    m = re.match(r"^\s*(\d+)\s*([^\d\s/,;\-]?)", s.lower())
    if not m:
        return None
    ch = m.group(2)
    li = 0
    if ch:
        if ch == "c":
            li = 3
        else:
            cy = LAT_LETTER.get(ch, ch)
            li = CYR_ORDER.index(cy) + 1 if cy in CYR_ORDER else 0
    return int(m.group(1)), li


def exact(e, h):
    n, l = h
    return any((r[0] == n and r[1] > 0 and l >= r[1]) or (r[2] is not None and r[2] == n and r[3] > 0 and l <= r[3]) for r in e.get("ranges") or [])


def owner(st, h):
    """Entries of a street that hold house h; an entry naming h with its letter wins."""
    m = [e for e in st["entries"] if e.get("ranges") and any(in_range(r, h) for r in e["ranges"])]
    x = [e for e in m if exact(e, h)]
    return x or m


def in_range(r, h):
    a, al, b, bl = r
    n, l = h
    if b is None:
        return n == a and (al == 0 or l == al)
    if a % 2 == b % 2 and n % 2 != a % 2:
        return False
    lo = n >= a if al == 0 else (n > a or (n == a and l >= al))
    hi = n <= b if bl == 0 else (n < b or (n == b and l <= bl))
    return lo and hi


# Where each group of subzones lies (lat0, lon0, lat1, lon1)
BOX_OLD = (44.765, 20.433, 44.840, 20.520)
BOX_NB = (44.783, 20.378, 44.836, 20.440)
BOX_ZEMUN = (44.828, 20.390, 44.860, 20.425)
NB_ZONES = {"3.13", "3.14", "3.15", "3.17", "4.1", "4.2", "4.3", "4.5"}
ZEMUN_ZONES = {"3.18", "3.19", "3.20"}


def box_for(zone, zemun):
    if zemun or zone in ZEMUN_ZONES:
        return BOX_ZEMUN
    if zone in NB_ZONES:
        return BOX_NB
    return BOX_OLD


def inside(box, la, lo):
    return box[0] <= la <= box[2] and box[1] <= lo <= box[3]


def main():
    zones = json.loads((ROOT / "data" / "zones.json").read_text(encoding="utf-8"))
    osm = json.loads((ROOT / "data" / "osm" / "streets.json").read_text(encoding="utf-8"))
    adr = json.loads((ROOT / "data" / "osm" / "addresses.json").read_text(encoding="utf-8"))
    bp = ROOT / "data" / "osm" / "blocks.json"
    blocks = {}
    if bp.exists():
        for nm, pts in json.loads(bp.read_text(encoding="utf-8")).items():
            key = fold(nm).replace("blok", "").replace(" ", "")
            blocks[key] = Polygon([xy(*p) for p in pts]).buffer(0)

    by_fold, by_loose, by_tight = {}, {}, {}
    for name in osm:
        by_fold.setdefault(fold(name), []).append(name)
        by_loose.setdefault(loose(name), []).append(name)
        by_tight.setdefault(loose(name).replace(" ", ""), []).append(name)
    adr_fold = {}
    for name, items in adr.items():
        adr_fold.setdefault(fold(name), []).extend(items)
        adr_fold.setdefault(loose(name).replace(" ", ""), []).extend(items)

    # every named street as a line, to find where other streets cross a listed one
    from shapely.strtree import STRtree
    ALL_N, ALL_L = [], []
    for name, rec in osm.items():
        for refs in rec["ways"].values():
            pts = [xy(*rec["nodes"][r]) for r in refs if r in rec["nodes"]]
            if len(pts) > 1:
                ALL_N.append(name); ALL_L.append(LineString(pts))
    ALL_T = STRtree(ALL_L)
    def crossings(part, own):
        out = []
        for i in ALL_T.query(part.buffer(2)):
            if ALL_N[int(i)] in own:
                continue
            x = part.intersection(ALL_L[int(i)].buffer(1.5))
            if x.is_empty:
                continue
            for g in (x.geoms if hasattr(x, "geoms") else [x]):
                if g.length < 40:  # a crossing, not a street running alongside
                    out.append(part.project(g.centroid))
        return sorted(out)

    # 1) collect candidate ways per entry
    cand = []  # (zone, street, entry, [LineString...])
    for st in zones["streets"]:
        zemun = st["lat"].endswith("(Zemun)")
        base = re.sub(r"\s*\(.*\)$", "", st["lat"])
        base = RENAMED.get((fold(base), zemun), base)
        names = by_fold.get(fold(base)) or by_loose.get(loose(base)) or by_tight.get(loose(base).replace(" ", "")) or []
        for e in st["entries"]:
            box = box_for(e["zone"], zemun)
            lines = []
            nms = names
            if e["raw"] in ENTRY_ALIAS:
                al = ENTRY_ALIAS[e["raw"]]
                nms = by_fold.get(fold(al)) or by_loose.get(loose(al)) or []
            for nm in nms:
                rec = osm[nm]
                for wid, refs in rec["ways"].items():
                    pts = [rec["nodes"][r] for r in refs if r in rec["nodes"]]
                    if len(pts) < 2:
                        continue
                    mid = pts[len(pts) // 2]
                    if not inside(box, mid[0], mid[1]):
                        continue
                    if e["raw"] in CLIP_BOX and not inside(CLIP_BOX[e["raw"]], mid[0], mid[1]):
                        continue
                    lines.append((wid, LineString([xy(*p) for p in pts])))
            cand.append((e["zone"], st, e, lines))

    # 2) per zone: drop far-away clusters (same street name elsewhere in town)
    zone_pts = {}
    for z, st, e, lines in cand:
        for _, ln in lines:
            c = ln.centroid
            zone_pts.setdefault(z, []).append((c.x, c.y))
    med = {}
    for z, pts in zone_pts.items():
        xs = sorted(p[0] for p in pts); ys = sorted(p[1] for p in pts)
        med[z] = (xs[len(xs) // 2], ys[len(ys) // 2])

    segs, report, raw = [], {}, []
    for z, st, e, lines in cand:
        rep = report.setdefault(z, {"entries": 0, "drawn": 0, "missing": []})
        rep["entries"] += 1
        mz = med.get(z)
        lines = [ln for _, ln in lines if mz and Point(mz).distance(ln.centroid) < 2600]
        if not lines:
            rep["missing"].append(e["raw"] + " (no street in OSM)")
            continue
        u = unary_union(lines)
        merged = linemerge(u) if u.geom_type == "MultiLineString" else u
        parts = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
        if e.get("all"):
            pieces = parts
        elif e.get("ranges"):
            base = re.sub(r"\s*\(.*\)$", "", st["lat"])
            base = RENAMED.get((fold(base), st["lat"].endswith("(Zemun)")), base)
            base = ENTRY_ALIAS.get(e["raw"], base)
            pts = []
            for hn, la, lo in adr_fold.get(fold(base)) or adr_fold.get(loose(base).replace(" ", ""), []):
                h = parse_hn(hn)
                if h and any(o is e for o in owner(st, h)):
                    pts.append(Point(*xy(la, lo)))
            approx = False
            if not pts:
                # OSM has no house points on that side: use the other side's numbers along the same stretch
                for hn, la, lo in adr_fold.get(fold(base)) or adr_fold.get(loose(base).replace(" ", ""), []):
                    h = parse_hn(hn)
                    if h and any(r[0] - 1 <= h[0] <= (r[2] if r[2] is not None else r[0]) + 1 for r in e["ranges"]):
                        pts.append(Point(*xy(la, lo)))
                approx = bool(pts)
            # house numbers of the same street that belong to another entry (another zone)
            others = []
            for e2 in st["entries"]:
                if e2 is e or not e2.get("ranges") or e2["zone"] == e["zone"]:
                    continue
                for hn, la, lo in adr_fold.get(fold(base)) or adr_fold.get(loose(base).replace(" ", ""), []):
                    h = parse_hn(hn)
                    if h and not any(o is e for o in owner(st, h)) and any(o is e2 for o in owner(st, h)):
                        others.append(Point(*xy(la, lo)))
            pieces = []
            for part in parts:
                near = [part.project(p) for p in pts if part.distance(p) < 70]
                if not near:
                    continue
                lo_, hi_ = min(near), max(near)
                cr = crossings(part, set(names))
                oq = [part.project(p) for p in others if part.distance(p) < 70]
                up = [q for q in oq if q > hi_]; down = [q for q in oq if q < lo_]
                # where the next subzone starts: at the crossing between the last house and the next one,
                # or halfway between them when the list really splits mid-block (no crossing there)
                if up:
                    qn = min(up); c = [x for x in cr if hi_ - 8 <= x <= qn + 8]
                    b = min(c, key=lambda x: abs(x - (hi_ + qn) / 2)) if c else (hi_ + qn) / 2
                else:
                    c = [x for x in cr if hi_ - 5 <= x <= hi_ + 45]
                    b = min(part.length, c[0] if c else hi_ + 25)
                if down:
                    qn = max(down); c = [x for x in cr if qn - 8 <= x <= lo_ + 8]
                    a = min(c, key=lambda x: abs(x - (lo_ + qn) / 2)) if c else (lo_ + qn) / 2
                else:
                    c = [x for x in cr if lo_ - 45 <= x <= lo_ + 5]
                    a = max(0.0, c[-1] if c else lo_ - 25)
                if b - a < 30 and not (up or down):
                    mid = (a + b) / 2; a = max(0.0, mid - 30); b = min(part.length, mid + 30)
                if b - a < 5:
                    continue
                pieces.append(substring(part, a, b))
            if not pieces:
                rep["missing"].append(e["raw"] + " (no matching house numbers in OSM)")
                continue
            if approx:
                rep.setdefault("approx", []).append(e["raw"] + " (drawn by the other side's house numbers)")
        elif e.get("note", {}).get("blok"):
            # Novi Beograd: the street's stretch along the named block
            blk = blocks.get(fold(e["note"]["blok"]).replace(" ", ""))
            if blk is None:
                rep["missing"].append(e["raw"] + " (block not in OSM)")
                continue
            zone_poly = blk.buffer(45)
            pieces = []
            for part in parts:
                c = part.intersection(zone_poly)
                for g in (c.geoms if hasattr(c, "geoms") else [c]):
                    if g.geom_type == "LineString" and g.length >= 30:
                        pieces.append(g)
            if not pieces:
                rep["missing"].append(e["raw"] + " (street not next to the block)")
                continue
        else:
            rep["missing"].append(e["raw"] + " (not drawn)")
            continue
        rep["drawn"] += 1
        for p in pieces:
            if p.length >= 5:
                raw.append((z, st, e, p))

    # A street listed whole can run far beyond the zone (Dunavska, long boulevards):
    # keep only the part near the zone's other streets.
    LONG = 700
    core = {}
    for z in {r[0] for r in raw}:
        short = [p for zz, st, e, p in raw if zz == z and not (e.get("all") and p.length > LONG)]
        if len(short) >= 3:
            core[z] = unary_union(short).convex_hull.buffer(60)
    STRIP_EARLY = {"3.12", "3.20", "3.0.7", "4.1", "4.2", "4.3", "4.5", "4.7", "4.8", "2.0.31"}
    # with an official map the drawing follows its colour (strip_outlines.py), so the whole listed street can stay;
    # without one (4.5) a long street is cut to the part near the zone's other streets, as for area zones
    GEOREF = set(json.loads((ROOT / "data" / "pdf" / "georef.json").read_text()))
    # zones whose outline is traced from the official map: step 3e clips a long listed street to that outline,
    # so the rougher cut to "near the zone's other streets" is not needed (3.9 Severni bulevar, Ruzveltova ...)
    _pp = ROOT / "data" / "pdf_outlines.json"
    PDF_OUT = set(json.loads(_pp.read_text(encoding="utf-8"))) if _pp.exists() else set()
    long_cut = {}
    for z, st, e, p in raw:
        geoms = [p]
        # street zones are the listed streets themselves: a street listed whole is drawn whole (4.7 Koste Glavinića)
        if e.get("all") and p.length > LONG and z in core and not (z in STRIP_EARLY and z in GEOREF) and z not in PDF_OUT:
            c = p.intersection(core[z])
            geoms = [g for g in (c.geoms if hasattr(c, "geoms") else [c]) if g.geom_type == "LineString" and g.length >= 5]
            long_cut[(z, st["lat"])] = long_cut.get((z, st["lat"]), 0) + p.length - sum(g.length for g in geoms)
            if not geoms:
                continue
        for g in geoms:
            coords = [[round(c[0], 6), round(c[1], 6)] for c in (ll(x, y) for x, y in g.simplify(1.5).coords)]
            segs.append({"z": z, "s": st["lat"], "c": st["cyr"], "e": e["raw"], "p": coords})

    # 3) an outline per zone: the street pieces closed into one shape, gaps between blocks filled
    def outline(z):
        geom = unary_union([LineString([xy(*c) for c in s["p"]]).buffer(12) for s in segs if s["z"] == z])
        geom = geom.buffer(110, join_style=2, mitre_limit=2).buffer(-110, join_style=2, mitre_limit=2).buffer(-10, join_style=2)
        geom = geom.buffer(-30, join_style=1).buffer(30, join_style=1)  # cut thin spikes
        polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        out = []
        for p in polys:
            if p.area < 4000:
                continue
            p = Polygon(p.exterior).simplify(5)
            out.append([[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in p.exterior.coords)])
        return out
    outlines = {z: outline(z) for z in sorted({s["z"] for s in segs})}
    def rings_of(geom):
        polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        return [[[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in Polygon(pg.exterior).simplify(3).exterior.coords)] for pg in polys if pg.area > 300]
    # Novi Beograd zones that the official maps draw as whole blocks
    BLOCK_ZONES = {"3.14", "3.15", "3.17"}
    for z in BLOCK_ZONES:
        names = {fold(e["note"]["blok"]).replace(" ", "") for st in zones["streets"] for e in st["entries"] if e["zone"] == z and e.get("note", {}).get("blok")}
        polys = [blocks[n] for n in names if n in blocks]
        if polys:
            outlines[z] = rings_of(unary_union([p.buffer(6) for p in polys]))
    # zones the official maps draw as single streets: a band along those streets
    STRIP_ZONES = {"3.12", "3.20", "3.0.7", "4.1", "4.2", "4.3", "4.5", "4.7", "4.8", "2.0.31"}
    for z in STRIP_ZONES:
        lines = [LineString([xy(*c) for c in s["p"]]) for s in segs if s["z"] == z]
        if lines:
            outlines[z] = rings_of(unary_union([l.buffer(8, cap_style=1) for l in lines]))
    # Belville (3.13): the block between its two listed streets
    lines = [LineString([xy(*c) for c in s["p"]]) for s in segs if s["z"] == "3.13"]
    if len(lines) >= 2:
        outlines["3.13"] = rings_of(unary_union(lines).convex_hull)
    # outlines traced from the official PDF maps (scripts/pdf_outlines.py) replace the street hulls
    pp = ROOT / "data" / "pdf_outlines.json"
    if pp.exists():
        for z, rec in json.loads(pp.read_text(encoding="utf-8")).items():
            outlines[z] = rec["rings"]
    # hand-checked outlines win where we have them (1.2 and B.1)
    hp = ROOT / "data" / "hand" / "outlines.geojson"
    if hp.exists():
        for f in json.loads(hp.read_text(encoding="utf-8"))["features"]:
            outlines[f["properties"]["zone"]] = [[[round(b, 6), round(a, 6)] for a, b in r] for r in f["geometry"]["coordinates"][:1]]

    # 3c) snap: cut the city into blocks along OSM streets and give each block to one subzone,
    #     so neighbouring subzones share one border along a street and never overlap
    outlines = snap_to_blocks(outlines, osm, segs, skip=BLOCK_ZONES | STRIP_ZONES)

    # 3d) short streets the official map draws inside the zone to their very end (data/pdf_review.json)
    rv = ROOT / "data" / "pdf_review.json"
    if rv.exists():
        for z, names in json.loads(rv.read_text(encoding="utf-8")).get("spurs", {}).items():
            add = [LineString([xy(*c) for c in s["p"]]).buffer(9, cap_style=2) for s in segs if s["z"] == z and s["s"] in names]
            if add and outlines.get(z):
                base = unary_union([Polygon([xy(*c) for c in r]).buffer(0) for r in outlines[z]])
                outlines[z] = rings_of(unary_union([base] + add))
        for z, names in json.loads(rv.read_text(encoding="utf-8")).get("reach", {}).items():
            if not outlines.get(z):
                continue
            base = unary_union([Polygon([xy(*c) for c in r]).buffer(0) for r in outlines[z]])
            add = []
            for sg in segs:
                if sg["z"] != z or sg["s"] not in names:
                    continue
                L = LineString([xy(*c) for c in sg["p"]])
                sides = [L.buffer(d, single_sided=True) for d in (50, -50)]
                side = max(sides, key=lambda g: g.intersection(base).area)
                add += [side, L.buffer(7)]
            if add:
                outlines[z] = rings_of(unary_union([base] + add))

    # 3f) gaps the official map colours, and pieces on the wrong side of a border street (data/pdf_review.json)
    if rv.exists():
        from shapely.ops import split
        rvj = json.loads(rv.read_text(encoding="utf-8"))
        poly = lambda z: unary_union([Polygon([xy(*c) for c in r]).buffer(0) for r in outlines.get(z, [])])
        for c in rvj.get("cut", []):
            rec = osm.get(c["street"])
            if not rec or not outlines.get(c["zone"]):
                continue
            L = unary_union([LineString([xy(*rec["nodes"][r]) for r in refs if r in rec["nodes"]]) for refs in rec["ways"].values()])
            P = Point(*xy(*c["at"]))
            moved = [g for g in split(poly(c["zone"]), L).geoms if g.buffer(1).contains(P)]
            if moved:
                m = unary_union(moved)
                outlines[c["zone"]] = rings_of(poly(c["zone"]).difference(m.buffer(0.5)))
                outlines[c["to"]] = rings_of(unary_union([poly(c["to"]), m.buffer(1)]).buffer(2).buffer(-2))
        if rvj.get("fill"):
            U = unary_union([poly(z) for z in outlines if outlines.get(z) and z not in STRIP_ZONES]).buffer(3).buffer(-3)
            holes = [Polygon(h) for g in getattr(U, "geoms", [U]) for h in g.interiors]
            for la, lo, z in rvj["fill"]:
                P = Point(*xy(la, lo))
                H = next((h for h in holes if h.contains(P)), None)
                if H is not None and outlines.get(z):
                    outlines[z] = rings_of(unary_union([poly(z), H.buffer(0.4)]).buffer(2).buffer(-2))

    # 3g) thin gaps along a border street between neighbouring subzones (the boulevard itself): each side grows
    #     to the middle of the street, so the two subzones meet on the street as on the official map
    def _poly(z):
        return unary_union([Polygon([xy(*c) for c in r]).buffer(0) for r in outlines.get(z, [])])
    area_z = [z for z in outlines if outlines.get(z) and z not in STRIP_ZONES]
    PZ = {z: _poly(z) for z in area_z}
    U = unary_union(list(PZ.values())).buffer(3).buffer(-3)
    for g in getattr(U, "geoms", [U]):
        for h in g.interiors:
            H = Polygon(h)
            width = 2 * H.area / max(H.length, 1)
            if H.area < 150 or width > 40:
                continue
            for z in [z for z in area_z if PZ[z].distance(H) < 4]:
                grow = H.intersection(PZ[z].buffer(width + 3, join_style=2))
                PZ[z] = unary_union([PZ[z], grow]).buffer(5, join_style=2, mitre_limit=2).buffer(-5, join_style=2, mitre_limit=2).simplify(1.0)
                outlines[z] = rings_of(PZ[z])

    # 3e) listed streets end at their zone: a street listed whole can run on far beyond the subzone
    #     (Dunavska, Žorža Klemansoa, Južni bulevar); keep only what lies within 25 m of the zone
    clip_skip = BLOCK_ZONES | STRIP_ZONES | {"3.13"}
    polyz = {z: unary_union([Polygon([xy(*c) for c in r]).buffer(0) for r in rs]).buffer(25) for z, rs in outlines.items() if rs and z not in clip_skip}
    # listed streets kept whole although the official map's outline stops short (data/hand/edges.json "keep_listed")
    _hp = ROOT / "data" / "hand" / "edges.json"
    keep_listed = {(k["z"], k["s"]) for k in (json.loads(_hp.read_text(encoding="utf-8")).get("keep_listed", []) if _hp.exists() else [])}
    kept, clipped_m, clipped_parts = [], {}, []
    for sg in segs:
        z = sg["z"]
        if z not in polyz or (z, sg["s"]) in keep_listed:
            kept.append(sg); continue
        L = LineString([xy(*c) for c in sg["p"]])
        within = L.intersection(polyz[z])
        gone = L.length - within.length
        if gone > 5:
            clipped_m[(z, sg["s"])] = clipped_m.get((z, sg["s"]), 0) + gone
            # the parts left out, for the audit's "listed street but no paid zone" check
            out = L.difference(polyz[z])
            for g in getattr(out, "geoms", [out]):
                if g.geom_type == "LineString" and g.length >= 20:
                    clipped_parts.append({"z": z, "s": sg["s"], "c": sg.get("c"), "e": sg.get("e"), "m": round(g.length), "p": [[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in g.coords)]})
        for part in (within.geoms if hasattr(within, "geoms") else [within]):
            if part.geom_type != "LineString" or part.length < 8:
                continue
            q = dict(sg); q["p"] = [[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in part.coords)]
            kept.append(q)
    segs = kept
    for (z, st), m in sorted(clipped_m.items(), key=lambda kv: -kv[1]):
        if m >= 20:
            report.setdefault(z, {}).setdefault("clipped", []).append(f"{st}: {round(m)} m beyond the zone left out")
    (ROOT / "data" / "clipped_parts.json").write_text(json.dumps({"note": "Listed street pieces left out of the drawing because they run beyond the official map's outline (build_geo step 3e). The audit checks what the page answers there.", "parts": clipped_parts}, ensure_ascii=False, indent=0), encoding="utf-8")
    for (z, st), m in sorted(long_cut.items(), key=lambda kv: -kv[1]):
        if m >= 20:
            report.setdefault(z, {}).setdefault("clipped", []).append(f"{st}: {round(m)} m far from the zone's other streets left out")

    # 3h) (after 3e, so the listed street pieces stay as they were) crossings where several subzones meet (data/pdf_review.json "junctions"): inside a small circle the
    #     outlines are redrawn from the street centre lines, each piece going to the subzone the official maps give
    #     it, so all borders meet at the crossings instead of crossing each other
    if rv.exists():
        from shapely.ops import polygonize as _polygonize
        for jn in json.loads(rv.read_text(encoding="utf-8")).get("junctions", []):
            D = Point(*xy(*jn["at"])).buffer(jn["r"], 64)
            if jn.get("along"):   # and a strip along the border street beyond the crossing
                D = unary_union([D, LineString([xy(*c) for c in jn["along"]]).buffer(jn["w"], cap_style=2, join_style=2)])
            net = unary_union([D.boundary] + [LineString([xy(*c) for c in ln]).intersection(D.buffer(2)) for ln in jn["lines"]])
            faces = [f.intersection(D) for f in _polygonize(net) if f.intersection(D).area > 1]
            own = {}
            for f in faces:
                z = next((s[2] for s in jn["seeds"] if f.buffer(0.01).contains(Point(*xy(s[0], s[1])))), None)
                if z is None and f.area > 40:
                    print(f"  junction {jn['at']}: piece of {f.area:.0f} m2 with no seed")
                if z:
                    own.setdefault(z, []).append(f)
            touched = [z for z in area_z if PZ[z].intersects(D)] + [z for z in own if z not in PZ]
            for z in touched:
                base = PZ.get(z, Polygon()).difference(D)
                newp = unary_union([base] + [f.buffer(0.3) for f in own.get(z, [])]).buffer(0.6, join_style=2).buffer(-0.6, join_style=2)
                newp = unary_union([g for g in getattr(newp, "geoms", [newp]) if g.area > 30])
                PZ[z] = newp
                outlines[z] = rings_of(newp)

    # 3i) neighbouring subzones that overlap along their border street (each outline reached the far kerb):
    #     for drawing, the overlap is split down its middle, so both share one border line (data/pdf_review.json
    #     "overlap_keep" lists pairs left as they were)
    from shapely.ops import voronoi_diagram as _vor
    from shapely.geometry import MultiPoint as _MP
    keep = {tuple(sorted(p)) for p in (json.loads(rv.read_text(encoding="utf-8")).get("overlap_keep", []) if rv.exists() else [])}
    ovz = [z for z in area_z if z not in BLOCK_ZONES and not PZ[z].is_empty]
    split_log = []
    for i, a in enumerate(ovz):
        for b in ovz[i + 1:]:
            if (a, b) in keep or (b, a) in keep or not PZ[a].intersects(PZ[b]):
                continue
            I = PZ[a].intersection(PZ[b])
            I = unary_union([g for g in getattr(I, "geoms", [I]) if g.geom_type == "Polygon" and g.area > 20])
            if I.is_empty:
                continue
            Ao, Bo = PZ[a].difference(PZ[b]), PZ[b].difference(PZ[a])
            near = I.buffer(40)
            pts, lab = [], []
            for lbl, G0 in (("a", Ao), ("b", Bo)):
                edge = G0.boundary.intersection(near)
                for g in getattr(edge, "geoms", [edge]):
                    if g.is_empty or g.length == 0:
                        continue
                    n = max(2, int(g.length / 1.5))
                    for k in range(n + 1):
                        q = g.interpolate(k / n, normalized=True)
                        pts.append((q.x, q.y)); lab.append(lbl)
            if not pts or len(set(lab)) < 2:
                continue
            idx = {}
            for (x, y), l in zip(pts, lab):
                idx[(round(x, 3), round(y, 3))] = l
            cells = _vor(_MP(pts), envelope=near.envelope.buffer(10))
            # assign cells by the label of the nearest sample point
            from shapely.strtree import STRtree as _T
            P = [Point(x, y) for x, y in pts]
            tr = _T(P)
            Ia, Ib = [], []
            for c in cells.geoms:
                inter = c.intersection(I)
                if inter.is_empty:
                    continue
                j = tr.nearest(c.representative_point())
                (Ia if lab[j] == "a" else Ib).append(inter)
            Ia, Ib = unary_union(Ia), unary_union(Ib)
            PZ[a] = unary_union([Ao, Ia]).buffer(0.05).buffer(-0.05)
            PZ[b] = unary_union([Bo, Ib]).buffer(0.05).buffer(-0.05)
            split_log.append(f"{a}/{b} {I.area:.0f} m2")
    # drawing only: answers keep the outlines as they were (a street shared by two subzones answers for both)
    outlines_draw = {z: rings_of(PZ[z]) for z in ovz if any(z in e.split(" ")[0].split("/") for e in split_log)}
    # 3j) thin arms of an area subzone (a listed street running out of the area, e.g. B.1 along Dunavska or
    #     Mihizova to its end) are drawn as a street line ("spur") instead of a narrow outlined strip with hooks.
    #     Drawing only: answers keep the outlines.
    spurs, spur_log = {}, []
    for z in ovz:
        G0 = PZ[z]
        opened = G0.buffer(-9, join_style=1).buffer(9, join_style=1)
        opened = unary_union([g for g in getattr(opened, "geoms", [opened]) if g.geom_type == "Polygon" and g.area > 1500])
        cut = G0.difference(opened.buffer(0.5))
        cut = unary_union([g for g in getattr(cut, "geoms", [cut]) if g.geom_type == "Polygon" and g.area > 40])
        if cut.is_empty:
            continue
        lines = []
        for sg in segs:
            if sg["z"] != z:
                continue
            L0 = LineString([xy(*c) for c in sg["p"]]).intersection(cut.buffer(3))
            for g in getattr(L0, "geoms", [L0]):
                if g.geom_type == "LineString" and g.length > 12:
                    lines.append([[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in g.coords)])
        PZ[z] = opened
        outlines_draw[z] = rings_of(opened)
        if lines:
            spurs[z] = lines
        spur_log.append(f"{z} {cut.area:.0f} m2/{len(lines)}")
    if spur_log:
        print("  thin arms drawn as street lines:", ", ".join(spur_log))
    if split_log:
        print("  overlaps split down the middle:", ", ".join(split_log))

    # 3b) a light area per zone for display
    areas = {}
    for z in sorted({s["z"] for s in segs}):
        geom = unary_union([LineString([xy(*c) for c in s["p"]]).buffer(14) for s in segs if s["z"] == z])
        area = geom.buffer(70, join_style=2).buffer(-60, join_style=2).simplify(4)
        def ring(r):
            return [[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in r.coords)]
        polys = list(area.geoms) if area.geom_type == "MultiPolygon" else [area]
        areas[z] = [[ring(p.exterior)] + [ring(h) for h in p.interiors if h.length > 300] for p in polys if p.area > 2000]

    # house points of listed streets, to put a pin on the entered address
    addr = {}
    for st in zones["streets"]:
        base = re.sub(r"\s*\(.*\)$", "", st["lat"])
        base = RENAMED.get((fold(base), st["lat"].endswith("(Zemun)")), base)
        items = adr_fold.get(fold(base)) or adr_fold.get(loose(base).replace(" ", ""), [])
        seen = {}
        mz = [med[e["zone"]] for e in st["entries"] if e["zone"] in med]
        for hn, la, lo in items:
            if mz and min(Point(m).distance(Point(*xy(la, lo))) for m in mz) > 2600:
                continue
            k = hn.strip().lower()
            if k not in seen and "," not in k and "|" not in k:
                # 4 decimals (~10 m), as offsets from 44.7 / 20.3
                seen[k] = f"{k},{round((la - 44.7) * 1e4)},{round((lo - 20.3) * 1e4)}"
        if seen:
            addr[st["lat"]] = "|".join(seen.values())

    # same-name streets elsewhere in the city (e.g. Cara Dušana in Zemun): house numbers that also stand on a street
    # of this name more than 2 km from every listed piece of the listed street; the page warns instead of
    # naming the subzone without a word
    twins = {}
    lines_by = {}
    for sg in segs:
        lines_by.setdefault(sg["s"], []).append(LineString([xy(*c) for c in sg["p"]]))
    zemun_names = {loose(re.sub(r"\s*\(.*\)$", "", s2["lat"])).replace(" ", "") for s2 in zones["streets"] if s2["lat"].endswith("(Zemun)")}
    for st in zones["streets"]:
        if st["lat"].endswith("(Zemun)") or st["lat"] not in lines_by:
            continue
        base = RENAMED.get((fold(st["lat"]), False), st["lat"])
        items = adr_fold.get(fold(base)) or adr_fold.get(loose(base).replace(" ", ""), [])
        U = unary_union(lines_by[st["lat"]])
        far = {}
        for hn, la, lo in items:
            p = Point(*xy(la, lo))
            if U.distance(p) > 2000:
                place = "zemun" if (lo < 20.42 and la > 44.83) else "nbg" if lo < 20.43 else "other"
                far.setdefault(place, set()).add(hn.strip().lower())
        # only Zemun counts as another street: far houses elsewhere are the same long street beyond the paid zone
        far = {k: v for k, v in far.items() if k == "zemun" and loose(st["lat"]).replace(" ", "") not in zemun_names}
        if far:
            twins[st["lat"]] = {k: "|".join(sorted(v)) for k, v in far.items()}

    out = {"note": "Street pieces per subzone, built from the Parking servis street list and OpenStreetMap (ODbL). Approximate.",
           "segments": segs, "outlines": outlines, "outlines_draw": outlines_draw, "spurs": spurs, "addr": addr, "twins": twins, "strip": sorted(z for z in STRIP_ZONES if outlines.get(z)),
           "coverage": {z: {"entries": r["entries"], "drawn": r["drawn"]} for z, r in report.items()}}
    (ROOT / "data" / "geo.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (ROOT / "data" / "geo_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    # the drawn shape of street-strip zones (corridor with outline and fill); answers keep the listed band
    import strip_outlines
    strip_outlines.main()
    import hand_edges
    hand_edges.main()
    import edge_streets
    edge_streets.main()
    tot_e = sum(r["entries"] for r in report.values()); tot_d = sum(r["drawn"] for r in report.values())
    print(f"{len(segs)} pieces; drew {tot_d} of {tot_e} street entries")
    for z, r in report.items():
        print(f"  {z:7s} {r['drawn']:3d}/{r['entries']:3d}")


def snap_to_blocks(outlines, osm, segs, skip=()):
    from shapely.ops import polygonize
    from shapely.strtree import STRtree
    zones = {z: unary_union([Polygon([xy(*q) for q in r]).buffer(0) for r in rings]) for z, rings in outlines.items() if rings and z not in skip}
    if not zones:
        return outlines
    env = unary_union(list(zones.values())).buffer(400)
    lines = []
    for rec in osm.values():
        for refs in rec["ways"].values():
            pts = [xy(*rec["nodes"][r]) for r in refs if r in rec["nodes"]]
            if len(pts) > 1:
                ln = LineString(pts)
                if ln.intersects(env):
                    lines.append(ln)
    faces = [f for f in polygonize(unary_union(lines)) if f.area > 200]
    # street pieces of each zone, for breaking ties between two maps that claim the same block
    zl = {}
    for sg in segs:
        zl.setdefault(sg["z"], []).append(LineString([xy(*c) for c in sg["p"]]))
    zl = {z: unary_union(v) for z, v in zl.items()}
    owned = {z: [] for z in zones}
    ztree_keys = list(zones)
    tree = STRtree([zones[z] for z in ztree_keys])
    for f in faces:
        cand = []
        for i in tree.query(f):
            z = ztree_keys[int(i)]
            a = f.intersection(zones[z]).area / f.area
            if a > 0.35:
                ring = f.exterior.buffer(15)
                near = zl[z].intersection(ring).length if z in zl else 0
                cand.append((a, near, z))
        if not cand:
            continue
        if len(cand) > 1:
            # two maps claim this block: the one whose listed streets run along it wins, else the bigger share
            cand.sort(key=lambda c: (c[1] > 30, c[0], c[1]), reverse=True)
        a, near, z = max(cand) if len(cand) == 1 else cand[0]
        if a > 0.5 or len(cand) > 1:
            owned[z].append(f)
    out = dict(outlines)
    # large areas that the street network leaves as one big face (squares, riverside, parks) can fail the
    # share test above; keep the traced part of such areas when no other zone owns it
    taken = unary_union([f for fs in owned.values() for f in fs]) if any(owned.values()) else None
    rest = {}
    for z, zg in zones.items():
        r = zg.difference(taken.buffer(2)) if taken is not None else zg
        for z2, r2 in rest.items():
            r = r.difference(r2.buffer(2))
        r = r.buffer(-8, join_style=2).buffer(8, join_style=2)
        parts = [pg for pg in (r.geoms if hasattr(r, "geoms") else [r]) if pg.area > 4000]
        if parts:
            rest[z] = unary_union(parts)
    for z, fs in owned.items():
        if not fs and z not in rest:
            continue
        g = unary_union([f.buffer(1.5, join_style=2) for f in fs] + ([rest[z].buffer(1.5, join_style=2)] if z in rest else [])).buffer(-1.5, join_style=2)
        g = g.buffer(-10, join_style=2).buffer(10, join_style=2)  # drop thin slivers left along streets
        polys = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
        big = max((pg.area for pg in polys), default=0)
        rings = []
        for pg in polys:
            if pg.area < 1500 or (pg.area < 6000 and pg.area < 0.08 * big):
                continue  # stray bits left from a map that is a little off
            pg = Polygon(pg.exterior)  # fill holes such as parks inside the zone
            rings.append([[round(a, 6), round(b, 6)] for a, b in (ll(x, y) for x, y in pg.simplify(2).exterior.coords)])
        if rings:
            out[z] = rings
    return out


if __name__ == "__main__":
    main()


def basemap():
    """Grey street lines for the map background (used when map tiles can't load)."""
    from shapely.geometry import LineString as LS
    osm = json.loads((ROOT / "data" / "osm" / "streets.json").read_text(encoding="utf-8"))
    out = []
    for rec in osm.values():
        for refs in rec["ways"].values():
            pts = [rec["nodes"][r] for r in refs if r in rec["nodes"]]
            if len(pts) < 2:
                continue
            ln = LS([xy(*p) for p in pts]).simplify(3)
            flat = []
            for x, y in ln.coords:
                la, lo = ll(x, y)
                flat += [round(la, 5), round(lo, 5)]
            out.append(flat)
    (ROOT / "data" / "basemap.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print("basemap lines:", len(out))


if __name__ == "__main__" and "--basemap" in sys.argv:
    basemap()
