"""Independent street check, part 3: compare the page's answers with the expected subzones."""
import json, math, sys
from collections import defaultdict, Counter
E = json.load(open(sys.argv[1])); A = json.load(open(sys.argv[2]))
P = E["points"]; rows = E["rows"]
LAT0 = 44.81; ML = 111320.0; MO = ML * math.cos(math.radians(LAT0))
xy = lambda p: ((p[1] - 20.46) * MO, (p[0] - LAT0) * ML)
G = defaultdict(list)
for i, p in enumerate(P):
    x, y = xy(p["p"]); G[(int(x // 30), int(y // 30))].append(i)
def near(i, r):
    x, y = xy(P[i]["p"]); out = []
    for gx in range(int(x // 30) - 1, int(x // 30) + 2):
        for gy in range(int(y // 30) - 1, int(y // 30) + 2):
            for j in G[(gx, gy)]:
                a, b = xy(P[j]["p"])
                if math.hypot(a - x, b - y) <= r: out.append(j)
    return out
res = Counter(); hard = defaultdict(list); soft = Counter()
for i, p in enumerate(P):
    got = A[i]
    if got == "ok": res["ok"] += 1; continue
    if got in ("warn", "signs"): res[got] += 1; soft[(rows[p["row"]]["zone"], rows[p["row"]]["raw"], got)] += 1; continue
    if got.startswith("no:") and any(P[j]["zone"] == got[3:] for j in near(i, 30)): res["crossing"] += 1; continue
    res["HARD " + ("no paid zone" if got == "none" else "other subzone")] += 1
    hard[p["row"]].append((p["kind"], p.get("n"), p["p"], got))
print("points", len(P), dict(res))
out = []
for rid, xs in sorted(hard.items(), key=lambda kv: -len(kv[1])):
    r = rows[rid]; c = Counter(g for _, _, _, g in xs)
    out.append({"zone": r["zone"], "raw": r["raw"], "points": len(xs), "answers": dict(c), "houses": sorted({n for k, n, _, _ in xs if n})[:12], "at": xs[0][2]})
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False, indent=0)
for o in out[:60]: print(o["zone"], "|", o["raw"], "|", o["points"], o["answers"], o["houses"], o["at"])
print("rows with hard differences", len(out))
