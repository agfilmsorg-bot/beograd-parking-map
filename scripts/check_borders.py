"""How much of each subzone outline runs along an OSM street (within 12 m)."""
import json, math
from pathlib import Path
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
ROOT = Path(__file__).resolve().parent.parent
LAT0, LON0 = 44.81, 20.46; MO = 111320 * math.cos(math.radians(LAT0)); ML = 111320
xy = lambda la, lo: ((lo - LON0) * MO, (la - LAT0) * ML)
osm = json.loads((ROOT / 'data/osm/streets.json').read_text(encoding='utf-8'))
G = json.loads((ROOT / 'data/geo.json').read_text(encoding='utf-8'))
lines = [LineString([xy(*rec['nodes'][r]) for r in refs if r in rec['nodes']]) for rec in osm.values() for refs in rec['ways'].values() if sum(r in rec['nodes'] for r in refs) > 1]
streets = unary_union(lines).buffer(12)
res = {}
for z, rings in G['outlines'].items():
    if not rings: continue
    edge = unary_union([LineString([xy(*q) for q in r]) for r in rings])
    on = edge.intersection(streets).length / edge.length
    res[z] = (round(on * 100), round(edge.length))
for z, (p, L) in sorted(res.items(), key=lambda kv: kv[1][0]):
    print(f'{z:7s} {p:3d}% on streets  ({L} m of border)')
