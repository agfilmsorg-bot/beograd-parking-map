// Independent street check, part 2: ask the built page's own answer function at every expected point.
// node ask.cjs site/index.html expect.json out.json
const fs = require('fs'), path = require('path');
const AUD = path.resolve(__dirname, '..', 'audit');
const {JSDOM, VirtualConsole} = require(path.join(AUD, 'node_modules', 'jsdom'));
const leaf = fs.readFileSync(path.join(AUD, 'node_modules', 'leaflet', 'dist', 'leaflet.js'), 'utf8');
const html = fs.readFileSync(process.argv[2], 'utf8').replace(/<script src="https:\/\/cdnjs[^"]+leaflet[^"]+"[^>]*><\/script>/, '<script>' + leaf + '</script>').replace(/<script src="https:\/\/cdn.jsdelivr[^"]+"[^>]*><\/script>/g, '').replace(/<link[^>]+>/g, '');
const E = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const page = z => new JSDOM(html, {runScripts: 'dangerously', url: 'https://x.test/?demo=' + encodeURIComponent(z), pretendToBeVisual: true, virtualConsole: new VirtualConsole(), beforeParse(w){
  w.localStorage.setItem('pz-lang', 'ru');
  w.HTMLCanvasElement.prototype.getContext = function(){ return new Proxy({}, {get: (t, k) => k === 'canvas' ? this : (() => {}), set: () => true}); };
  Object.defineProperty(w.navigator, 'geolocation', {value: {getCurrentPosition(){}, watchPosition(){ return 1; }}});}}).window;
// every point is asked with the permit of the subzone the list expects there: the page should say "можно"
const cls = r => r.k === 'ok' ? 'ok' : r.k === 'no' ? 'no:' + (r.z || '?') : r.k === 'warn' ? (r.none ? 'none' : r.listOnly ? 'signs' : 'warn') : '?';
const byZ = {}; E.points.forEach((p, i) => (byZ[p.zone] = byZ[p.zone] || []).push(i));
const out = new Array(E.points.length);
for (const [z, idx] of Object.entries(byZ)){
  const w = page(z === '-' ? '4.8' : z);
  if (!w.__pz) { idx.forEach(i => out[i] = '?'); continue; }
  idx.forEach(i => { const c = cls(w.__pz.check(E.points[i].p[0], E.points[i].p[1])); out[i] = z === '-' && c === 'ok' ? 'no:4.8' : c; });
  w.close();
}
fs.writeFileSync(process.argv[4], JSON.stringify(out));
console.log('asked', out.length);
process.exit(0);
