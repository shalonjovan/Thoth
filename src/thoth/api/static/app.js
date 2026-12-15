/* Auth token (production deploys): ?token=... once, then stored locally. */
(function(){const q=new URLSearchParams(location.search).get('token'); if(q)localStorage.setItem('thoth_token',q);
const _f=window.fetch.bind(window);
window.fetch=async(u,o={})=>{const tok=localStorage.getItem('thoth_token'); if(tok){o.headers={...(o.headers||{}),'X-Thoth-Token':tok};} return _f(u,o);};})();
const EXAMPLES=["What was the CPI index and inflation for All India, Combined sector, in October 2026?",
"Inflation rate of India in 2025","What was food inflation in India in October 2026?",
"Compare Tamil Nadu and All India headline inflation for October 2026",
"Show the monthly CPI index for All India from January 2025 to October 2026",
"Which category sits directly above Rice in the CPI hierarchy?",
"Which CPI divisions have a statistically supported contemporaneous association with All India headline CPI?",
"What was CPI for Karnataka in October 2026?"];
const chips=document.getElementById('chips');
EXAMPLES.forEach(e=>{const b=document.createElement('button');b.textContent=e;b.onclick=()=>{document.getElementById('q').value=e;doAsk(false,false);};chips.appendChild(b);});
let lastQuestion="";
async function doAsk(yoy, acquire){
  const q=document.getElementById('q').value.trim(); if(!q)return; lastQuestion=q;
  const body={question:q}; body.context={}; if(yoy)body.context.measurement='YOY_INFLATION'; if(acquire)body.context.acquire_external=true;
  try{
    const r=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const j=await r.json(); renderAnswer(j);
  }catch(e){
    document.getElementById('result').classList.remove('hidden');
    const badge=document.getElementById('statusBadge'); badge.className='badge ABSTAIN'; badge.textContent='ERROR';
    document.getElementById('answerText').textContent='Request failed: '+e.message+' — is the API reachable at '+location.origin+'?';
  }
}
document.getElementById('askBtn').onclick=()=>doAsk(false,false);
document.getElementById('yoyBtn').onclick=()=>doAsk(true,false);
document.getElementById('extBtn').onclick=()=>doAsk(false,true);
document.getElementById('q').addEventListener('keydown',e=>{if(e.key==='Enter'&&(e.metaKey||e.ctrlKey))doAsk(false,false);});
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
/* answers arrive as plain text that may carry **emphasis**; render that
   safely (escape first) so users never see raw markdown asterisks. */
function answerHtml(s){
  return esc(s)
    .replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>')
    .replace(/(^|\n)[ \t]*[*\-][ \t]+/g,'$1• ');
}
function renderAnswer(j){
  document.getElementById('result').classList.remove('hidden');
  const badge=document.getElementById('statusBadge'); badge.className='badge '+(j.status||''); badge.textContent=j.status||'';
  document.getElementById('answerText').innerHTML=answerHtml(j.answer||'(no answer text)');
  const ev=j.evidence_bundle||{}, plan=j.plan||{}, parsed=j.parsed_query||{};
  document.getElementById('queryUsed').textContent=ev.query_summary||'—';
  document.getElementById('querySql').textContent=ev.query_sql_like||'—';
  document.getElementById('planPre').textContent=
    'intent: '+plan.intent+'\nperiod: '+(plan.period_start||'?')+' … '+(plan.period_end||'?')+
    '\noperations:\n- '+(plan.operations||[]).join('\n- ')+
    (plan.missing_datasets&&plan.missing_datasets.length?'\nmissing:\n- '+plan.missing_datasets.map(m=>m.reason).join('\n- '):'')+
    (plan.clarification_needed&&plan.clarification_needed.length?'\nclarifications:\n- '+plan.clarification_needed.join('\n- '):'');
  const obs=ev.observations||[];
  document.getElementById('evidenceDiv').innerHTML=obs.length?
    '<table><tr><th>Period</th><th>Value</th><th>Unit</th><th>Release</th><th>Observation ID</th></tr>'+
    obs.slice(0,60).map(o=>'<tr><td>'+esc(o.period||'')+'</td><td>'+esc(o.value)+'</td><td>'+esc(o.unit||'')+'</td><td>'+esc(o.release_status||'')+'</td><td><code>'+esc((o.observation_id||'').slice(0,12))+'…</code></td></tr>').join('')+
    (obs.length>60?'<tr><td colspan="5" class="muted">… '+(obs.length-60)+' more</td></tr>':'')+'</table>'
    :'<span class="muted">No observations (see plan / missing data).</span>';
  const revs=ev.source_revisions||[];
  if(revs.length){
    document.getElementById('evidenceDiv').innerHTML+='<p class="muted"><strong>Preserved source revision</strong> — pinned assignment fixture (as on 3 Dec 2026) and live source version kept side by side:</p>'+
      '<table><tr><th>Indicator</th><th>Period · geography</th><th>Fixture value</th><th>Live source value</th><th>Live fetched</th></tr>'+
      revs.map(r=>'<tr><td>'+esc(r.indicator)+'</td><td>'+esc(r.period)+' · '+esc(r.geography)+'</td><td>'+esc(r.fixture_value)+'</td><td>'+esc(r.live_value)+'</td><td>'+esc(r.live_publication_date||'—')+'</td></tr>').join('')+
      '</table>';
  }
  const ctx=ev.context||{};
  const rels=((ctx.releases||{}).releases)||[];
  const relCounts={}; rels.forEach(r=>{relCounts[r.status]=(relCounts[r.status]||0)+1;});
  const relSummary=rels.length
    ? rels.length+' vintage'+(rels.length===1?'':'s')+' · '+Object.entries(relCounts).map(([s,n])=>n+' '+s).join(', ')
    : '—';
  document.getElementById('calcDiv').innerHTML=
    '<ul>'+((ev.calculations||[]).map(c=>'<li>'+esc(c)+'</li>').join('')||'<li class="muted">—</li>')+'</ul>'+
    '<p class="muted">Graph version: <code>'+esc(ctx.graph_version||'—')+'</code> · Releases: '+esc(relSummary)+'</p>'+
    (rels.length?'<details><summary>Release vintages ('+rels.length+')</summary><pre>'+esc(rels.map(r=>r.source_release_id+' ('+r.status+')').join('\n'))+'</pre></details>':'');
  const ge=ev.graph_evidence||[];
  document.getElementById('graphDiv').innerHTML=ge.length?
    '<table><tr><th>Edge</th><th>Relation</th><th>Evidence status</th><th>Lag</th><th>Claim allowed</th></tr>'+
    ge.map(e=>'<tr><td>'+esc(e.source)+' → '+esc(e.target)+'</td><td>'+esc(e.relation_type)+'</td><td>'+esc(e.evidence_status||'structural')+'</td><td>'+esc(((e.properties||{}).lag||{}).value??'—')+'</td><td>'+esc(e.causal_claim_allowed)+'</td></tr>').join('')+'</table>'
    :'<span class="muted">No graph evidence used for this answer.</span>';
  const ext=ev.external_estimate, extCard=document.getElementById('externalCard');
  if(ext){extCard.classList.remove('hidden');
    document.getElementById('externalDiv').innerHTML='<p><b>'+esc(ext.value)+' '+esc(ext.unit||'')+'</b> — credibility '+esc(ext.credibility)+' / 1.00 · '+esc(ext.domains.length)+' independent sources</p><pre>'+esc(ext.domains.join(', '))+'</pre><p class="muted">External web estimate — lower credibility than official statistics. Stored separately, never merged into official data.</p>';}
  else extCard.classList.add('hidden');
  const cv=ev.claim_validation||{};
  document.getElementById('validDiv').innerHTML='<p>'+(cv.valid?'<span class="valid-ok">✓</span> Claim &amp; number validation passed':'<span class="valid-warn">⚠</span> Issues: '+esc((cv.issues||[]).join('; ')))+'</p>'+
    '<p class="muted">Parsed: intent='+esc(parsed.intent||'')+', measure='+esc(parsed.measurement||'')+', geography='+esc(parsed.geography_code||'')+', category='+esc(parsed.category_code||'')+', sector='+esc(parsed.sector||'')+'</p>';
  const _tr=ev.agent_trace; if(_tr&&_tr.length){document.getElementById('validDiv').innerHTML+='<p class="muted">Agent trace: '+_tr.map(s=>s.step+':'+(s.ok?'ok':'FAILED')).join(' · ')+'</p>';}
  const res=document.getElementById('result');
  if(res)res.scrollIntoView({behavior:'smooth',block:'start'});
}
/* ---------- tabs ---------- */
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('nav button').forEach(x=>x.classList.remove('active')); b.classList.add('active');
  ['ask','ontology','causal','unified','catalogue'].forEach(t=>document.getElementById('tab-'+t).classList.toggle('hidden',t!==b.dataset.tab));
  if(b.dataset.tab==='catalogue')loadCatalogue();
  if(['ontology','causal','unified'].includes(b.dataset.tab))loadGraph(b.dataset.tab);
});
document.getElementById('semJobBtn').onclick=async()=>{
  const st=document.getElementById('semJobStatus'); st.textContent='enqueueing…';
  const r=await fetch('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'semantic',params:{mode:'full',engine:'auto'}})});
  const j=await r.json(); st.textContent='job '+j.job_id+' queued';
  const iv=setInterval(async()=>{const s=await (await fetch('/jobs/'+j.job_id)).json();
    st.textContent='job '+j.job_id+': '+s.status+(s.result&&s.result.graph_version?' → '+s.result.graph_version:'');
    if(s.status==='done'||s.status==='failed'){clearInterval(iv); if(s.status==='done')loadGraph(currentTab());}},2000);
};
function currentTab(){const b=document.querySelector('nav button.active');return b?b.dataset.tab:'ask';}
async function loadCatalogue(){
  const j=await (await fetch('/catalogue')).json();
  document.getElementById('catDiv').innerHTML='<div class="cat-grid">'+
    j.datasets.map(c=>{
      const geos=c.geographies||[], cov=c.coverage||{};
      const official=String(c.official).toLowerCase()==='true';
      return '<article class="cat-item">'+
        '<div class="cat-top"><code class="cat-code">'+esc(c.dataset_code).replace(/_/g,'_<wbr>')+'</code>'+
          (official?'<span class="cat-official">Official</span>':'<span class="cat-candidate">Candidate</span>')+'</div>'+
        '<p class="cat-metric"><strong>'+Number(c.observations||0).toLocaleString('en-IN')+'</strong><span>observations</span></p>'+
        '<p class="cat-range">'+esc(cov.period_start||'—')+' — '+esc(cov.period_end||'—')+'</p>'+
        '<p class="cat-geos">'+esc(geos.slice(0,4).join(', '))+(geos.length>4?' +'+(geos.length-4)+' more':'')+'</p>'+
      '</article>';
    }).join('')+'</div>';
}
/* ---------- graph visualisation: 2D force-directed canvas graph ---------- */
const KIND_ORDER=['variable','indicator','category','geography','dataset','metric','unit','period'];
const KIND_COLOR={variable:'#2f6fdb',indicator:'#0f7a5a',category:'#7a4fd0',geography:'#c07a12',dataset:'#b9543a',metric:'#0e7c86',unit:'#7c8478',period:'#7c8478'};
const STATUS_COLOR={REJECTED:'#b4362e',ASSOCIATION_SUPPORTED:'#c4872a',CAUSAL_HYPOTHESIS:'#7a4fd0',CAUSAL_EFFECT_SUPPORTED:'#0f7a5a'};
const loaded={}, sims={};
async function loadGraph(kind){
  const host=document.querySelector('.graphHost[data-graph="'+kind+'"]');
  if(!loaded[kind])host.innerHTML='<div class="card"><p class="muted">Loading '+kind+' graph…</p></div>';
  const j=await (await fetch('/'+kind+'-graph')).json(); loaded[kind]=j;
  renderGraph(kind,j);
}
function stopSim(kind){const s=sims[kind]; if(s&&s.raf)cancelAnimationFrame(s.raf); if(s)s.raf=0;}

function renderGraph(kind,j){
  stopSim(kind);
  const host=document.querySelector('.graphHost[data-graph="'+kind+'"]');
  if(!j.available){host.innerHTML='<div class="card">'+esc(j.note||j.error||'unavailable')+'</div>';return;}
  const allNodes=j.nodes||[], allEdges=j.edges||[];
  const byId={}; allNodes.forEach(n=>byId[n.node_id]=n);
  const degree={}; allEdges.forEach(e=>{degree[e.source]=(degree[e.source]||0)+1;degree[e.target]=(degree[e.target]||0)+1;});
  const kinds=[...new Set(allNodes.map(n=>n.kind))].sort((a,b)=>KIND_ORDER.indexOf(a)-KIND_ORDER.indexOf(b));
  const legend=kinds.map(k=>'<span><span class="dot" style="background:'+(KIND_COLOR[k]||'#7c8478')+'"></span>'+esc(k)+'</span>').join('');
  const edgeLegend=kind==='ontology'?'':Object.entries(STATUS_COLOR).map(([s,c])=>'<span><span class="dot" style="background:'+c+'"></span>'+s+'</span>').join('');
  host.innerHTML='<div class="card"><h3>'+esc(kind)+' graph <small>version '+esc(j.version)+' · '+j.stats.nodes+' nodes · '+j.stats.edges+' edges'+(j.validation&&j.validation.valid===false?' · validation issues: '+esc((j.validation.unresolved_references||[]).length)+' unresolved':'')+'</small></h3>'+
    '<div class="toolbar">'+
    '<input id="gs-'+kind+'" placeholder="Search node… (Enter to focus)" size="30">'+
    '<select id="gf-'+kind+'"><option value="">All edge types</option>'+[...new Set(allEdges.map(e=>e.relation_type))].map(x=>'<option>'+esc(x)+'</option>').join('')+'</select>'+
    '<select id="gl-'+kind+'"><option value="0">All nodes</option><option value="800">Top 800 by degree</option><option value="300">Top 300 by degree</option><option value="120">Top 120 by degree</option></select>'+
    '<label class="muted">Link <input type="range" id="gll-'+kind+'" min="40" max="260" value="130"></label>'+
    '<label class="muted">Repel <input type="range" id="gr-'+kind+'" min="2000" max="60000" value="16000" step="1000"></label>'+
    '<label class="muted"><input type="checkbox" id="glab-'+kind+'" checked> Labels</label>'+
    '<button id="gpause-'+kind+'" class="btn secondary" style="padding:.3rem .7rem">Pause</button>'+
    '<button id="greset-'+kind+'" class="btn secondary" style="padding:.3rem .7rem">Reset layout</button>'+
    '<span class="muted">Drag nodes · drag background to pan · scroll to zoom · double-click resets view</span></div>'+
    '<div class="legend">'+legend+edgeLegend+'</div>'+
    '<div id="graphWrap" style="position:relative"><canvas id="gc-'+kind+'" style="width:100%;height:580px;display:block;cursor:grab;background:transparent"></canvas></div>'+
    '<div id="gdetail-'+kind+'" class="muted" style="margin-top:.5rem">No node selected.</div></div>';

  const label=id=>{const n=byId[id];return n?(n.label||id):id;};
  /* visible subset (top-N by degree) */
  function visibleSet(limit){
    if(!limit)return new Set(allNodes.map(n=>n.node_id));
    return new Set([...allNodes].sort((a,b)=>(degree[b.node_id]||0)-(degree[a.node_id]||0)).slice(0,limit).map(n=>n.node_id));
  }
  let vis=visibleSet(0);
  let nodes=allNodes.filter(n=>vis.has(n.node_id)).map(n=>({...n,x:0,y:0,vx:0,vy:0,pinned:false}));
  let nodeById={}; nodes.forEach(n=>nodeById[n.node_id]=n);
  let edges=allEdges.filter(e=>vis.has(e.source)&&vis.has(e.target));
  function initPositions(){
    const groups={}; nodes.forEach(n=>{(groups[n.kind]=groups[n.kind]||[]).push(n);});
    const ks=Object.keys(groups); const R=Math.max(160,26*Math.sqrt(nodes.length));
    ks.forEach((k,ki)=>{const cx=Math.cos(ki/ks.length*2*Math.PI)*R*0.55, cy=Math.sin(ki/ks.length*2*Math.PI)*R*0.55;
      groups[k].forEach((n,i)=>{const a=i*2.399963;const r=13*Math.sqrt(i+0.5);
        n.x=cx+Math.cos(a)*r;n.y=cy+Math.sin(a)*r;n.vx=0;n.vy=0;n.pinned=false;});});
  }
  initPositions();

  const canvas=document.getElementById('gc-'+kind), wrap=document.getElementById('graphWrap');
  const ctx=canvas.getContext('2d');
  const S={scale:0.6,tx:0,ty:0,running:true,spot:null,filter:'',labels:true,link:130,repel:16000,drag:null,pan:null};
  sims[kind]={raf:0,S};
  function fitView(){
    if(!nodes.length)return;
    let minx=1e18,miny=1e18,maxx=-1e18,maxy=-1e18;
    for(const n of nodes){minx=Math.min(minx,n.x);miny=Math.min(miny,n.y);maxx=Math.max(maxx,n.x);maxy=Math.max(maxy,n.y);}
    const w=wrap.clientWidth||1100,h=580,pad=50;
    const bw=Math.max(60,maxx-minx),bh=Math.max(60,maxy-miny);
    S.scale=Math.min(2.5,Math.min((w-pad*2)/bw,(h-pad*2)/bh));
    S.tx=w/2-(minx+maxx)/2*S.scale; S.ty=h/2-(miny+maxy)/2*S.scale;
  }
  function resize(){
    const dpr=window.devicePixelRatio||1, w=wrap.clientWidth||1100, h=580;
    canvas.width=w*dpr; canvas.height=h*dpr; canvas.style.height=h+'px';
    ctx.setTransform(dpr,0,0,dpr,0,0);
  }
  resize(); fitView();
  const radius=n=>3.5+Math.sqrt(degree[n.node_id]||0)*1.6;
  function edgeColor(e){return e.evidence_status?(STATUS_COLOR[e.evidence_status]||'#9aa394'):'#9aa394';}
  function step(){
    const link=S.link, cell=Math.max(link*0.9,60);
    const grid=new Map();
    for(const n of nodes){const k=Math.floor(n.x/cell)+':'+Math.floor(n.y/cell); if(!grid.has(k))grid.set(k,[]); grid.get(k).push(n);}
    const fx=new Map(), fy=new Map();
    nodes.forEach(n=>{fx.set(n,0);fy.set(n,0);});
    for(const n of nodes){
      const cx=Math.floor(n.x/cell), cy=Math.floor(n.y/cell);
      for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++){
        const bucket=grid.get((cx+dx)+':'+(cy+dy)); if(!bucket)continue;
        for(const m of bucket){ if(m===n)continue;
          let ddx=n.x-m.x, ddy=n.y-m.y; let d2=ddx*ddx+ddy*ddy;
          if(d2<1){ddx=Math.random()-0.5;ddy=Math.random()-0.5;d2=1;}
          const f=S.repel/d2, d=Math.sqrt(d2);
          fx.set(n,fx.get(n)+ddx/d*f); fy.set(n,fy.get(n)+ddy/d*f);
        }
      }
      fx.set(n,fx.get(n)-n.x*0.004); fy.set(n,fy.get(n)-n.y*0.004); /* gravity to centre */
    }
    for(const e of edges){
      const a=nodeById[e.source], b=nodeById[e.target]; if(!a||!b)continue;
      const dx=b.x-a.x, dy=b.y-a.y, d=Math.max(0.01,Math.hypot(dx,dy));
      const f=(d-link)/d*0.035;
      fx.set(a,fx.get(a)+dx*f); fy.set(a,fy.get(a)+dy*f);
      fx.set(b,fx.get(b)-dx*f); fy.set(b,fy.get(b)-dy*f);
    }
    for(const n of nodes){
      if(n.pinned)continue;
      n.vx=(n.vx+fx.get(n)*0.35)*0.82; n.vy=(n.vy+fy.get(n)*0.35)*0.82;
      const sp=Math.hypot(n.vx,n.vy); if(sp>14){n.vx*=14/sp;n.vy*=14/sp;}
      n.x=Math.max(-6000,Math.min(6000,n.x+n.vx)); n.y=Math.max(-6000,Math.min(6000,n.y+n.vy));
    }
  }
  function draw(){
    const w=wrap.clientWidth||1100, h=580;
    ctx.clearRect(0,0,w,h);
    ctx.save(); ctx.translate(S.tx,S.ty); ctx.scale(S.scale,S.scale);
    const spotEdges=S.spot?new Set(edges.filter(e=>e.source===S.spot||e.target===S.spot)):null;
    for(const e of edges){
      const a=nodeById[e.source], b=nodeById[e.target]; if(!a||!b)continue;
      const typeDim=S.filter&&e.relation_type!==S.filter;
      const spotDim=spotEdges&&!spotEdges.has(e);
      ctx.strokeStyle=edgeColor(e); ctx.globalAlpha=(typeDim||spotDim)?0.05:0.38;
      ctx.lineWidth=Math.min(3,Math.max(0.5,(spotEdges&&spotEdges.has(e)?2:1)/S.scale));
      ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
    }
    ctx.globalAlpha=1;
    for(const n of nodes){
      const spotDim=S.spot&&n.node_id!==S.spot&&!(S.spotNbrs&&S.spotNbrs.has(n.node_id));
      ctx.globalAlpha=spotDim?0.25:1;
      ctx.fillStyle=KIND_COLOR[n.kind]||'#7c8478'; ctx.beginPath(); ctx.arc(n.x,n.y,radius(n),0,7); ctx.fill();
      if(n.node_id===S.spot){ctx.strokeStyle='#0f4c3a';ctx.lineWidth=2/S.scale;ctx.beginPath();ctx.arc(n.x,n.y,radius(n)+3/S.scale,0,7);ctx.stroke();}
    }
    ctx.globalAlpha=1;
    if(S.labels){
      ctx.font=(11/S.scale)+'px system-ui'; ctx.fillStyle='#3a423b';
      for(const n of nodes){
        const labDeg=S.scale<0.35?30:(S.scale<0.7?14:8);
        const show=n.node_id===S.spot||nodes.length<=40||(degree[n.node_id]||0)>=labDeg||(S.scale>1.1&&(degree[n.node_id]||0)>=3);
        if(!show)continue;
        ctx.fillText((n.label||n.node_id).slice(0,44), n.x+radius(n)+3/S.scale, n.y+4/S.scale);
      }
    }
    ctx.restore();
  }
  function loop(){ if(S.running){step();} draw(); sims[kind].raf=requestAnimationFrame(loop); }
  sims[kind].raf=requestAnimationFrame(loop);
  clearInterval(sims[kind].iv);
  /* interactions */
  const toWorld=(mx,my)=>({x:(mx-S.tx)/S.scale,y:(my-S.ty)/S.scale});
  function hit(mx,my){
    let best=null,bd=1e9;
    for(const n of nodes){const sx=n.x*S.scale+S.tx, sy=n.y*S.scale+S.ty; const d=Math.hypot(sx-mx,sy-my); const r=Math.max(9,radius(n)*S.scale+3); if(d<r&&d<bd){bd=d;best=n;}}
    return best;
  }
  canvas.addEventListener('mousedown',ev=>{
    const r=canvas.getBoundingClientRect(), mx=ev.clientX-r.left, my=ev.clientY-r.top;
    const n=hit(mx,my);
    if(n){S.drag={n}; n.pinned=true; canvas.style.cursor='grabbing';}
    else{S.pan={mx,my,tx:S.tx,ty:S.ty}; canvas.style.cursor='grabbing';}
  });
  canvas.addEventListener('mousemove',ev=>{
    const r=canvas.getBoundingClientRect(), mx=ev.clientX-r.left, my=ev.clientY-r.top;
    if(S.drag){const w=toWorld(mx,my); S.drag.n.x=w.x; S.drag.n.y=w.y; S.drag.n.vx=0; S.drag.n.vy=0;}
    else if(S.pan){S.tx=S.pan.tx+(mx-S.pan.mx); S.ty=S.pan.ty+(my-S.pan.my);}
    else{canvas.style.cursor=hit(mx,my)?'pointer':'grab';}
  });
  window.addEventListener('mouseup',()=>{
    if(S.drag){S.drag.n.pinned=false; S.drag=null;}
    S.pan=null; canvas.style.cursor='grab';
  });
  canvas.addEventListener('wheel',ev=>{
    ev.preventDefault();
    const r=canvas.getBoundingClientRect(), mx=ev.clientX-r.left, my=ev.clientY-r.top;
    const before=toWorld(mx,my);
    S.scale=Math.min(4,Math.max(0.12,S.scale*(ev.deltaY<0?1.12:0.89)));
    const after=toWorld(mx,my); S.tx+=(after.x-before.x)*S.scale; S.ty+=(after.y-before.y)*S.scale;
  },{passive:false});
  canvas.addEventListener('dblclick',()=>fitView());
  canvas.addEventListener('click',ev=>{
    if(S.dragMoved)return;
    const r=canvas.getBoundingClientRect();
    const n=hit(ev.clientX-r.left,ev.clientY-r.top);
    selectNode(n?n.node_id:null);
  });
  canvas.addEventListener('mousedown',()=>{S.dragMoved=false;});
  canvas.addEventListener('mousemove',()=>{if(S.drag||S.pan)S.dragMoved=true;});
  function selectNode(id){
    S.spot=id;
    S.spotNbrs=new Set(id?edges.filter(e=>e.source===id||e.target===id).flatMap(e=>[e.source,e.target]):[]);
    const det=document.getElementById('gdetail-'+kind);
    if(!id){det.innerHTML='No node selected.';return;}
    const n=nodeById[id]||byId[id];
    const inc=allEdges.filter(e=>e.source===id||e.target===id);
    det.innerHTML='<b>'+esc(n.label||id)+'</b> <span class="muted">('+esc(id)+', kind='+esc(n.kind)+', degree '+(degree[id]||0)+')</span>'+
      '<pre>'+esc(JSON.stringify(n.properties||{},null,1))+'</pre><b>Edges ('+inc.length+')</b>'+
      '<table><tr><th>Source</th><th>Relation</th><th>Target</th><th>Status</th><th>Lag / scope</th></tr>'+
      inc.map(e=>'<tr><td>'+esc(label(e.source))+'</td><td>'+esc(e.relation_type)+'</td><td>'+esc(label(e.target))+'</td><td>'+esc(e.evidence_status||'structural')+'</td><td>'+esc((((e.properties||{}).lag||{}).value??'')+(((e.properties||{}).temporal_scope)?' · '+e.properties.temporal_scope:''))+'</td></tr>').join('')+'</table>';
  }
  /* controls */
  document.getElementById('gs-'+kind).addEventListener('keydown',ev=>{
    if(ev.key!=='Enter')return;
    const q=ev.target.value.toLowerCase();
    const hitNode=nodes.find(n=>(n.label||'').toLowerCase().includes(q)||n.node_id.toLowerCase().includes(q));
    if(hitNode){selectNode(hitNode.node_id);
      const w=wrap.clientWidth||1100; S.scale=Math.max(S.scale,0.9);
      S.tx=w/2-hitNode.x*S.scale; S.ty=290-hitNode.y*S.scale;}
  });
  document.getElementById('gf-'+kind).onchange=ev=>{S.filter=ev.target.value;};
  document.getElementById('gl-'+kind).onchange=ev=>{
    const lim=parseInt(ev.target.value||'0',10);
    vis=visibleSet(lim); S.spot=null;
    nodes=allNodes.filter(n=>vis.has(n.node_id)).map(n=>({...n,x:0,y:0,vx:0,vy:0,pinned:false}));
    nodeById={}; nodes.forEach(n=>nodeById[n.node_id]=n);
    edges=allEdges.filter(e=>vis.has(e.source)&&vis.has(e.target));
    initPositions(); fitView();
    document.getElementById('gdetail-'+kind).innerHTML='Showing '+nodes.length+' nodes · '+edges.length+' edges.';
  };
  document.getElementById('gll-'+kind).oninput=ev=>{S.link=+ev.target.value;};
  document.getElementById('gr-'+kind).oninput=ev=>{S.repel=+ev.target.value;};
  document.getElementById('glab-'+kind).onchange=ev=>{S.labels=ev.target.checked;};
  document.getElementById('gpause-'+kind).onclick=ev=>{S.running=!S.running; ev.target.textContent=S.running?'Pause':'Resume';};
  document.getElementById('greset-'+kind).onclick=()=>{initPositions(); fitView();};
  window.addEventListener('resize',resize);
}

/* header status pill: reflects GET /ready (public probe) */
(function(){const el=document.getElementById('sysStatus'); if(!el)return;
  const txt=el.querySelector('[data-sys="text"]');
  fetch('/ready').then(r=>r.json()).then(j=>{
    el.classList.add(j.ready?'ok':'down');
    if(txt)txt.textContent=j.ready?'All systems live':'Degraded — see /ready';
  }).catch(()=>{el.classList.add('down'); if(txt)txt.textContent='API unreachable';});
})();

/* hero stats: live counts from the catalogue */
(function(){
  const set=(id,v)=>{const el=document.getElementById(id); if(el&&v!=null)el.textContent=v;};
  const fmt=p=>{const m=/^(\d{4})-(\d{2})/.exec(p||''); if(!m)return p||'';
    return new Date(+m[1],+m[2]-1,1).toLocaleString('en',{month:'short'})+' '+m[1];};
  fetch('/catalogue').then(r=>r.json()).then(j=>{
    const ds=(j&&j.datasets)||[];
    const obs=ds.reduce((a,d)=>a+(Number(d.observations)||0),0);
    const starts=ds.map(d=>(d.coverage||{}).period_start).filter(Boolean).sort();
    const ends=ds.map(d=>(d.coverage||{}).period_end).filter(Boolean).sort();
    set('heroDatasets', ds.length);
    set('heroObs', obs.toLocaleString('en-IN'));
    if(starts.length&&ends.length) set('heroCoverage', fmt(starts[0])+' — '+fmt(ends[ends.length-1]));
  }).catch(()=>{});
})();

/* deep-link: #ontology / #causal / #unified / #catalogue / #ask opens that tab */
(function(){
  const tab=(location.hash||'').slice(1);
  if(['ontology','causal','unified','catalogue','ask'].includes(tab)){
    const btn=document.querySelector('nav button[data-tab="'+tab+'"]');
    if(btn)btn.click();
  }
})();
