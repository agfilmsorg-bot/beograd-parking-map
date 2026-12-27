"""Independent street check, part 1: from the official list rows (raw page) and OpenStreetMap streets and
house numbers, work out where each listed row lies and write sample points with the subzones expected there.
It shares no code with build.py / build_geo.py / the audit: own row parser, own name matching, own geometry."""
import json, re, math, html, difflib, sys, pathlib
from shapely.geometry import LineString, Point, MultiLineString
from shapely.ops import linemerge, substring, unary_union
R = pathlib.Path(__file__).resolve().parents[2]
RAW = R / "data" / "raw" / "pretraga-ulica.lat.html"
OSM = json.loads((R / "data" / "osm" / "streets.json").read_text(encoding="utf-8"))
ADR = json.loads((R / "data" / "osm" / "addresses.json").read_text(encoding="utf-8"))
LAT0, LON0 = 44.81, 20.46; ML = 111320.0; MO = ML * math.cos(math.radians(LAT0))
xy = lambda la, lo: ((lo - LON0) * MO, (la - LAT0) * ML)
ll = lambda x, y: (round(LAT0 + y / ML, 6), round(LON0 + x / MO, 6))
# --- official rows
s = RAW.read_text(encoding="utf-8")
heads = [(m.start(), re.sub("<[^>]+>", "", m.group(1)).strip()) for m in re.finditer(r"<h[1-4][^>]*>(.*?)</h[1-4]>", s)]
rows = []
for i, (pos, t) in enumerate(heads):
    m = re.search(r"podzona\s+(\S+)", t)
    if not m: continue
    end = heads[i + 1][0] if i + 1 < len(heads) else len(s)
    for r in re.findall(r"<h5>(.*?)</h5>", s[pos:end]):
        rows.append({"zone": m.group(1), "raw": html.unescape(re.sub(r"\s+", " ", r).strip())})
# --- names: Latin -> loose key; Cyrillic -> Latin -> loose key
C2L = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџш", ["a","b","v","g","d","đ","e","ž","z","i","j","k","l","lj","m","n","nj","o","p","r","s","t","ć","u","f","h","c","č","dž","š"]))
def lat(t): return "".join(C2L.get(ch, ch) for ch in t.lower())
def loose(t):
    t = lat(t).lower()
    t = t.replace("đ", "dj").translate(str.maketrans("čćžš", "cczs"))
    t = re.sub(r"\b(ulica|bulevar|blvd)\b", lambda m: "bulevar" if m.group(1) != "ulica" else "", t)
    return re.sub(r"[^a-z0-9]", "", t)
osm_by = {}
for k in OSM: osm_by.setdefault(loose(k), []).append(k)
adr_by = {}
for k in ADR: adr_by.setdefault(loose(k), []).append(k)
def parse(raw):
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", raw) or re.match(r"^(.*?[A-ZČĆŽŠĐ])\s+(\d[\d\s\-A-Z]*)$", raw)
    name, spec = (m.group(1), m.group(2)) if m else (raw, None)
    zemun = bool(re.search(r"-?\bZEMUN\b", name)); name = re.sub(r"\s*-\s*ZEMUN\b", "", name).strip()
    if spec is None: return name, zemun, None, None
    if re.search(r"blok", spec, re.I): return name, zemun, "block", spec
    toks = re.findall(r"(\d+)\s*([A-ZČĆŽŠĐa-zčćžšđ]?)\s*(?:-\s*(\d+)\s*([A-ZČĆŽŠĐa-zčćžšđ]?))?", spec)
    rng = [(int(a), int(c) if c else None) for a, _, c, _ in toks]
    return name, zemun, "num", rng
def in_rng(n, rng):
    for a, b in rng:
        if b is None:
            if n == a: return True
        elif a <= n <= b and n % 2 == a % 2: return True
    return False
def hn(t):
    m = re.match(r"(\d+)", t); return int(m.group(1)) if m else None
ZEMUN = {"3.18", "3.19"}
def is_zemun(la, lo): return lo < 20.425 and la > 44.835
# --- zone anchors: median of all candidate ways of the zone's streets, to drop namesakes far away
cand_cache = {}
# street renames (a fact about the streets, not matching code): the list still uses the old names
RENAMES = {"savska": "Булевар краља Александра I Карађорђевића", "bulevarkraikaradjordjevica": "Булевар краља Александра I Карађорђевића",
           "hvarska": "Мирослава Радојчића", "zeleznicka": "Ташкентска", "rijecka": "Кнегиње Јулије", "stankavraza": "Милана Вукоса",
           "igmanska": "Јована Ћирилова", "sibenicka": "Мајора Иве Фрегла", "caranikolajadrugog": "Цара Николаја II",
           "bracekrsmanovica": "Браће Крсмановић", "strosmajerova": "Кнеза Павла Карађорђевића", "petrazrinjskog": "Принцезе Оливере"}
def candidates(name, zemun):
    key = (name, zemun)
    if key in cand_cache: return cand_cache[key]
    lk = loose(name)
    if lk in RENAMES: lk = loose(RENAMES[lk])
    names = osm_by.get(lk) or []
    how = "exact"
    if not names:
        best = difflib.get_close_matches(lk, list(osm_by), n=1, cutoff=0.88)
        names = osm_by[best[0]] if best else []; how = "loose" if best else "none"
    lines = []
    for nm in names:
        rec = OSM[nm]
        for refs in rec["ways"].values():
            pts = [rec["nodes"][r] for r in refs if r in rec["nodes"]]
            if len(pts) < 2: continue
            mid = pts[len(pts) // 2]
            if zemun != is_zemun(*mid) and (zemun or is_zemun(*mid)): continue
            lines.append(LineString([xy(*p) for p in pts]))
    cand_cache[key] = (lines, names, how); return cand_cache[key]
anchor = {}
for r in rows:
    name, zemun, kind, spec = parse(r["raw"]); zemun = zemun or r["zone"] in ZEMUN
    lines, _, _ = candidates(name, zemun)
    for L in lines: anchor.setdefault(r["zone"], []).append(L.interpolate(0.5, normalized=True))
for z, ps in anchor.items():
    xs = sorted(p.x for p in ps); ys = sorted(p.y for p in ps)
    anchor[z] = Point(xs[len(xs) // 2], ys[len(ys) // 2])
out_rows, pts, notes = [], [], []
for r in rows:
    name, zemun, kind, spec = parse(r["raw"]); z = r["zone"]; zemun = zemun or z in ZEMUN
    lines, names, how = candidates(name, zemun)
    near = [L for L in lines if L.distance(anchor[z]) < 2500]
    far = [L for L in lines if L.distance(anchor[z]) >= 2500]
    rec = {"zone": z, "raw": r["raw"], "osm": names, "match": how, "kind": kind or "whole", "far_namesake_m": round(sum(L.length for L in far))}
    if not near:
        rec["status"] = "no street found"; out_rows.append(rec); continue
    U = unary_union(near)
    geom = linemerge(U) if U.geom_type == "MultiLineString" else U
    parts = [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "LineString"]
    if kind == "block":
        rec["status"] = "block row: checked by the block houses only"; out_rows.append(rec); continue
    # houses of this street near these lines
    hs = []
    for an in (adr_by.get(loose(RENAMES.get(loose(name), name))) or []):
        for n, la, lo in ADR[an]:
            P = Point(xy(la, lo))
            if min(p.distance(P) for p in parts) < 40: hs.append((n, P))
    stretches = []
    if kind is None:
        stretches = [p for p in parts]
        rec["houses_in"] = len(hs)
    else:
        inr = [(n, P) for n, P in hs if hn(n) is not None and in_rng(hn(n), spec)]
        rec["houses_in"] = len(inr); rec["houses_out"] = len(hs) - len(inr)
        for p in parts:
            pr = [p.project(P) for n, P in inr if p.distance(P) < 40]
            if pr:
                a, b = max(0, min(pr) - 15), min(p.length, max(pr) + 15)
                if b - a > 5: stretches.append(substring(p, a, b))
        if not stretches: rec["status"] = "no house of the range found in OSM"; out_rows.append(rec); continue
    rec["status"] = "ok"; rec["m"] = round(sum(x.length for x in stretches))
    rid = len(out_rows); out_rows.append(rec)
    for st in stretches:
        L = st.length; d = 7.5
        while d < L:
            P = st.interpolate(d); P2 = st.interpolate(min(L, d + 1)); dx, dy = P2.x - P.x, P2.y - P.y; n = math.hypot(dx, dy) or 1
            for off in (-6, 6):
                pts.append({"row": rid, "zone": z, "kind": "street", "p": ll(P.x - dy / n * off, P.y + dx / n * off)})
            d += 15
    if kind == "num":
        for n, P in hs:
            if hn(n) is not None and in_rng(hn(n), spec):
                # the house's point on the street, not the house itself
                p = min(parts, key=lambda q: q.distance(P)); Q = p.interpolate(p.project(P))
                pts.append({"row": rid, "zone": z, "kind": "house", "n": n, "p": ll(Q.x, Q.y)})
json.dump({"rows": out_rows, "points": pts}, open(sys.argv[1] if len(sys.argv) > 1 else "/tmp/indep/expect.json", "w"), ensure_ascii=False)
from collections import Counter
print("rows", len(out_rows), Counter(r["status"] for r in out_rows), "points", len(pts), Counter(p["kind"] for p in pts))
print("loose matches", [(r["raw"], r["osm"][:2]) for r in out_rows if r["match"] == "loose"][:30])
print("namesakes far away", [(r["raw"], r["far_namesake_m"]) for r in out_rows if r["far_namesake_m"] > 0][:40])
