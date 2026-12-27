#!/usr/bin/env python3
"""Build data/zones.json and site/index.html from the Parking servis pages.

Usage:
  python3 scripts/build.py            # use saved pages in data/raw/
  python3 scripts/build.py --fetch    # download fresh pages first

Sources (JKP Parking servis, Beograd):
  https://www.parking-servis.co.rs/lat/pretraga-ulica
  https://www.parking-servis.co.rs/lat/mape-podzona
Standard library only.
"""
import html, json, re, sys, datetime, urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
SOURCES = {
    "streets": "https://www.parking-servis.co.rs/lat/pretraga-ulica",
    "permits": "https://www.parking-servis.co.rs/lat/mape-podzona",
}
FILES = {"streets": RAW / "pretraga-ulica.lat.html", "permits": RAW / "mape-podzona.lat.html"}
# time limits, prices and paid hours of each zone colour (data/zone_rules.json, typed by hand); the page is
# downloaded with the others only to notice when its rules text changes
RULES_URL = "https://www.parking-servis.co.rs/lat/zonski-sistem-parkiranja"
RULES_RAW = RAW / "zonski-sistem.lat.html"
RULES_P = ROOT / "data" / "zone_rules.json"
RULES_CHANGED = ROOT / "data" / "zone_rules_changed.txt"


def rules_text(page):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", page, flags=re.S)
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
    parts = []
    for start in ("Grad Beograd podeljen", "Na opštim parkiralištima"):
        a = t.find(start)
        if a < 0: return None
        b = t.find("Za parkiranje vozila osoba", a)
        parts.append(t[a:b if b > a else a + 1500].strip())
    return " | ".join(parts)


def load_rules():
    rules = json.loads(RULES_P.read_text(encoding="utf-8"))
    if RULES_RAW.exists():
        now = rules_text(RULES_RAW.read_text(encoding="utf-8", errors="replace"))
        if now is None:
            print("WARNING: the zone rules page layout changed; check data/zone_rules.json by hand")
            RULES_CHANGED.write_text("layout changed, rules text not found\n", encoding="utf-8")
        elif not rules.get("source_text"):
            rules["source_text"] = now      # first download: keep it as the baseline
            RULES_P.write_text(json.dumps(rules, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        elif now != rules["source_text"]:
            print("WARNING: the zone rules on parking-servis.co.rs changed; check data/zone_rules.json")
            RULES_CHANGED.write_text("Page text now:\n" + now + "\n\nText when the rules were typed:\n" + rules["source_text"] + "\n", encoding="utf-8")
    return {k: rules[k] for k in ("read", "source", "groups", "hours", "after_limit_wait_min", "tz", "clinic", "free_days") if k in rules}

COLORS = {"ljubičasta": "purple", "crvena": "red", "bela": "white",
          "žuta": "yellow", "zelena": "green", "plava": "blue"}

# Serbian Cyrillic alphabet order, used for house-number letters (12a, 12b...)
CYR_ORDER = "абвгдђежзијклљмнњопрстћуфхцчџш"
LAT2CYR_LETTER = {"A": "а", "B": "б", "V": "в", "G": "г", "D": "д", "Đ": "ђ", "E": "е", "Ž": "ж",
                  "Z": "з", "I": "и", "J": "ј", "K": "к", "L": "л", "M": "м", "N": "н", "O": "о",
                  "P": "п", "R": "р", "S": "с", "T": "т", "Ć": "ћ", "U": "у", "F": "ф", "H": "х",
                  "C": "ц", "Č": "ч", "Š": "ш"}
DIGRAPHS = {"LJ": "Љ", "NJ": "Њ", "DŽ": "Џ", "Lj": "Љ", "Nj": "Њ", "Dž": "Џ",
            "lj": "љ", "nj": "њ", "dž": "џ"}


def fetch():
    RAW.mkdir(parents=True, exist_ok=True)
    for k, url in SOURCES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "beograd-parking-zones-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            FILES[k].write_bytes(r.read())
        print("fetched", url)
    try:
        req = urllib.request.Request(RULES_URL, headers={"User-Agent": "beograd-parking-zones-build/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            RULES_RAW.write_bytes(r.read())
        print("fetched", RULES_URL)
    except Exception as e:
        print("WARNING: could not download the zone rules page:", e)


def lat2cyr(s):
    out, i = [], 0
    while i < len(s):
        two = s[i:i + 2]
        if two in DIGRAPHS:
            out.append(DIGRAPHS[two]); i += 2; continue
        ch = s[i]
        low = LAT2CYR_LETTER.get(ch.upper())
        if low is None:
            out.append(ch)
        else:
            out.append(low.upper() if ch.isupper() else low)
        i += 1
    return "".join(out)


SMALL = {"i", "od", "de", "na", "u", "ili", "pod"}


def titlecase(s):
    words = s.lower().split(" ")
    res = []
    for n, w in enumerate(words):
        if n > 0 and w in SMALL:
            res.append(w); continue
        res.append("-".join(p[:1].upper() + p[1:] for p in w.split("-")))
    return " ".join(res)


def letter_idx(ch):
    if not ch:
        return 0
    if ch.upper() == "C":  # house letters "a, b, c" written in Latin order: c = 3rd
        return 3
    return CYR_ORDER.index(LAT2CYR_LETTER[ch.upper()]) + 1


def code_cyr(code):
    return code.replace("A", "А").replace("B", "Б")


class Collector(HTMLParser):
    """Turns the page into a flat list of (tag, text, extra) events."""
    def __init__(self, tags):
        super().__init__(convert_charrefs=True)
        self.tags, self.stack, self.events, self.buf = tags, [], [], None
        self.cls = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "div":
            self.cls.append(a.get("class", ""))
        if tag in self.tags and self.buf is None:
            self.buf, self.cur, self.links = [], tag, []
        if tag == "a" and self.buf is not None and a.get("href"):
            self.links.append(a["href"])
        if tag == "div" and "table-td-row" in a.get("class", ""):
            self.events.append(("row", "", []))
        if tag == "strong" and self.buf is not None:
            self.buf.append("\u0001")

    def handle_endtag(self, tag):
        if tag == "strong" and self.buf is not None:
            self.buf.append("\u0002")
        if self.buf is not None and tag == self.cur:
            txt = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            self.events.append((tag, txt, self.links))
            self.buf = None
        if tag == "div" and self.cls:
            self.cls.pop()

    def handle_data(self, d):
        if self.buf is not None:
            self.buf.append(d)


RANGE_TOK = re.compile(r"^(\d+)([A-ZČĆŠŽĐ]?)(?:-(\d+)([A-ZČĆŠŽĐ]?))?$")


def parse_street(raw):
    s = raw.strip()
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", s)
    if m:
        name, q = m.group(1).strip(), m.group(2).strip()
    else:
        m2 = re.match(r"^(.*?)\s+(\d[\dA-Z\- ]*)$", s)
        if m2 and not m2.group(1).startswith("NOVA"):
            name, q = m2.group(1).strip(), m2.group(2).strip()
        else:
            name, q = s, ""
    entry = {"raw": raw}
    if not q:
        entry["all"] = True
        return name, entry
    if re.match(r"(?i)^blok\b", q):
        entry["note"] = {"blok": re.sub(r"(?i)^blok\s*", "", q)}
        return name, entry
    qn = re.sub(r"\s*-\s*", "-", q.upper())
    ranges, notes = [], []
    for tok in qn.split():
        mm = RANGE_TOK.match(tok)
        if mm:
            a, al, b, bl = mm.groups()
            ranges.append([int(a), letter_idx(al), int(b) if b else None, letter_idx(bl) if b else 0])
        elif tok == "BB":
            notes.append("bb")
        else:
            notes.append(tok)
    if ranges:
        entry["ranges"] = ranges
    if notes:
        entry["note"] = {"bb": True} if notes == ["bb"] else {"text": " ".join(notes).title()}
    if not ranges and not notes:
        entry["all"] = True
    return name, entry


def split_suffix(name):
    """'NJEGOŠEVA-ZEMUN' -> ('NJEGOŠEVA', 'ZEMUN')"""
    m = re.match(r"^(.*\S)-(ZEMUN|NOVI BEOGRAD|ČUKARICA|VOŽDOVAC|ZVEZDARA|PALILULA)$", name)
    return (m.group(1), m.group(2)) if m else (name, None)


def build_streets(text):
    c = Collector({"h4", "h5", "p"})
    c.feed(text)
    zones, streets, cur = {}, {}, None
    for tag, txt, _ in c.events:
        txt = txt.replace("\u0001", "").replace("\u0002", "")
        if tag == "h4":
            m = re.match(r"^(\S+) podzona (\S+)$", txt)
            if not m:
                continue
            color = COLORS[m.group(1).lower()]
            cur = m.group(2)
            zones[cur] = {"code": cur, "color": color, "limit": None, "extend": None, "streets": 0}
        elif tag == "p" and cur:
            m = re.match(r"Dozvoljeno zadržavanje (\d+|neograničeno)", txt)
            if m:
                zones[cur]["limit"] = None if m.group(1) == "neograničeno" else int(m.group(1))
                zones[cur]["unlimited"] = m.group(1) == "neograničeno"
            m = re.match(r"Produženo parkiranje (\d+)", txt)
            if m:
                zones[cur]["extend"] = int(m.group(1))
        elif tag == "h5" and cur:
            name, entry = parse_street(txt)
            entry["zone"] = cur
            zones[cur]["streets"] += 1
            base, suffix = split_suffix(name)
            key = name
            st = streets.setdefault(key, {
                "lat": titlecase(base) + (f" ({titlecase(suffix)})" if suffix else ""),
                "entries": []})
            st["cyr"] = lat2cyr(st["lat"])
            st["entries"].append(entry)
    return zones, streets


def build_permits(text):
    c = Collector({"div", "p"})
    # simpler: walk rows manually with regex on the table body
    rows = re.findall(r'<div class="table-td-row">(.*?)</div>\s*</div>\s*</div>', text, re.S)
    out = {}
    for row in rows:
        tds = re.findall(r'<div class="td">(.*?)</div>', row, re.S)
        if len(tds) < 2:
            continue
        title = html.unescape(re.sub(r"<[^>]+>", "", tds[0])).strip()
        code = title.split()[0]
        desc = html.unescape(re.sub(r"<[^>]+>", " ", tds[1]))
        desc = re.sub(r"\s+", " ", desc).strip()
        pdf = re.search(r'href="([^"]+\.pdf)"', row)
        after = desc.split("parking-mestima", 1)[-1]
        after = after.split("Preuzmite mapu")[0]
        codes = []
        for cc in re.findall(r"(?<![\d.])([AB]\.\d|\d\.\d+(?:\.\d+)?)(?![\d])", after):
            cc = cc.rstrip(".")
            if cc != code and cc not in codes:
                codes.append(cc)
        extra = re.findall(r"Ulic[ia] ([a-zčćšžđA-ZČĆŠŽĐ][^.,]*?)(?=[.,]|$)", after)
        out[code] = {"also": codes, "extra": [e.strip() for e in extra],
                     "text": desc.split("Preuzmite mapu")[0].strip(),
                     "map": pdf.group(1) if pdf else None}
    return out


def main():
    if "--fetch" in sys.argv:
        fetch()
    zones, streets = build_streets(FILES["streets"].read_text(encoding="utf-8"))
    permits = build_permits(FILES["permits"].read_text(encoding="utf-8"))
    for code, z in zones.items():
        p = permits.get(code)
        z["cyr"] = code_cyr(code)
        z["permit"] = {"also": p["also"], "extra": [{"lat": e, "cyr": lat2cyr(e)} for e in p["extra"]],
                       "text": p["text"]} if p else None
        z["map"] = p["map"] if p else None
    # a street named in a permit rule ("i u Ulici profesora Mihaila Đurića"): its subzone counts as valid for that permit
    fold_ = lambda t: re.sub(r"\s+", " ", t).strip().lower()
    for code, z in zones.items():
        for e in ((z.get("permit") or {}).get("extra") or []):
            for st in streets.values():
                if fold_(st["lat"]) == fold_(e["lat"]):
                    for en in st["entries"]:
                        if en["zone"] != code and en["zone"] not in z["permit"]["also"]:
                            z["permit"]["also"].append(en["zone"])
                            print(f"  permit {code}: also {en['zone']} by its street {st['lat']}")
    for p in permits:
        if p not in zones:
            print("warning: permit rule for unknown zone", p)
    st_list = sorted(streets.values(), key=lambda s: s["lat"])
    if len(zones) < 20 or len(st_list) < 300 or len(permits) < 15:
        sys.exit(f"Parsed too little ({len(zones)} zones, {len(st_list)} streets, {len(permits)} permit rules): "
                 "the Parking servis page layout probably changed. Nothing written.")
    data = {
        "updated": datetime.date.fromtimestamp(FILES["streets"].stat().st_mtime).isoformat(),
        "sources": SOURCES,
        "zones": zones,
        "streets": st_list,
        "rules": load_rules(),
    }
    if "--date" in sys.argv:
        data["updated"] = sys.argv[sys.argv.index("--date") + 1]
    (ROOT / "data" / "zones.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    # rows given by block ("Blok 33"): which house numbers stand in that block (OSM addresses + block outlines)
    bh_p = ROOT / "data" / "block_houses.json"
    if (ROOT / "data" / "osm" / "blocks.json").exists() and (ROOT / "data" / "osm" / "addresses.json").exists():
        try:
            sys.path.insert(0, str(ROOT / "scripts"))
            import block_houses
            block_houses.main()
        except Exception as ex:  # keep the last good file
            print("block_houses failed:", ex)
    if bh_p.exists():
        CYR = "абвгдђежзијклљмнњопрстћуфхцчџш"
        LATL = {"a": "а", "b": "б", "v": "в", "g": "г", "d": "д", "đ": "ђ", "e": "е", "ž": "ж", "z": "з", "i": "и", "j": "ј",
                "k": "к", "l": "л", "m": "м", "n": "н", "o": "о", "p": "п", "r": "р", "s": "с", "t": "т", "ć": "ћ", "u": "у",
                "f": "ф", "h": "х", "č": "ч", "š": "ш"}
        def parse_hn(x):  # same as build_geo.parse_hn and the page's parseNum, without shapely (weekly refresh has none)
            m = re.match(r"^\s*(\d+)\s*([^\d\s/,;\-]?)", x.lower())
            if not m:
                return None
            ch = m.group(2)
            li = 0
            if ch:
                if ch == "c":
                    li = 3
                else:
                    cy = LATL.get(ch, ch)
                    li = CYR.index(cy) + 1 if cy in CYR else 0
            return int(m.group(1)), li
        bh = json.loads(bh_p.read_text(encoding="utf-8"))
        for st in data["streets"]:
            for e in st["entries"]:
                v = bh.get(st["lat"] + "|" + e["raw"])
                if v is None or not (e.get("note") or {}).get("blok"):
                    continue
                e["houses"] = [list(h) for h in (parse_hn(x) for x in v["in"]) if h]
                e["edge"] = [list(h) for h in (parse_hn(x) for x in v["edge"]) if h]
    tpl = (ROOT / "src" / "template.html").read_text(encoding="utf-8")
    core = (ROOT / "src" / "search_core.js").read_text(encoding="utf-8")
    geo_p, base_p = ROOT / "data" / "geo.json", ROOT / "data" / "basemap.json"
    geo = geo_p.read_text(encoding="utf-8") if geo_p.exists() else '{"segments":[],"areas":{}}'
    base = base_p.read_text(encoding="utf-8") if base_p.exists() else "[]"
    import zoneinfo
    stamp = datetime.datetime.now(zoneinfo.ZoneInfo("Europe/Belgrade")).strftime("%d.%m %H:%M")
    page = (tpl.replace("/*__SEARCH__*/", core)
               .replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
               .replace("__GEO__", geo).replace("__BASE__", base).replace("__BUILD__", stamp))
    if "--pwa" in sys.argv:
        page = page.replace("<!--PWA-->", '<link rel="manifest" href="manifest.webmanifest">\n<link rel="apple-touch-icon" href="apple-touch-icon.png">\n<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">')
    (ROOT / "site").mkdir(exist_ok=True)
    (ROOT / "site" / "index.html").write_text(page, encoding="utf-8")
    # the same street, house and subzone data as a download: it is derived from OpenStreetMap, so it is
    # shared under the ODbL (linked from "Izvori i licence" on the site)
    baza = ('{"license":"ODbL-1.0","license_url":"https://opendatacommons.org/licenses/odbl/1-0/",'
            '"attribution":"Ulice i kucni brojevi: (c) OpenStreetMap contributors, ODbL. Podzone i spisak ulica: '
            'JKP Parking servis (parking-servis.co.rs), Resenje o opstim parkiralistima, Sl. list grada Beograda 44/2009.",'
            '"updated":' + json.dumps(data["updated"]) + ',"zones":' + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            + ',"geo":' + geo + '}')
    (ROOT / "site" / "baza.json").write_text(baza, encoding="utf-8")
    n_entries = sum(len(s["entries"]) for s in st_list)
    print(f"{len(zones)} zones, {len(st_list)} streets, {n_entries} entries, {len(permits)} permit rules")
    # full check of the built page against the list, for every permit (scripts/audit/audit.cjs)
    if "--no-audit" not in sys.argv:
        import shutil, subprocess
        aud = ROOT / "scripts" / "audit"
        if not shutil.which("node") or not (aud / "node_modules" / "jsdom").exists():
            print("audit skipped: run `npm install --no-bin-links` in scripts/audit once")
        else:
            r = subprocess.run(["node", str(aud / "audit.cjs")], cwd=ROOT)
            if r.returncode:
                sys.exit("audit found problems: see data/audit.json (or add a reviewed place to data/audit_known.json)")
            r = subprocess.run(["node", str(aud / "addresses.cjs")], cwd=ROOT)
            if r.returncode:
                sys.exit("address check found problems: see data/address_audit.json")
            # independent street check (scripts/indep): own list parser and OSM matching, then the page's answers
            ind = ROOT / "scripts" / "indep"; tmp = ROOT / "data" / "indep"; tmp.mkdir(exist_ok=True)
            for cmd in (["python3", "-I", str(ind / "expect.py"), str(tmp / "expect.json")],
                        ["node", str(ind / "ask.cjs"), str(ROOT / "site" / "index.html"), str(tmp / "expect.json"), str(tmp / "answers.json")],
                        ["python3", "-I", str(ind / "report.py"), str(tmp / "expect.json"), str(tmp / "answers.json"), str(tmp / "hard.json")]):
                if subprocess.run(cmd, cwd=ROOT).returncode:
                    sys.exit("independent street check failed to run: " + cmd[-2])
            known = {(k["zone"], k["raw"]): k["max_points"] for k in json.loads((ROOT / "data" / "indep_known.json").read_text(encoding="utf-8"))["rows"]}
            new = [h for h in json.loads((tmp / "hard.json").read_text(encoding="utf-8")) if h["points"] > known.get((h["zone"], h["raw"]), 0)]
            if new:
                for h in new: print("NEW DIFFERENCE", h["zone"], h["raw"], h["points"], h["answers"], h["at"])
                sys.exit("independent street check: new differences (see data/indep/hard.json, or add a reviewed row to data/indep_known.json)")


if __name__ == "__main__":
    main()
