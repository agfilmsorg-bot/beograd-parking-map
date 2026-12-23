"""For list rows given by block ("Blok 33") instead of house numbers, find which
house numbers of that street stand in that block, from OSM addresses and block outlines.
Writes data/block_houses.json: {"<street lat>|<raw row>": {"in": [...], "edge": [...]}}
"in" = clearly inside the block, "edge" = within EDGE m of the block's outline (either side).
House numbers are kept as written in OSM, lower case, e.g. "35", "41a"."""
import json, sys
from pathlib import Path
from shapely.geometry import Polygon, Point
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_geo import ROOT, xy, fold, loose, RENAMED

EDGE = 12
EDGE_OUT = 30


def main():
    zones = json.loads((ROOT / "data" / "zones.json").read_text(encoding="utf-8"))
    adr = json.loads((ROOT / "data" / "osm" / "addresses.json").read_text(encoding="utf-8"))
    blocks = {}
    for nm, pts in json.loads((ROOT / "data" / "osm" / "blocks.json").read_text(encoding="utf-8")).items():
        blocks[fold(nm).replace("blok", "").replace(" ", "")] = Polygon([xy(*p) for p in pts]).buffer(0)
    adr_fold = {}
    for name, items in adr.items():
        adr_fold.setdefault(fold(name), []).extend(items)
        adr_fold.setdefault(loose(name).replace(" ", ""), []).extend(items)
    out, report = {}, []
    for st in zones["streets"]:
        for e in st["entries"]:
            b = (e.get("note") or {}).get("blok")
            if not b:
                continue
            blk = blocks.get(fold(b).replace(" ", ""))
            base = RENAMED.get((fold(st["lat"]), e["zone"] in ("3.18", "3.19", "3.20")), st["lat"])
            items = adr_fold.get(fold(base)) or adr_fold.get(loose(base).replace(" ", ""), [])
            key = st["lat"] + "|" + e["raw"]
            if blk is None or not items:
                report.append(f"{key}: {'block not in OSM' if blk is None else 'no OSM addresses'}")
                out[key] = {"in": [], "edge": []}
                continue
            inn, edge = set(), set()
            for hn, la, lo in items:
                p = Point(*xy(la, lo))
                d = blk.exterior.distance(p)
                hn = str(hn).strip().lower().replace(" ", "")
                # near the outline on either side, or a little outside it (a big building's point can sit in the
                # street): the block is not certain, the page offers the choice instead of saying "not in the block"
                if d <= EDGE or (not blk.contains(p) and d <= EDGE_OUT):
                    edge.add(hn)
                elif blk.contains(p):
                    inn.add(hn)
            inn -= edge
            out[key] = {"in": sorted(inn, key=lambda s: (int("".join(c for c in s if c.isdigit()) or 0), s)),
                        "edge": sorted(edge, key=lambda s: (int("".join(c for c in s if c.isdigit()) or 0), s))}
            if not inn and not edge:
                report.append(f"{key}: no OSM house of this street in the block")
    (ROOT / "data" / "block_houses.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(len(v["in"]) + len(v["edge"]) for v in out.values())
    print(f"{len(out)} block rows, {n} house numbers placed")
    for r in report:
        print("  -", r)


if __name__ == "__main__":
    main()
