"""Find where a zone map sits in the city: correlate its white streets with OpenStreetMap
streets rendered at a range of scales (north-up maps, translation found by template matching)."""
import cv2, numpy as np, json, sys, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pdf_georef_fit as F
ROOT = Path(__file__).resolve().parent.parent
OSM = json.loads((ROOT / 'data' / 'osm' / 'streets.json').read_text(encoding='utf-8'))
LINES = []
for rec in OSM.values():
    for refs in rec['ways'].values():
        pts = [rec['nodes'][r] for r in refs if r in rec['nodes']]
        if len(pts) > 1:
            LINES.append(np.array([((lo - F.LON0) * F.MO, (la - F.LAT0) * F.ML) for la, lo in pts]))
DOWN = 4
def pdf_streets(path):
    im = cv2.imread(path); hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    st = ((hsv[..., 1] < 45) & (hsv[..., 2] > 205)).astype(np.uint8) * 255
    st = st[70:1800, 800:2550]
    st = cv2.resize(st, (st.shape[1] // DOWN, st.shape[0] // DOWN), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur((st > 60).astype(np.float32), (0, 0), 1.2)
def render(centre, half, mpp):
    n = int(2 * half / mpp); img = np.zeros((n, n), np.uint8)
    for L in LINES:
        if np.all(np.abs(L[:, 0] - centre[0]) > half) and np.all(np.abs(L[:, 1] - centre[1]) > half): continue
        p = np.stack([(L[:, 0] - centre[0] + half) / mpp, (half - (L[:, 1] - centre[1])) / mpp], 1).astype(np.int32)
        cv2.polylines(img, [p], False, 255, 1)
    return cv2.GaussianBlur((img > 0).astype(np.float32), (0, 0), 1.2)
def search(path, centre, half=6000, scales=None):
    T = pdf_streets(path)
    best = None
    for s in scales:
        mpp = s * DOWN
        R = render(centre, half, mpp)
        if R.shape[0] <= T.shape[0] or R.shape[1] <= T.shape[1]: continue
        r = cv2.matchTemplate(R, T, cv2.TM_CCOEFF_NORMED); r = np.nan_to_num(r, nan=-1, posinf=-1, neginf=-1); dens = cv2.matchTemplate(R, np.ones_like(T), cv2.TM_CCORR) / T.size; r[dens < 0.25 * np.percentile(dens, 90)] = -1
        _, mx, _, loc = cv2.minMaxLoc(r)
        if not best or mx > best[0]: best = (mx, s, loc, R.shape)
    mx, s, loc, shp = best
    # template top-left (in render px) -> metres of map pixel (800, 70)
    x0 = centre[0] - half + loc[0] * s * DOWN; y0 = centre[1] + half - loc[1] * s * DOWN
    # params for F.as_affine: pivot at map pixel (800,70) -> metres (x0, y0)
    p = [s, 0.0, 800.0, 70.0, x0, y0]
    return mx, p
if __name__ == '__main__':
    z = sys.argv[1]; cx, cy = float(sys.argv[2]), float(sys.argv[3])
    mx, p = search(f'/tmp/pr2/{z}.png', (cx, cy), scales=np.exp(np.linspace(math.log(0.6), math.log(3.0), 40)))
    print(z, 'corr', round(mx, 3), 'scale', round(p[0], 3))
    b = F.fit(f'/tmp/pr2/{z}.png', p, span_m=40, span_s=0.03)
    print(' refined cost', round(b[0], 2), 'scale', round(b[1][0], 3), 'rot', round(math.degrees(b[1][1]), 2))
    out = json.loads(Path('/tmp/fit_search.json').read_text()) if Path('/tmp/fit_search.json').exists() else {}
    out[z] = {'fit': F.as_affine(b[1]).tolist(), 'corr': mx, 'cost': b[0]}
    Path('/tmp/fit_search.json').write_text(json.dumps(out))
