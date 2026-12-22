"""Fit a north-up similarity transform (map pixel -> lat/lon) for a Parking servis zone map
by chamfer matching OpenStreetMap streets against the white streets printed on the map."""
import cv2, numpy as np, json, sys, math
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
LAT0, LON0 = 44.81, 20.46
MO = 111320 * math.cos(math.radians(LAT0)); ML = 111320
osm = json.loads((ROOT / 'data' / 'osm' / 'streets.json').read_text(encoding='utf-8'))
SP = []
for rec in osm.values():
    for refs in rec['ways'].values():
        pts = [rec['nodes'][r] for r in refs if r in rec['nodes']]
        for a, b in zip(pts, pts[1:]):
            dx = (b[1] - a[1]) * MO; dy = (b[0] - a[0]) * ML; L = math.hypot(dx, dy); k = max(1, int(L / 12))
            for i in range(k):
                t = (i + .5) / k; SP.append(((a[1] + (b[1] - a[1]) * t - LON0) * MO, (a[0] + (b[0] - a[0]) * t - LAT0) * ML))
SP = np.array(SP)

def street_dt(path):
    im = cv2.imread(path); hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    st = ((hsv[..., 1] < 45) & (hsv[..., 2] > 205)).astype(np.uint8)
    st[:, :790] = 0; st[:280, 2080:] = 0; st[:60] = 0; st[1810:] = 0; st[:, 2560:] = 0
    st = cv2.morphologyEx(st, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    dt = cv2.distanceTransform((1 - st).astype(np.uint8), cv2.DIST_L2, 5)
    return np.minimum(dt, 25).astype(np.float32)

def to_px(p, pts):
    s, th, cx, cy, ex, ny = p  # metres per px, rotation, map pivot px, pivot in metres
    c, si = math.cos(th), math.sin(th)
    X = pts[:, 0] - ex; Y = pts[:, 1] - ny
    u = (c * X + si * Y) / s; v = (-si * X + c * Y) / s
    return cx + u, cy - v

def cost(p, dt, pts):
    x, y = to_px(p, pts)
    ok = (x > 800) & (x < 2550) & (y > 70) & (y < 1800)
    if ok.sum() < 400: return 99, 0
    return float(dt[y[ok].astype(int), x[ok].astype(int)].mean()), int(ok.sum())

def fit(path, init, span_m=600, span_s=0.25):
    dt = street_dt(path)
    s0, th0, cx, cy, ex0, ny0 = init
    near = SP[(np.abs(SP[:, 0] - ex0) < 3500) & (np.abs(SP[:, 1] - ny0) < 3500)]
    rng = np.random.default_rng(0)
    pts = near[rng.choice(len(near), min(len(near), 8000), replace=False)]
    best = (cost(init, dt, pts)[0], list(init))
    for step in [(span_m, span_s, math.radians(4), 9), (span_m / 4, span_s / 4, math.radians(1.5), 7), (span_m / 16, span_s / 16, math.radians(.5), 7), (span_m / 60, span_s / 60, math.radians(.15), 5)]:
        dm, ds, dth, k = step
        for _ in range(3):
            p = best[1]
            # coordinate search over shift, then scale+rotation
            for ex in np.linspace(p[4] - dm, p[4] + dm, k):
                for ny in np.linspace(p[5] - dm, p[5] + dm, k):
                    q = [p[0], p[1], cx, cy, ex, ny]; c = cost(q, dt, pts)[0]
                    if c < best[0]: best = (c, q)
            p = best[1]
            for s in np.linspace(p[0] * (1 - ds), p[0] * (1 + ds), k):
                for th in np.linspace(p[1] - dth, p[1] + dth, 5):
                    if abs(th) > math.radians(2.5): continue  # the maps are drawn north-up
                    q = [s, th, cx, cy, p[4], p[5]]; c = cost(q, dt, pts)[0]
                    if c < best[0]: best = (c, q)
    return best

def as_affine(p):
    """3x3 matrix M with [x, y, 1] @ M = [lat, lon]."""
    s, th, cx, cy, ex, ny = p; c, si = math.cos(th), math.sin(th)
    # u = x - cx, v = cy - y ; X = s*(c*u - si*v) + ex ; Y = s*(si*u + c*v) + ny
    def f(x, y):
        u = x - cx; v = cy - y
        X = s * (c * u - si * v) + ex; Y = s * (si * u + c * v) + ny
        return (LAT0 + Y / ML, LON0 + X / MO)
    P = np.array([[0, 0, 1], [1000, 0, 1], [0, 1000, 1]], float)
    L = np.array([f(0, 0), f(1000, 0), f(0, 1000)])
    return np.linalg.solve(P, L)

def from_affine(M):
    # estimate params from an existing affine (for checking)
    cx, cy = 1700.0, 930.0
    la, lo = np.array([cx, cy, 1]) @ M; la2, lo2 = np.array([cx + 100, cy, 1]) @ M
    dx = (lo2 - lo) * MO; dy = (la2 - la) * ML
    return [math.hypot(dx, dy) / 100, math.atan2(dy, dx), cx, cy, (lo - LON0) * MO, (la - LAT0) * ML]
