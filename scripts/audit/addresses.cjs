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
// 3) every OSM house on a listed street, assigned to the listed street it stands on (a Zemun street of the same
//    name is its own list street "(Zemun)", or a twin the page warns about), then sorted by cause
const XY=(la,lo)=>[(lo-20.46)*111320*Math.cos(44.81*Math.PI/180),(la-44.81)*111320];
const segsBy={}; P.GEO.segments.forEach(g=>{(segsBy[g.s]=segsBy[g.s]||[]).push({z:g.z,p:g.p.map(q=>XY(q[0],q[1]))});});
const dSeg=(x,y,a,b)=>{const dx=b[0]-a[0],dy=b[1]-a[1],L=dx*dx+dy*dy||1;let t=((x-a[0])*dx+(y-a[1])*dy)/L;t=Math.max(0,Math.min(1,t));return Math.hypot(x-a[0]-t*dx,y-a[1]-t*dy);};
const dLine=(x,y,pp)=>{let d=1e9;for(let i=1;i<pp.length;i++)d=Math.min(d,dSeg(x,y,pp[i-1],pp[i]));return d;};
const variants={}; DATA.streets.forEach(s=>{ const b=(s.cyr||'').toLowerCase().replace(/\s*\(.*\)$/,''); (variants[b]=variants[b]||[]).push(s); });
const twins=P.GEO.twins||{};
const cat={ok:0,twin:0,beyondZone:0,listGap:[],blockOutside:0,farMatched:[],blockInsideListed:[],gapInsideZone:[]};
for (const [name,list] of Object.entries(addrs)){
  const vs=variants[name.toLowerCase().replace(/^зм?ај[ -]јовина$/,x=>x)]; if(!vs) continue;
  for (const [num,la,lo] of list){
    const h=P.parseNum(num); if(!h) continue;
    const [x,y]=XY(la,lo);
    // nearest variant by its drawn pieces
    let s=null, ds=1e9;
    for (const v of vs){ for (const g of (segsBy[v.lat]||[])){ const d=dLine(x,y,g.p); if(d<ds){ds=d;s=v;} } }
    if(!s) s=vs[0];
    const tw=twins[s.lat]; if(tw&&tw.zemun&&tw.zemun.split('|').includes(num.toLowerCase())&&ds>2000){cat.twin++;continue;}
    const zs=[...new Set(P.matchEntries(s.entries,h).map(x=>x.zone))];
    const here=P.zonesAtLL(la,lo);
    if(zs.length){
      const own=(segsBy[s.lat]||[]).filter(g=>zs.includes(g.z)), oth=(segsBy[s.lat]||[]).filter(g=>!zs.includes(g.z));
      const dOwn=Math.min(1e9,...own.map(g=>dLine(x,y,g.p))), dOth=Math.min(1e9,...oth.map(g=>dLine(x,y,g.p)));
      // a real mismatch: the house stands right on another subzone's piece of this street and far from its own
      if(dOwn>150&&dOth<30&&!(here.some(z=>zs.includes(z)))) cat.farMatched.push([s.lat,num,zs.join('/'),here.join('/'),Math.round(dOwn),Math.round(dOth)]);
      else cat.ok++;
      continue;
    }
    const bl=s.entries.filter(e=>e.note&&e.note.blok);
    if(bl.length){
      // outside every listed block: fine, unless it stands inside the shape of a subzone its block rows name
      // close to a block's edge: the page offers that block's subzone to choose
      if(bl.some(e=>(e.edge||[]).some(q=>q[0]===h.n&&(q[1]===h.l||h.l===0)))){cat.blockChoice=(cat.blockChoice||0)+1;continue;}
      const inside=here.filter(z=>bl.some(e=>e.zone===z));
      if(inside.length) cat.blockInsideListed.push([s.lat,num,inside.join('/')]); else cat.blockOutside++;
      continue;
    }
    const own=(segsBy[s.lat]||[]); const dAny=Math.min(1e9,...own.map(g=>dLine(x,y,g.p)));
    if(dAny>200) { cat.beyondZone++; continue; }       // same street, beyond the listed part
    if(here.some(z=>s.entries.some(e=>e.zone===z))) cat.gapInsideZone.push([s.lat,num,here.join('/')]);  // a number the list skips, inside the zone
    else cat.listGap.push([s.lat,num]);
  }
}
out.houses=cat;
const B=JSON.parse(fs.readFileSync(R+'data/block_houses.json','utf8'));
const KNOWN=new Set(['Tošin Bunar|TOŠIN BUNAR (Blok 34)']);   // no house of this street stands in the block on the map; the page offers the block's subzone
out.blockRowsEmpty=Object.entries(B).filter(([k,v])=>!v.in.length&&!v.edge.length&&!KNOWN.has(k)).map(([k])=>k);
fs.writeFileSync(R+'data/address_audit.json',JSON.stringify(out,null,1));
const c=out.houses;
console.log('адреса: улиц не найдено',out.streetsNotSuggested.length,'| концы диапазонов с ошибкой',out.rangeEnds.length,
 '| домов: верно',c.ok,'| тёзки в Земуне',c.twin,'| дальше платной части улицы',c.beyondZone,'| вне блоков из списка',c.blockOutside,'| у края блока, сайт предлагает выбор',c.blockChoice||0,
 '| номера, которых нет в списке',c.listGap.length+c.gapInsideZone.length,'(из них внутри зоны',c.gapInsideZone.length+')',
 '| ОШИБКИ: дом в чужой подзоне',c.farMatched.length,'| дом в блоке из списка, но не найден',c.blockInsideListed.length);
console.log('block rows without houses',out.blockRowsEmpty.length);
process.exit(out.streetsNotSuggested.length||out.rangeEnds.length||out.blockRowsEmpty.length||out.houses.farMatched.length||out.houses.blockInsideListed.length?1:0);
