const C2L = {"а":"a","б":"b","в":"v","г":"g","д":"d","ђ":"dj","е":"e","ж":"z","з":"z","и":"i","ј":"j","к":"k","л":"l","љ":"lj","м":"m","н":"n","њ":"nj","о":"o","п":"p","р":"r","с":"s","т":"t","ћ":"c","у":"u","ф":"f","х":"h","ц":"c","ч":"c","џ":"dz","ш":"s","й":"j","ы":"i","э":"e","ю":"ju","я":"ja","ё":"e","щ":"sc","ъ":"","ь":""};
function fold(s){
  s = s.toLowerCase().replace(/[а-яёђјљњћџ]/g, ch => (ch in C2L ? C2L[ch] : ch));
  s = s.replace(/dž/g,"dz").replace(/[čć]/g,"c").replace(/š/g,"s").replace(/ž/g,"z").replace(/đ/g,"dj");
  s = s.normalize("NFD").replace(/[\u0300-\u036f]/g,"");
  s = s.replace(/dj/g,"d").replace(/[^a-z0-9]+/g," ").trim();
  return s;
}
const STOP = new Set(["ulica","ul","beograd"]);
/* "loose" key: also forgives missing j (nj/lj typed as n/l, Russian spelling) and dž/dj */
const loose = s => fold(s).replace(/dz/g,"d").replace(/j/g,"").replace(/y/g,"i").replace(/x/g,"ks").replace(/w/g,"v").replace(/q/g,"k");
DATA.streets.forEach((s,i) => {
  s.i = i; s.key = fold(s.lat); s.lk = loose(s.lat); s.ltoks = s.lk.split(" ");
  s.zones = [...new Set(s.entries.map(e => e.zone))];
});
function lev(a, b){
  const m = a.length, n = b.length; if (!m) return n; if (!n) return m;
  let prev = Array.from({length:n+1}, (_,j) => j);
  for (let i = 1; i <= m; i++){
    const cur = [i];
    for (let j = 1; j <= n; j++) cur[j] = Math.min(prev[j]+1, cur[j-1]+1, prev[j-1] + (a[i-1] === b[j-1] ? 0 : 1));
    prev = cur;
  }
  return prev[n];
}
let lastQ = [];
function suggest(q){
  const qt = loose(q).split(" ").filter(x => x && !STOP.has(x));
  lastQ = qt;
  if (!qt.length) return [];
  const qk = qt.join(" ");
  const res = [];
  for (const s of DATA.streets){
    let score;
    if (s.lk.startsWith(qk)) score = 0;
    else if (qt.every(w => s.ltoks.some(tk => tk.startsWith(w)))) score = 1;
    else if (qk.length >= 2 && qt.every(w => s.lk.includes(w))) score = 2;
    else continue;
    res.push([score, s]);
  }
  if (!res.length && qk.length >= 4){
    const w = qt[qt.length-1], max = w.length >= 7 ? 2 : 1;
    const rest = qt.slice(0,-1);
    for (const s of DATA.streets){
      if (!rest.every(x => s.lk.includes(x))) continue;
      let best = 9;
      for (const tk of s.ltoks) for (const L of [w.length-1, w.length, w.length+1]) if (L > 0) best = Math.min(best, lev(w, tk.slice(0, L)));
      if (best <= max) res.push([3 + best, s]);
    }
  }
  res.sort((a,b) => a[0]-b[0] || a[1].key.localeCompare(b[1].key));
  return res.slice(0,8).map(r => r[1]);
}
function hl(name){
  return name.split(/(\s+)/).map(w => {
    const lw = loose(w);
    return lw && lastQ.some(q => lw.includes(q) || q.includes(lw) && lw.length > 2) ? `<b>${esc(w)}</b>` : esc(w);
  }).join("");
}

/* ---------- house numbers ---------- */
function parseNum(str){
  const m = String(str).trim().toLowerCase().match(/^(\d+)\s*([^\d\s\/\-]?)/);
  if (!m) return null;
  const ch = m[2];
  let li = 0;
  if (ch){
    if (ch === "c") li = 3;
    else { const cy = LAT_LETTER[ch] || ch; const k = CYR_ORDER.indexOf(cy); li = k >= 0 ? k+1 : 0; }
  }
  return {n:+m[1], l:li, text:m[1] + (ch||"")};
}
function inRange(r, h){
  const [a,al,b,bl] = r;
  if (b === null) return h.n === a && (al === 0 || h.l === al);
  if (a % 2 === b % 2 && h.n % 2 !== a % 2) return false;
  const lo = al === 0 ? h.n >= a : (h.n > a || (h.n === a && h.l >= al));
  const hi = bl === 0 ? h.n <= b : (h.n < b || (h.n === b && h.l <= bl));
  return lo && hi;
}
const matches = (e, h) => !!(e.all || (e.ranges || []).some(r => inRange(r, h)));
// "2-18" and "18A-22" both hold 18a; the entry that names 18A wins
// (only for a number with a letter: a plain "43" named as "1-43A" in one row and "43-73" in another stays a choice)
const exact = (e, h) => h.l > 0 && (e.ranges || []).some(r => (r[0] === h.n && r[1] > 0 && h.l >= r[1]) || (r[2] === h.n && r[3] > 0 && h.l <= r[3]));
// rows given by block: house numbers of this street that stand in the block (from the map), "12" also finds 12a
const inHouses = (list, h) => (list || []).some(p => p[0] === h.n && (p[1] === h.l || h.l === 0));
const blockRows = entries => entries.filter(e => e.note && e.note.blok);
/* a number or range named in the list wins; then the block the house stands in; then a whole-street row */
function matchEntries(entries, h){
  const all = entries.filter(e => e.all);
  const m = entries.filter(e => (e.ranges || []).some(r => inRange(r, h)));
  if (m.length){ const x = m.filter(e => exact(e, h)); return x.length ? x : m.concat(all); }
  const b = entries.filter(e => inHouses(e.houses, h));
  if (b.length) return b.concat(all);
  return all;
}
/* house close to a block's edge: can't tell the block for sure */
const edgeEntries = (entries, h) => entries.filter(e => inHouses(e.edge, h));
