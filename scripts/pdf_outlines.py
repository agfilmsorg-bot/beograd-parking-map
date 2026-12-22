"""Trace each subzone's coloured area from the Parking servis PDF maps.

Needs: data/pdf/<zone>.pdf rendered to /tmp/pr2/<zone>.png (2624 px wide),
a georeference file (pixel -> lat/lon affine per map), data/geo.json (street pieces).
Writes data/pdf_outlines.json and overlay images in checks/.
"""
import cv2, numpy as np, json, sys, math
from pathlib import Path
from shapely.geometry import Polygon, MultiPolygon, LineString
from shapely.ops import unary_union
ROOT = Path(__file__).resolve().parent.parent
LAT0, LON0 = 44.81, 20.46
MO = 111320 * math.cos(math.radians(LAT0)); ML = 111320
def xy(la, lo): return ((lo - LON0) * MO, (la - LAT0) * ML)
def ll(x, y): return (LAT0 + y / ML, LON0 + x / MO)

def masks(im):
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV); H, S, V = [hsv[..., i].astype(int) for i in range(3)]
    m = {'A': (H >= 125) & (H <= 160) & (S > 60),
         '1': ((H <= 8) | (H >= 165)) & (S > 45) & (V > 120),
         '2': (H >= 18) & (H <= 34) & (S > 70) & (V > 180),
         '3': (H >= 45) & (H <= 80) & (S > 90),
         # B zones: white blocks crossed by grey zone streets
         'B': ((S < 14) & (V > 242)) | ((S < 18) & (V > 80) & (V < 200)),
         '4': (H >= 95) & (H <= 125) & (S > 90) & (V > 100)}
    out = {}
    for k, v in m.items():
        v = v.astype(np.uint8) * 255; v[:, :790] = 0; v[:280, 2080:] = 0; v[:60] = 0; v[1810:] = 0; v[:, 2560:] = 0
        out[k] = v
    return out

def group(z): return {'A': 'A', '1': '1', '2': '2', 'B': 'B', '3': '3', '4': '4'}[z[0]]

def main(georef_path, zones_wanted):
    geo = json.loads(Path(georef_path).read_text())
    D = json.loads((ROOT / 'data' / 'zones.json').read_text(encoding='utf-8'))
    G = json.loads((ROOT / 'data' / 'geo.json').read_text(encoding='utf-8'))
    segs = {}
    for s in G['segments']: segs.setdefault(s['z'], []).append(s['p'])
    shown = {p: [p] + [z for z in (D['zones'][p].get('permit') or {}).get('also', []) if z in D['zones']] for p in geo if p in D['zones']}
    out = json.loads((ROOT / 'data' / 'pdf_outlines.json').read_text()) if (ROOT / 'data' / 'pdf_outlines.json').exists() else {}
    report = {}
    for Z in zones_wanted:
        cands = [p for p in geo if p in shown and Z in shown[p]]
        cands.sort(key=lambda p: (p != Z, p))
        if not cands: report[Z] = 'no map shows it'; continue
        P = cands[0]
        M = np.array(geo[P]); A = M[:2, :]; b = M[2, :]; Ai = np.linalg.inv(A)
        topx = lambda la, lo: tuple(((np.array([la, lo]) - b) @ Ai).tolist())
        im = cv2.imread(f'/tmp/pr2/{P}.png'); g = group(Z)
        mk = masks(im)[g]
        if g == 'B':
            mk = cv2.morphologyEx(mk, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
            mk = cv2.morphologyEx(mk, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (45, 45)))
        mk = cv2.morphologyEx(mk, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
        cs, _ = cv2.findContours(mk, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        filled = np.zeros_like(mk); cv2.drawContours(filled, cs, -1, 255, -1)
        mk = filled
        mk = cv2.morphologyEx(mk, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
        n, lab = cv2.connectedComponents(mk)
        same = [z for z in shown[P] if group(z) == g and z in segs]
        h, w = mk.shape
        # rasterise each same-colour zone's streets in this map
        dist = {}
        hits = {}
        for z in same:
            r = np.full((h, w), 255, np.uint8)
            for p in segs[z]:
                pts = np.array([topx(*q) for q in p], np.int32)
                cv2.polylines(r, [pts], False, 0, 3)
            dist[z] = cv2.distanceTransform(r, cv2.DIST_L2, 5)
            on = (r == 0) & (lab > 0)
            hits[z] = np.bincount(lab[on], minlength=n)
        if Z not in hits: report[Z] = f'no streets of {Z} drawn'; continue
        comps = [c for c in range(1, n) if hits[Z][c] >= 20]
        keep = np.isin(lab, comps)
        others = [z for z in same if z != Z and any(hits[z][c] >= 20 for c in comps)]
        if others:
            dz = dist[Z]; do = np.min(np.stack([dist[z] for z in others]), axis=0)
            keep &= dz <= do
        km = keep.astype(np.uint8) * 255
        km = cv2.morphologyEx(km, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
        cs, _ = cv2.findContours(km, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        polys = []
        for c in cs:
            if cv2.contourArea(c) < 1500: continue
            pts = [ll(*xy(*(np.array([x, y, 1.0]) @ M))) for (x, y) in c[:, 0, :]]
            pg = Polygon([xy(*p) for p in pts]).buffer(0).buffer(8, join_style=1).buffer(-8, join_style=1).simplify(4)
            if pg.area > 3000: polys.append(pg)
        if not polys: report[Z] = 'nothing traced'; continue
        U = unary_union(polys)
        parts = list(U.geoms) if U.geom_type == 'MultiPolygon' else [U]
        out[Z] = {'map': P, 'rings': [[[round(a, 6), round(c, 6)] for a, c in (ll(x, y) for x, y in pg.exterior.coords)] for pg in parts]}
        # compare with the current outline
        old = G.get('outlines', {}).get(Z, [])
        Uo = unary_union([Polygon([xy(*q) for q in r]).buffer(0) for r in old]) if old else None
        iou = (U.intersection(Uo).area / U.union(Uo).area) if Uo is not None and not Uo.is_empty else 0
        report[Z] = {'map': P, 'parts': len(parts), 'area_ha': round(U.area / 1e4, 1), 'iou_old': round(iou, 2)}
        # overlay: PDF with traced outline (cyan) and the outline we had (magenta)
        vis = im.copy()
        if Uo is not None:
            for pg in (Uo.geoms if hasattr(Uo, 'geoms') else [Uo]):
                pts = np.array([topx(*ll(x, y)) for x, y in pg.exterior.coords], np.int32); cv2.polylines(vis, [pts], True, (200, 0, 200), 3)
        for pg in parts:
            pts = np.array([topx(*ll(x, y)) for x, y in pg.exterior.coords], np.int32)
            cv2.polylines(vis, [pts], True, (0, 0, 0), 7); cv2.polylines(vis, [pts], True, (255, 255, 0), 3)
        cv2.imwrite(str(ROOT / 'checks' / f'{Z}.jpg'), cv2.resize(vis[:, 780:2580], (900, 936)), [cv2.IMWRITE_JPEG_QUALITY, 70])
    (ROOT / 'data' / 'pdf_outlines.json').write_text(json.dumps(out, ensure_ascii=False))
    print(json.dumps(report, ensure_ascii=False, indent=0))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:])
