// full address audit of site/index.html: every OSM house on a listed street, every list range end, every street name
// address check of the built page (run by build.py after audit.cjs):
// every street is found by its Latin and Cyrillic name, both ends of every listed range find their row's subzone,
// every block row has houses on the map (or is a known exception), and how every OSM house on a listed street is answered
const fs=require('fs'), path=require('path');
const {JSDOM,VirtualConsole}=require(path.join(__dirname,'node_modules','jsdom'));
const R=path.join(__dirname,'..','..')+'/';
const leaf=fs.readFileSync(path.join(__dirname,'node_modules','leaflet','dist','leaflet.js'),'utf8');
let html=fs.readFileSync(R+'site/index.html','utf8');
html=html.replace(/<script src="https:\/\/cdnjs[^"]+leaflet[^"]+"[^>]*><\/script>/,'<script>'+leaf+'</script>').replace(/<script src="https:\/\/cdn.jsdelivr[^"]+"[^>]*><\/script>/g,'').replace(/<link[^>]+>/g,'');
const dom=new JSDOM(html,{runScripts:'dangerously',url:'https://x.test/',pretendToBeVisual:true,virtualConsole:new VirtualConsole(),beforeParse(w){
  w.HTMLCanvasElement.prototype.getContext=function(){return new Proxy({},{get:(t,k)=>k==='canvas'?this:(()=>{}),set:()=>true})};
  Object.defineProperty(w.navigator,'geolocation',{value:{getCurrentPosition:()=>{},watchPosition:()=>1}});
  w.localStorage.setItem('pz-lang','ru');}});
const w=dom.window, P=w.__pz, E=s=>w.eval(s);
const DATA=P.DATA, addrs=JSON.parse(fs.readFileSync(R+'data/osm/addresses.json','utf8'));
const out={streetsNotSuggested:[],rangeEnds:[],houses:{ok:0,none:[],blockNo:[],blockOut:[],blockEdge:[],far:[]}};
// 1) every street can be found by its Latin and Cyrillic name
for (const s of DATA.streets){ for (const q of [s.lat, s.cyr]){ if(!q) continue; const r=P.suggest(q); if(!r.some(x=>x===s)) out.streetsNotSuggested.push(q); } }
// 2) both ends of every listed range find that row's subzone
for (const s of DATA.streets) for (const e of s.entries) for (const r of (e.ranges||[])){
  for (const [n,l] of [[r[0],r[1]],[r[2]===null?r[0]:r[2], r[2]===null?r[1]:r[3]]]){
    const txt=String(n)+(l?'#'+l:'');
    const h={n:n,l:l||0,text:txt}; const zs=[...new Set(P.matchEntries(s.entries,h).map(x=>x.zone))];
    if(!zs.includes(e.zone)) out.rangeEnds.push([s.lat,e.raw,txt,zs.join('/')]);
  }
}
// 3) every OSM house on a listed street
const byCyr={}; DATA.streets.forEach(s=>{ if(s.cyr) byCyr[s.cyr.toLowerCase()]=s; });
const near=(z,la,lo)=>{ const zs=P.zonesAtLL(la,lo); return zs.includes(z); };
for (const [name,list] of Object.entries(addrs)){
  const s=byCyr[name.toLowerCase()]; if(!s) continue;
  for (const [num,la,lo] of list){
    const h=P.parseNum(num); if(!h) continue;
    const zs=[...new Set(P.matchEntries(s.entries,h).map(x=>x.zone))];
    const here=P.zonesAtLL(la,lo);
    if(zs.length){ out.houses.ok++;
      // matched zone(s) but the house stands inside another listed zone's shape and in none of the matched ones
      if(here.length && !zs.some(z=>here.includes(z))) out.houses.far.push([s.lat,num,zs.join('/'),here.join('/')]);
      continue; }
    const ed=[], bl=s.entries.filter(e=>e.note&&e.note.blok);
    const rec=[s.lat,num,here.join('/'), s.entries.map(e=>e.zone+':'+e.raw).join(' | ').slice(0,160)];
    if(ed.length) out.houses.blockEdge.push(rec); else if(bl.length) out.houses.blockOut.push(rec);
    else out.houses.none.push(rec);
  }
}
const B=JSON.parse(fs.readFileSync(R+'data/block_houses.json','utf8'));
const KNOWN=new Set(['Tošin Bunar|TOŠIN BUNAR (Blok 34)']);   // no house of this street stands in the block on the map; the page offers the block's subzone
out.blockRowsEmpty=Object.entries(B).filter(([k,v])=>!v.in.length&&!v.edge.length&&!KNOWN.has(k)).map(([k])=>k);
fs.writeFileSync(R+'data/address_audit.json',JSON.stringify(out,null,1));
console.log('streets not found by name',out.streetsNotSuggested.length,'| range ends failing',out.rangeEnds.length,'| houses ok',out.houses.ok,'none',out.houses.none.length,'blockOut',out.houses.blockOut.length,'blockEdge',out.houses.blockEdge.length,'zone mismatch',out.houses.far.length);
console.log('block rows without houses',out.blockRowsEmpty.length);
process.exit(out.streetsNotSuggested.length||out.rangeEnds.length||out.blockRowsEmpty.length?1:0);
