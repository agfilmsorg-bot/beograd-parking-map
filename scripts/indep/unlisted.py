"""Independent street check, reverse direction: OSM streets whose name is on no list row, sampled every 20 m;
the page's answer is collected by ask.cjs (points get zone '-' and are asked with a 4.8 permit)."""
import json, math, re, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
R = pathlib.Path(__file__).resolve().parents[2]
from shapely.geometry import LineString
exec(open(pathlib.Path(__file__).parent / "names.py").read())
OSM = json.loads((R / "data" / "osm" / "streets.json").read_text(encoding="utf-8"))
RAWS = json.loads(open("/tmp/indep/expect.json").read())["rows"]
RENAMES = {"savska": "Булевар краља Александра I Карађорђевића", "hvarska": "Мирослава Радојчића", "zeleznicka": "Ташкентска", "rijecka": "Кнегиње Јулије", "stankavraza": "Милана Вукоса", "igmanska": "Јована Ћирилова", "sibenicka": "Мајора Иве Фрегла", "caranikolajadrugog": "Цара Николаја II", "bracekrsmanovica": "Браће Крсмановић", "strosmajerova": "Кнеза Павла Карађорђевића", "petrazrinjskog": "Принцезе Оливере", "bulevarkraikaradjordjevica": "Булевар краља Александра I Карађорђевића"}
listed = set()
for r in RAWS:
    nm = re.sub(r"\s*\(.*$", "", r["raw"]); nm = re.sub(r"\s*-\s*ZEMUN\b", "", nm); nm = re.sub(r"\s+\d[\d\s\-A-Z]*$", "", nm)
    k = loose(nm); listed.add(loose(RENAMES[k]) if k in RENAMES else k)
LAT0, LON0 = 44.81, 20.46; ML = 111320.0; MO = ML * math.cos(math.radians(LAT0))
xy = lambda la, lo: ((lo - LON0) * MO, (la - LAT0) * ML); ll = lambda x, y: (round(LAT0 + y / ML, 6), round(LON0 + x / MO, 6))
pts = []
for nm, rec in OSM.items():
    if loose(nm) in listed: continue
    for refs in rec["ways"].values():
        q = [rec["nodes"][r] for r in refs if r in rec["nodes"]]
        if len(q) < 2: continue
        L = LineString([xy(*p) for p in q]); d = 10
        while d < L.length:
            P = L.interpolate(d); pts.append({"row": -1, "zone": "-", "street": nm, "kind": "unlisted", "p": ll(P.x, P.y)}); d += 20
json.dump({"rows": [], "points": pts}, open("/tmp/indep/unlisted_pts.json", "w"), ensure_ascii=False)
print("unlisted OSM names", len({p["street"] for p in pts}), "points", len(pts))
