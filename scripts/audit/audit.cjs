// Full check of site/index.html against the official street list, for every permit.
//   node scripts/audit/audit.cjs            -> prints a summary, writes data/audit.json, exits 1 on new problems
// For every permit and every listed street piece within 400 m of the permit's zones, it asks the page's own
// check() at points every 20 m, 6 m to each side of the street:
//   * a street of another zone must never say "можно" (that could cost a fine)          -> problem
//   * a street of your zones should say "можно"; "проверь" near another street is fine     -> note
// It also walks the unlisted streets just outside each border (from the base map): never "можно".
// Places reviewed by hand are in data/audit_known.json and only listed, not failed on.
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const { JSDOM, VirtualConsole } = require(path.join(__dirname, 'node_modules', 'jsdom'));
const leaf = fs.readFileSync(path.join(__dirname, 'node_modules', 'leaflet', 'dist', 'leaflet.js'), 'utf8');
let html = fs.readFileSync(path.join(ROOT, 'site', 'index.html'), 'utf8');
html = html.replace(/<script src="https:\/\/cdnjs[^"]+leaflet[^"]+"[^>]*><\/script>/, '<script>' + leaf + '</script>')
           .replace(/<script src="https:\/\/cdn.jsdelivr[^"]+"[^>]*><\/script>/g, '').replace(/<link[^>]+>/g, '');
const D = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'zones.json'), 'utf8'));
const G = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'geo.json'), 'utf8'));
const BASE = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'basemap.json'), 'utf8'));
const KNOWN = fs.existsSync(path.join(ROOT, 'data', 'audit_known.json')) ? JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'audit_known.json'), 'utf8')).known : [];
const LAT0 = 44.81, LON0 = 20.46, ML = 111320, MO = 111320 * Math.cos(LAT0 * Math.PI / 180);
const XY = (la, lo) => [(lo - LON0) * MO, (la - LAT0) * ML], LL = (x, y) => [LAT0 + y / ML, LON0 + x / MO];
const CASES = fs.existsSync(path.join(ROOT, 'data', 'audit_cases.json')) ? JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'audit_cases.json'), 'utf8')).cases : [];
const only = process.argv[2] ? process.argv[2].split(',') : Object.keys(D.zones);
const isKnown = (permit, la, lo) => KNOWN.find(k => (!k.permits || k.permits.includes(permit)) && Math.hypot(...((a, b) => [a[0] - b[0], a[1] - b[1]])(XY(la, lo), XY(k.at[0], k.at[1]))) <= (k.r || 40));
function pageFor(z){
  const st = D.streets.find(s => s.entries.some(e => e.zone === z));
  const vc = new VirtualConsole(); vc.on('jsdomError', e => console.log('page error', e.message));
  const dom = new JSDOM(html, {runScripts: 'dangerously', url: 'https://x.test/', pretendToBeVisual: true, virtualConsole: vc, beforeParse(w){
    w.HTMLCanvasElement.prototype.getContext = function(){ return new Proxy({}, {get: (t, k) => k === 'canvas' ? this : (() => {}), set: () => true}); };
    w.localStorage.setItem('pz-lang', 'ru'); w.localStorage.setItem('pz-permit', JSON.stringify({zone: z, street: st ? st.lat : 'x', num: ''}));
  }});
  return dom;
}
function walk(pts, step, off, fn){
  const P = pts.map(p => XY(p[0], p[1]));
  for (let i = 1; i < P.length; i++){
    const [x0, y0] = P[i-1], [x1, y1] = P[i], L = Math.hypot(x1 - x0, y1 - y0); if (L < 1) continue;
    const nx = -(y1 - y0) / L, ny = (x1 - x0) / L;
    for (let d = step / 2; d < L; d += step){
      const x = x0 + (x1 - x0) * d / L, y = y0 + (y1 - y0) * d / L;
      for (const o of off) fn(...LL(x + nx * o, y + ny * o));
    }
  }
}
// every listed street edge, for distance tests
const EDGES = [];
G.segments.forEach(sg => { const P = sg.p.map(q => XY(q[0], q[1])); for (let i = 1; i < P.length; i++){ const [ax, ay] = P[i-1], [bx, by] = P[i];
  EDGES.push({z: sg.z, ax, ay, bx, by, cx: (ax + bx) / 2, cy: (ay + by) / 2, h: Math.abs(bx - ax) / 2, k: Math.abs(by - ay) / 2}); } });
const nearListed = (x, y, lim = 35, only) => EDGES.some(e => (!only || only(e.z)) && Math.abs(e.cx - x) < e.h + lim && Math.abs(e.cy - y) < e.k + lim && segD(x, y, e) < lim);
function segD(x, y, e){ const dx = e.bx - e.ax, dy = e.by - e.ay, L = dx * dx + dy * dy; let t = L ? ((x - e.ax) * dx + (y - e.ay) * dy) / L : 0; t = Math.max(0, Math.min(1, t));
  return Math.hypot(e.ax + dx * t - x, e.ay + dy * t - y); }
const res = {}, problems = [];
let points = 0;
for (const z of only){
  const dom = pageFor(z), pz = dom.window.__pz;
  const V = new Set([z, ...((D.zones[z].permit || {}).also || [])]);
  // permit's zone outlines, to limit the walk
  const near = [];
  V.forEach(v => (G.outlines[v] || []).forEach(r => r.forEach(q => near.push(XY(q[0], q[1])))));
  const close = (la, lo, lim) => { const [x, y] = XY(la, lo); return near.some(([a, b]) => Math.abs(a - x) < lim && Math.abs(b - y) < lim); };
  const r = {bad: [], miss: 0, okOwn: 0, own: 0, other: 0, outside: 0};
  for (const s of G.segments){
    const own = V.has(s.z);
    if (!own && !s.p.some(q => close(q[0], q[1], 400))) continue;
    walk(s.p, 20, [-6, 6], (la, lo) => {
      const v = pz.check(la, lo, 10); points++;
      if (own){ r.own++; if (v.k === 'ok') r.okOwn++; else if (v.k === 'no') r.miss++; }
      else { r.other++; const [x, y] = XY(la, lo); if (v.k === 'ok' && !nearListed(x, y, 12, q => V.has(q))) r.bad.push({kind: 'другая зона: ' + s.z, street: s.s, at: [+la.toFixed(6), +lo.toFixed(6)], says: v.sub}); }
    });
  }
  // unlisted streets just outside the borders: base-map lines within 120 m of an outline and >35 m from any listed piece (closer ones are the same street's other carriageway)
  for (const line of BASE){
    const pts = []; for (let i = 0; i < line.length; i += 2) pts.push([line[i], line[i+1]]);
    if (!pts.some(q => close(q[0], q[1], 120))) continue;
    walk(pts, 25, [0], (la, lo) => {
      const [x, y] = XY(la, lo); if (nearListed(x, y)) return;
      const v = pz.check(la, lo, 10); points++; r.outside++;
      if (v.k === 'ok' && !pz.zonesAtLL(la, lo).some(q => V.has(q))) r.bad.push({kind: 'улица не из списка', street: '', at: [+la.toFixed(6), +lo.toFixed(6)], says: v.sub});
    });
  }
  CASES.filter(c => c.permit === z).forEach(c => {
    const v = pz.check(c.at[0], c.at[1], 10);
    const ok = c.free ? v.k === 'ok' : v.k !== 'ok';
    if (!ok) r.bad.push({kind: 'тест: ' + c.name, street: '', at: c.at, says: v.k + ' ' + v.sub});
    r.cases = (r.cases || 0) + 1;
  });
  const fresh = r.bad.filter(b => !isKnown(z, b.at[0], b.at[1]));
  res[z] = {own_points: r.own, own_ok: r.okOwn, own_no: r.miss, other_points: r.other, outside_points: r.outside, cases: r.cases || 0, problems: fresh.length, known: r.bad.length - fresh.length, examples: fresh.slice(0, 20)};
  fresh.forEach(b => problems.push({permit: z, ...b}));
  console.log(`${z.padEnd(6)} своих точек ${r.own} (можно ${r.okOwn}, нельзя ${r.miss}), чужих ${r.other}, вне списка ${r.outside}: проблем ${fresh.length}${r.bad.length - fresh.length ? ', известных ' + (r.bad.length - fresh.length) : ''}`);
  dom.window.close();
}
// address search: fixed addresses must give exactly the expected subzones; and a house of a listed
// street that stands inside one of that street's subzones (block rows included) must get an answer
{
  const ADDR = fs.existsSync(path.join(ROOT, 'data', 'audit_cases.json')) ? (JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'audit_cases.json'), 'utf8')).addresses || []) : [];
  const dom = pageFor(Object.keys(D.zones)[0]), pz = dom.window.__pz;
  ADDR.forEach(c => {
    const st = pz.DATA.streets.find(s => s.lat === c.street), h = pz.parseNum(c.num);
    const got = st && h ? [...new Set(pz.matchEntries(st.entries, h).map(e => e.zone))].sort() : [];
    if (got.join(',') !== [...c.zones].sort().join(',')) problems.push({permit: '-', kind: 'адрес: ' + c.street + ' ' + c.num, street: c.street, at: [0, 0], says: 'сайт: ' + (got.join(',') || 'нет в списке') + ', нужно ' + c.zones.join(',')});
  });
  // every block row must place at least one house, except rows reviewed by hand
  let blockHouses = 0;
  pz.DATA.streets.forEach(st => st.entries.forEach(e => { if (e.note && e.note.blok){ blockHouses += (e.houses || []).length; } }));
  console.log(`адреса: ${ADDR.length} проверено, домов в блоках ${blockHouses}`);
  if (ADDR.length && blockHouses < 500) problems.push({permit: '-', kind: 'дома в блоках', street: '', at: [0, 0], says: 'только ' + blockHouses + ' домов привязано к блокам'});
  dom.window.close();
}
// speed: the zones are drawn once per permit and zooming only switches layers, so the map never freezes,
// and no extra canvas piles up on the map
{
  const hook = '<script>(function(){const M=L.map;L.map=function(){const m=M.apply(this,arguments);window.__map=m;return m};})();</script>';
  const h2 = html.replace(leaf + '</script>', leaf + '</script>' + hook);
  for (const z of ['3.17', '4.2', '1.2']){
    const st = D.streets.find(s => s.entries.some(e => e.zone === z));
    const dom = new JSDOM(h2, {runScripts: 'dangerously', url: 'https://x.test/', pretendToBeVisual: true, virtualConsole: new VirtualConsole(), beforeParse(w){
      w.HTMLCanvasElement.prototype.getContext = function(){ return new Proxy({}, {get: (t, k) => k === 'canvas' ? this : (() => {}), set: () => true}); };
      w.localStorage.setItem('pz-lang', 'ru'); w.localStorage.setItem('pz-permit', JSON.stringify({zone: z, street: st.lat, num: ''}));
    }});
    const w = dom.window, m = w.__map; if (!m){ problems.push({permit: z, kind: 'скорость', street: '', at: [0, 0], says: 'карта не найдена'}); continue; }
    const canv = () => w.document.querySelectorAll('canvas').length, c0 = canv();
    let worst = 0;
    for (const zm of [14.4, 15.3, 16.2, 14.1, 15.6, 16.4, 13.7]){ const t = Date.now(); m.setZoom(zm, {animate: false}); worst = Math.max(worst, Date.now() - t); }
    console.log(`скорость ${z}: самый долгий зум ${worst} мс, canvas ${c0} -> ${canv()}`);
    if (worst > 1000) problems.push({permit: z, kind: 'скорость', street: '', at: [0, 0], says: 'зум занял ' + worst + ' мс'});
    if (canv() !== c0) problems.push({permit: z, kind: 'canvas', street: '', at: [0, 0], says: 'canvas ' + c0 + ' -> ' + canv()});
    w.close();
  }
}
// listed street pieces left out of the drawing (data/clipped_parts.json): the page must not say "no paid zone" there,
// since the list puts them in a paid subzone. Reviewed places in data/audit_known.json (permits ["*"]) are only listed.
const gaps = [];
{
  const CP = fs.existsSync(path.join(ROOT, 'data', 'clipped_parts.json')) ? JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'clipped_parts.json'), 'utf8')).parts : [];
  const anyZ = Object.keys(D.zones).find(z => !CP.some(c => c.z === z)) || Object.keys(D.zones)[0];
  const w = pageFor(anyZ).window;
  const byStreet = {};
  // parts reviewed as past the last listed house number (data/hand/edges.json listed_review): no paid zone is right there
  const HE = fs.existsSync(path.join(ROOT, 'data', 'hand', 'edges.json')) ? JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'hand', 'edges.json'), 'utf8')) : {};
  const BEY = ((HE.listed_review || {}).parts || []).filter(x => x.verdict === 'beyond').map(x => x.p.map(q => XY(q[0], q[1])));
  const nearBeyond = (la, lo) => { const [px, py] = XY(la, lo); return BEY.some(P => P.some((q, i) => i && segD(px, py, P[i-1], q) < 15)); };
  const segD = (px, py, a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], L2 = dx * dx + dy * dy || 1, t = Math.max(0, Math.min(1, ((px - a[0]) * dx + (py - a[1]) * dy) / L2)); return Math.hypot(px - a[0] - t * dx, py - a[1] - t * dy); };
  CP.forEach(c => walk(c.p, 20, [0], (la, lo) => {
    const r = w.__pz.check(la, lo); points++;
    if (r.k === 'warn' && r.none){
      const k = c.z + ' ' + c.s; const known = isKnown('*', la, lo) || nearBeyond(la, lo);
      (byStreet[k] = byStreet[k] || {zone: c.z, street: c.s, m: 0, known: 0, at: [+la.toFixed(6), +lo.toFixed(6)]});
      byStreet[k].m += 20; if (known) byStreet[k].known += 20;
    }
  }));
  const AK = fs.existsSync(path.join(ROOT, 'data', 'audit_known.json')) ? JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'audit_known.json'), 'utf8')) : {};
  const reviewed = new Set((AK.listed_no_zone || []).map(r => r.zone + ' ' + r.street));
  Object.values(byStreet).forEach(g => { g.reviewed = reviewed.has(g.zone + ' ' + g.street); gaps.push(g); if (!g.reviewed && g.m - g.known >= 40) problems.push({permit: '-', kind: 'улица из списка без платной зоны', street: g.street + ' (' + g.zone + ')', at: g.at, says: 'сайт: «Платной зоны нет» на ~' + (g.m - g.known) + ' м'}); });
}
fs.writeFileSync(path.join(ROOT, 'data', 'audit.json'), JSON.stringify({points, permits: res, problems, listed_no_zone: gaps}, null, 1));
console.log(`checked ${points} points for ${only.length} permits; problems: ${problems.length}`);
process.exit(problems.length ? 1 : 0);
