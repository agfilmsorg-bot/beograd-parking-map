"""Draw each subzone's final outline (cyan) over its Parking servis map into checks/<zone>.jpg."""
import cv2, json, numpy as np
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
geo = json.loads((ROOT / 'data/pdf/georef.json').read_text())
G = json.loads((ROOT / 'data/geo.json').read_text(encoding='utf-8'))
pdfo = json.loads((ROOT / 'data/pdf_outlines.json').read_text())
for z, rings in G['outlines'].items():
    P = pdfo.get(z, {}).get('map') or (z if z in geo else None)
    if not P or P not in geo or not rings: continue
    M = np.array(geo[P]); A = M[:2]; b = M[2]; Ai = np.linalg.inv(A)
    im = cv2.imread(f'/tmp/pr2/{P}.png')
    for r in rings:
        pts = np.array([((np.array(q) - b) @ Ai) for q in r], np.int32)
        cv2.polylines(im, [pts], True, (0, 0, 0), 7); cv2.polylines(im, [pts], True, (255, 255, 0), 3)
    cv2.imwrite(str(ROOT / 'checks' / f'{z}.jpg'), cv2.resize(im[:, 780:2580], (900, 936)), [cv2.IMWRITE_JPEG_QUALITY, 70])
    print(z, 'on map', P)
