"""Compare the drawn subzones with the official Parking servis maps, both ways.

For every listed street piece of a subzone, sample points every 10 m and ask the official map
(data/pdf/<zone>.pdf rendered to /tmp/pr2/<zone>.png, georeference in data/pdf/georef.json)
whether the point lies in that subzone's colour.
  * official but not ours: a listed piece outside our outline that the map colours as the subzone
  * ours but not official: a listed piece inside our outline that the map leaves uncoloured
Prints one line per finding; writes data/pdf_check.json.
"""
import cv2, json, math, sys, numpy as np
from pathlib import Path
from shapely.geometry import LineString, Polygon, Point
from shapely.ops import unary_union
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_outlines import masks, group
ROOT = Path(__file__).resolve().parent.parent
LAT0, LON0 = 44.81, 20.46
MO = 111320 * math.cos(math.radians(LAT0)); ML = 111320
xy = lambda la, lo: ((lo - LON0) * MO, (la - LAT0) * ML)
ll = lambda x, y: (LAT0 + y / ML, LON0 + x / MO)

G = json.loads((ROOT / 'data/geo.json').read_text(encoding='utf-8'))
geo = json.loads((ROOT / 'data/pdf/georef.json').read_text())
P = {z: unary_union([Polygon([xy(*c) for c in r]).buffer(0) for r in rs]) for z, rs in G['outlines'].items()}
STRIP = set(G.get('strip', []))
R, SH = 7, 12   # window radius and allowed shift in pixels (~1.8 m per pixel)

def sampler(z):
    im = cv2.imread(f'/tmp/pr2/{z}.png')
    m = masks(im)[group(z)]
    if group(z) == 'B':   # B maps: zone streets are grey; white blocks also match outside streets
        hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV); S, V = hsv[..., 1].astype(int), hsv[..., 2].astype(int)
        m = (((S < 18) & (V > 95) & (V < 200)).astype(np.uint8) * 255)
    ii = cv2.integral((m > 0).astype(np.uint8))
    M = np.array(geo[z]); A = M[:2]; b = M[2]; Ai = np.linalg.inv(A)
    H, W = m.shape
    def frac(la, lo):
        x, y = ((np.array([la, lo]) - b) @ Ai)
        best = 0.0
        for dx in range(-SH, SH + 1, 4):
            for dy in range(-SH, SH + 1, 4):
                cx, cy = int(x + dx), int(y + dy)
                x0, y0, x1, y1 = max(cx - R, 0), max(cy - R, 0), min(cx + R + 1, W), min(cy + R + 1, H)
                if x1 <= x0 or y1 <= y0: continue
                s = ii[y1, x1] - ii[y0, x1] - ii[y1, x0] + ii[y0, x0]
                best = max(best, s / ((x1 - x0) * (y1 - y0)))
        return best
    return frac

def main():
    out = {'official_not_ours': [], 'ours_not_official': [], 'skipped_zones': []}
    for z in sorted(P):
        if z not in geo or z in STRIP or z in ('3.14', '3.15', '3.17'):
            out['skipped_zones'].append(z); continue
        frac = sampler(z)
        edge = P[z].boundary
        for s in G['segments']:
            if s['z'] != z: continue
            L = LineString([xy(*c) for c in s['p']])
            n = max(2, int(L.length // 10))
            pts = [L.interpolate(i / n, normalized=True) for i in range(n + 1)]
            res = []
            for p in pts:
                if edge.distance(p) < 20: continue     # the border itself is checked by the verdict audit
                res.append((P[z].contains(p), frac(*ll(p.x, p.y)) > 0.3, p))
            for inside, coloured, kind in ((False, True, 'official_not_ours'), (True, False, 'ours_not_official')):
                run = [r[2] for r in res if r[0] == inside and r[1] == coloured]
                if len(run) * 10 >= 30:
                    c = run[len(run) // 2]
                    la, lo = ll(c.x, c.y)
                    out[kind].append({'z': z, 'street': s['s'], 'entry': s['e'], 'm': len(run) * 10, 'at': [round(la, 6), round(lo, 6)]})
    (ROOT / 'data' / 'pdf_check.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    for k in ('official_not_ours', 'ours_not_official'):
        print(k, len(out[k]))
        for f in out[k]: print('  ', f['z'], f['street'], '|', f['entry'], f['m'], 'm', f['at'])
    print('no official map georeferenced for', out['skipped_zones'])

if __name__ == '__main__':
    main()
