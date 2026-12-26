"""Dashed border runs (from the page, /tmp/aa/dash_runs.json) against the list and the official map.
A dashed run should be solid when a listed street of that subzone runs along it (within 40 m, parallel)
and the official map colours that street piece as the subzone. Writes data/dash_check.json."""
import json, math, sys
from pathlib import Path
from shapely.geometry import LineString, Point
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_pdf as C
ROOT = Path(__file__).resolve().parent.parent
runs = json.load(open(sys.argv[1] if len(sys.argv) > 1 else '/tmp/aa/dash_runs.json'))
S = {}
for s in C.G['segments']:
    S.setdefault(s['z'], []).append((s, LineString([C.xy(*c) for c in s['p']])))
samp = {}
def pdf(z):
    if z not in samp:
        samp[z] = C.sampler(z) if z in C.geo else None
    return samp[z]
out = []
seen = set()
for r in runs:
    if not r['draw']: continue
    key = (r['z'], tuple(map(tuple, r['pts'][:2])))
    if key in seen: continue
    seen.add(key)
    z = r['z']; pts = [Point(p) for p in r['pts']]
    if len(pts) < 2: continue
    run = LineString([(p.x, p.y) for p in pts])
    hits = []; names = set(); colour = 0; listed = 0
    for i, p in enumerate(pts):
        q = pts[min(i + 1, len(pts) - 1)] if i < len(pts) - 1 else pts[i - 1]
        dx, dy = q.x - p.x, q.y - p.y; L0 = math.hypot(dx, dy) or 1
        best = None
        for s, L in S.get(z, []):
            d = L.distance(p)
            if d > 40: continue
            t = L.project(p); a = L.interpolate(max(0, t - 5)); b = L.interpolate(min(L.length, t + 5))
            ex, ey = b.x - a.x, b.y - a.y; Le = math.hypot(ex, ey) or 1
            if abs((ex * dx + ey * dy) / (Le * L0)) < .8: continue
            if best is None or d < best[0]: best = (d, s, L.interpolate(t))
        if best:
            listed += 1; names.add(best[1]['s'])
            f = pdf(z)
            if f and f(*C.ll(best[2].x, best[2].y)) > .3: colour += 1
    n = len(pts)
    la, lo = C.ll(*run.interpolate(.5, normalized=True).coords[0])
    verdict = 'ok-dashed'
    if listed >= .6 * n:
        if z not in C.geo: verdict = 'listed-no-pdf'
        elif colour >= .6 * listed: verdict = 'SHOULD-BE-SOLID'
        else: verdict = 'listed-not-on-pdf'
    out.append({'z': z, 'permit': r['permit'], 'len': r['len'], 'verdict': verdict, 'streets': sorted(names), 'at': [round(la, 6), round(lo, 6)]})
(ROOT / 'data' / 'dash_check.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
from collections import Counter
print(Counter(o['verdict'] for o in out))
for o in sorted(out, key=lambda o: (o['verdict'], o['z'], -o['len'])):
    if o['verdict'] != 'ok-dashed': print(o['verdict'], o['z'], o['len'], 'm', ', '.join(o['streets']), o['at'])
