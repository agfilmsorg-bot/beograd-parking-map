"""Each row of the street list against OSM, our drawing and the official map.

For every listed street (its OSM ways near the subzone), sample points every 10 m and record:
  drawn   - within 14 m of one of our street pieces of that subzone and street
  colour  - the official map (if georeferenced) colours the point as the subzone
Writes data/street_check.json; prints rows where the official map colours >= 40 m that we don't draw,
and 'all' rows where we draw under 60 % of the street near the zone.
"""
import json, math, sys
from pathlib import Path
from shapely.geometry import LineString, Point
from shapely.ops import unary_union
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_pdf as C
ROOT = Path(__file__).resolve().parent.parent
Z = json.loads((ROOT / 'data/zones.json').read_text(encoding='utf-8'))
O = json.loads((ROOT / 'data/osm/streets.json').read_text(encoding='utf-8'))
G = C.G
xy, ll = C.xy, C.ll

def main():
    samplers = {}
    segz = {}
    for s in G['segments']:
        segz.setdefault((s['z'], s['s']), []).append(LineString([xy(*c) for c in s['p']]))
    zonepts = {}
    for s in G['segments']:
        zonepts.setdefault(s['z'], []).extend(xy(*c) for c in s['p'])
    out = []
    for st in Z['streets']:
        rec = O.get(st['cyr'])
        for e in st['entries']:
            z = e['zone']
            if z not in zonepts: continue
            zp = unary_union([Point(p) for p in zonepts[z]]).convex_hull.buffer(400)
            ways = []
            if rec:
                for refs in rec['ways'].values():
                    pts = [xy(*rec['nodes'][r]) for r in refs if r in rec['nodes']]
                    if len(pts) > 1:
                        L = LineString(pts)
                        if L.intersects(zp): ways.append(L)
            mine = unary_union(segz.get((z, st['lat']), [])) if segz.get((z, st['lat'])) else None
            if z in C.geo and z not in samplers:
                try: samplers[z] = C.sampler(z)
                except Exception as ex: samplers[z] = None
            fr = samplers.get(z)
            tot = drawn = col = colnd = 0; where = None; runs = []; run = 0
            for L in ways:
                n = max(1, int(L.length // 10))
                for i in range(n + 1):
                    p = L.interpolate(i / n, normalized=True)
                    d = mine is not None and mine.distance(p) < 14
                    c = bool(fr) and fr(*ll(p.x, p.y)) > 0.3
                    tot += 10; drawn += 10 * d; col += 10 * c
                    if c and not d:
                        colnd += 10; run += 10
                        if run >= 40 and where is None: where = [round(float(v), 6) for v in ll(p.x, p.y)]
                    else: run = 0
            out.append({'z': z, 'street': st['lat'], 'row': e['raw'], 'all': bool(e.get('all')), 'osm_m': int(tot), 'drawn_m': int(drawn),
                        'pdf': z in C.geo, 'pdf_m': int(col), 'pdf_not_drawn_m': int(colnd), 'at': where})
    (ROOT / 'data' / 'street_check.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    for r in sorted(out, key=lambda r: -r['pdf_not_drawn_m']):
        if r['pdf_not_drawn_m'] >= 40: print('PDF>', r['z'], r['row'], '| osm', r['osm_m'], 'drawn', r['drawn_m'], 'pdf', r['pdf_m'], 'pdf-not-drawn', r['pdf_not_drawn_m'], r['at'])
    for r in out:
        if r['all'] and r['osm_m'] and r['drawn_m'] < .6 * r['osm_m'] and r['pdf_not_drawn_m'] < 40:
            print('ALL<', r['z'], r['row'], '| osm', r['osm_m'], 'drawn', r['drawn_m'], 'pdf' if r['pdf'] else 'no pdf', r['pdf_m'])
    for r in out:
        if not r['osm_m']: print('NO-OSM', r['z'], r['row'])

if __name__ == '__main__':
    main()
