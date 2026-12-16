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
let lastQuestion="", asking=false;
function setAsking(on){
  asking=on;
  const status=document.getElementById('askStatus'), card=document.querySelector('.ask-card');
  if(status)status.classList.toggle('hidden',!on);
  if(card)card.setAttribute('aria-busy',on?'true':'false');
  ['askBtn','yoyBtn','extBtn'].forEach(id=>{const b=document.getElementById(id); if(b)b.disabled=on;});
  document.querySelectorAll('#chips button').forEach(b=>{b.disabled=on;});
}
async function doAsk(yoy, acquire){
  const q=document.getElementById('q').value.trim(); if(!q||asking)return; lastQuestion=q;
  const body={question:q}; body.context={}; if(yoy)body.context.measurement='YOY_INFLATION'; if(acquire)body.context.acquire_external=true;
  setAsking(true);
  try{
    const r=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const j=await r.json(); renderAnswer(j);
  }catch(e){
    document.getElementById('result').classList.remove('hidden');
    const badge=document.getElementById('statusBadge'); badge.className='badge ABSTAIN'; badge.textContent='ERROR';
    document.getElementById('answerText').textContent='Request failed: '+e.message+' — is the API reachable at '+location.origin+'?';
  }finally{
    setAsking(false);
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
/* ---------- per-question layer trace ---------- */
const TRACE_ORDER=['layer3','layer2','layer1','validation'];
const TRACE_META={
  layer3:{num:'01',name:'Layer 3',sub:'Understand & plan'},
  layer2:{num:'02',name:'Layer 2',sub:'Semantics & graph'},
  layer1:{num:'03',name:'Layer 1',sub:'Data & observations'},
  validation:{num:'04',name:'Validation',sub:'Claims & status'}
};
const TRACE_FIELD_LABEL={dataset:'Dataset',indicator:'Indicator',indicator_label:'Indicator',
  category:'Category',category_name:'Category',sector:'Sector',unit:'Unit',geography:'Geography',
  period_start:'From',period_end:'To',periods:'Periods',observations:'Observations',
  filters:'Filters',operations:'Operations',intent:'Intent',measurement:'Measure',
  primary_dataset:'Primary dataset',missing_datasets:'Missing data',
  semantic_traversal_required:'Graph traversal',clarification_needed:'Clarification',
  valid:'Valid',issues:'Issues',status:'Status',ms:'Duration (ms)',error:'Error',
  loaded_nodes:'Loaded nodes',selected:'Selected',selected_name:'Selected name',
  parent:'Parent',level:'Level',edges:'Edges',relations:'Relations',
  numbers_checked:'Numbers checked',ambiguities:'Ambiguities'};
const TRACE_STATUS_RANK={error:3,warn:2,info:1,ok:0};
function traceWorstStatus(events){
  let worst='ok';
  (events||[]).forEach(e=>{
    const s=(e&&e.status)||'info';
    if((TRACE_STATUS_RANK[s]??1)>(TRACE_STATUS_RANK[worst]??0))worst=s;
  });
  return events&&events.length?worst:'info';
}
function traceScalar(value){
  if(value===null||value===undefined||value==='')return '';
  if(typeof value==='boolean')return value?'yes':'no';
  if(Array.isArray(value))return value.slice(0,6).map(traceScalar).filter(Boolean).join(', ')+(value.length>6?' +'+(value.length-6)+' more':'');
  if(typeof value==='object')return JSON.stringify(value);
  return String(value);
}
function traceSummary(event){
  const d=(event&&event.detail)||{};
  if(event.step==='question')return d.question||'';
  if(event.layer==='layer1'){
    const bits=[d.dataset,d.observations!=null?d.observations+' obs':'',d.periods?traceScalar(d.periods):''];
    return bits.filter(Boolean).join(' · ');
  }
  if(event.step==='understood')return [d.intent,d.measurement||d.indicator,d.geography].filter(Boolean).join(' · ');
  if(event.step==='plan')return [d.primary_dataset,d.operations&&d.operations.length+' operations'].filter(Boolean).join(' · ');
  if(event.step==='semantic_variable')return [d.indicator_label||d.indicator,d.category_name||d.category].filter(Boolean).join(' · ');
  if(event.step==='ontology_node')return d.loaded_nodes!=null?d.loaded_nodes+' ontology nodes':'';
  if(event.step==='graph_evidence')return [d.edges+' edges',d.relations?traceScalar(d.relations):''].filter(Boolean).join(' · ');
  if(event.step==='claim_validation')return d.valid?'passed':'issues found';
  if(event.step==='terminal')return d.status||'';
  if(String(event.step||'').startsWith('agent:')){
    if(d.error)return String(d.error).slice(0,80);
    return d.ok===false?'failed':'ok'+(d.ms!=null?' · '+d.ms+' ms':'');
  }
  return Object.keys(d).slice(0,3).map(k=>traceScalar(d[k])).filter(Boolean).join(' · ');
}
function traceRows(event){
  const d=(event&&event.detail)||{};
  const rows=[];
  Object.keys(d).forEach(key=>{
    if(rows.length>=10)return;
    const value=d[key];
    if(value===null||value===undefined||value==='')return;
    if(key==='filters'&&value&&typeof value==='object'){
      Object.keys(value).forEach(f=>{
        if(rows.length<10&&value[f]!==null&&value[f]!==undefined&&value[f]!=='')
          rows.push(['Filter · '+f,traceScalar(value[f])]);
      });
      return;
    }
    if(key==='question')return;
    rows.push([TRACE_FIELD_LABEL[key]||key,traceScalar(value)]);
  });
  return rows;
}
function traceNodeLabel(id){
  const parts=String(id||'').split(':');
  const code=parts[parts.length-1];
  const kind=parts.length>1?parts[parts.length-2]:'node';
  return kind+' · '+code;
}
function traceEventHtml(event){
  const status=(event&&event.status)||'info';
  const rows=traceRows(event);
  const refs=(event&&event.refs)||{};
  const ids=[];
  (Array.isArray(refs.nodes)?refs.nodes:[]).forEach(id=>{if(id&&!ids.includes(id))ids.push(id);});
  if(refs.dataset){const ds='cpt:dataset:'+refs.dataset; if(!ids.includes(ds))ids.unshift(ds);}
  const actions=ids.slice(0,5).map(id=>
    '<button type="button" class="trace-node-btn" data-ontology-node="'+esc(id)+'" aria-label="View '+esc(traceNodeLabel(id))+' in the ontology graph">View '+esc(traceNodeLabel(id))+'</button>').join('');
  const detail=rows.length?'<dl class="trace-kv">'+rows.map(([k,v])=>
    '<div><dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd></div>').join('')+'</dl>':'';
  return '<li class="trace-event" data-status="'+esc(status)+'">'+
    '<span class="trace-event-dot" data-status="'+esc(status)+'" aria-hidden="true"></span>'+
    '<div class="trace-event-body">'+
      '<p class="trace-event-head"><strong>'+esc(event.title||event.step||'Step')+'</strong>'+
        '<span class="trace-event-status" data-status="'+esc(status)+'">'+esc(status)+'</span></p>'+
      '<p class="trace-event-summary">'+esc(traceSummary(event)||'—')+'</p>'+
      detail+
      (actions?'<div class="trace-actions">'+actions+'</div>':'')+
    '</div></li>';
}
function renderTrace(trace){
  const card=document.getElementById('traceCard'), host=document.getElementById('traceSteps');
  if(!card||!host)return;
  try{
    if(!Array.isArray(trace)||!trace.length){card.classList.add('hidden');host.innerHTML='';return;}
    const grouped={}; TRACE_ORDER.forEach(k=>grouped[k]=[]);
    trace.forEach(event=>{if(event&&grouped[event.layer])grouped[event.layer].push(event);});
    host.innerHTML=TRACE_ORDER.map(layer=>{
      const events=grouped[layer], meta=TRACE_META[layer], status=traceWorstStatus(events);
      const hints=[...new Set(events.filter(e=>e.step!=='question').map(traceSummary).filter(Boolean))].slice(0,2).join(' · ');
      const count=events.length?events.length+' step'+(events.length===1?'':'s'):'no steps';
      return '<li class="trace-step" data-status="'+status+'">'+
        '<details class="trace-layer">'+
          '<summary>'+
            '<span class="trace-num">'+meta.num+'</span>'+
            '<span class="trace-step-copy"><strong>'+meta.name+'</strong><small>'+meta.sub+'</small></span>'+
            '<span class="trace-step-hint"><span class="trace-hint-text" title="'+esc(hints||'Nothing recorded')+'">'+(hints?esc(hints):'Nothing recorded')+'</span>'+
              '<span class="trace-count">'+esc(count)+'</span></span>'+
            '<span class="trace-dot" data-status="'+status+'" aria-hidden="true"></span>'+
            '<span class="visually-hidden">Layer status: '+esc(status)+'</span>'+
            '<span class="trace-chevron" aria-hidden="true"></span>'+
          '</summary>'+
          '<div class="trace-events">'+(events.length?events.map(traceEventHtml).join(''):'<p class="trace-empty">No steps recorded for this layer.</p>')+'</div>'+
        '</details></li>';
    }).join('');
    card.classList.remove('hidden');
  }catch(e){
    card.classList.add('hidden'); host.innerHTML='';
  }
}
async function focusOntologyNode(nodeId){
  const tabBtn=document.querySelector('nav button[data-tab="ontology"]');
  if(tabBtn)tabBtn.click();
  for(let i=0;i<60&&!document.getElementById('gs-ontology');i++){
    await new Promise(resolve=>setTimeout(resolve,50));
  }
  const input=document.getElementById('gs-ontology');
  if(!input)return;
  const applySearch=()=>{
    input.value=nodeId;
    input.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
  };
  applySearch();
  await new Promise(resolve=>setTimeout(resolve,80));
  const sim=sims.ontology;
  if(sim&&sim.S&&sim.S.spot!==nodeId){
    const limit=document.getElementById('gl-ontology');
    if(limit&&limit.value!=='0'){
      limit.value='0';
      limit.dispatchEvent(new Event('change'));
      applySearch();
    }
  }
  input.focus({preventScroll:true});
  const host=document.querySelector('.graphHost[data-graph="ontology"]');
  if(host)host.scrollIntoView({behavior:'smooth',block:'start'});
}
document.getElementById('traceSteps')?.addEventListener('click',event=>{
  const btn=event.target.closest('[data-ontology-node]');
  if(btn)focusOntologyNode(btn.dataset.ontologyNode);
});
function renderAnswer(j){
  document.getElementById('result').classList.remove('hidden');
  const badge=document.getElementById('statusBadge'); badge.className='badge '+(j.status||''); badge.textContent=j.status||'';
  document.getElementById('answerText').innerHTML=answerHtml(j.answer||'(no answer text)');
  renderTrace(j.layer_trace);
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
function stopSim(kind){
  const s=sims[kind]; if(!s)return;
  if(s.raf)cancelAnimationFrame(s.raf); s.raf=0;
  if(s.cleanup){s.cleanup(); s.cleanup=null;}
}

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
  host.innerHTML='<div class="card graph-card"><h3>'+esc(kind)+' graph <small>version '+esc(j.version)+' · '+j.stats.nodes+' nodes · '+j.stats.edges+' edges'+(j.validation&&j.validation.valid===false?' · validation issues: '+esc((j.validation.unresolved_references||[]).length)+' unresolved':'')+'</small></h3>'+
    '<div class="toolbar">'+
    '<input id="gs-'+kind+'" placeholder="Search node… (Enter to focus)" size="30">'+
    '<select id="gf-'+kind+'"><option value="">All edge types</option>'+[...new Set(allEdges.map(e=>e.relation_type))].map(x=>'<option>'+esc(x)+'</option>').join('')+'</select>'+
    '<select id="gl-'+kind+'"><option value="0">All nodes</option><option value="800">Top 800 by degree</option><option value="300">Top 300 by degree</option><option value="120">Top 120 by degree</option></select>'+
    '<label class="muted">Link <input type="range" id="gll-'+kind+'" min="40" max="300" value="140"></label>'+
    '<label class="muted">Repel <input type="range" id="gr-'+kind+'" min="20000" max="600000" value="180000" step="10000"></label>'+
    '<label class="muted"><input type="checkbox" id="glab-'+kind+'" checked> Labels</label>'+
    '<button id="gpause-'+kind+'" class="btn secondary" style="padding:.3rem .7rem">Pause</button>'+
    '<button id="greset-'+kind+'" class="btn secondary" style="padding:.3rem .7rem">Reset layout</button>'+
    '<button id="gfs-'+kind+'" class="btn secondary graph-fullscreen-btn" type="button" aria-pressed="false" title="View graph in full screen"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg><span>Full screen</span></button>'+
    '<span class="muted">Drag nodes · drag background to pan · scroll to zoom · double-click resets view</span></div>'+
    '<div class="legend">'+legend+edgeLegend+'</div>'+
    '<div class="graph-wrap" id="graphWrap-'+kind+'"><canvas id="gc-'+kind+'"></canvas></div>'+
    '<div id="gdetail-'+kind+'" class="muted graph-detail" role="region" aria-label="Selected node details" tabindex="0">No node selected.</div></div>';

  const label=id=>{const n=byId[id];return n?(n.label||id):id;};
  /* visible subset (top-N by degree) */
  function visibleSet(limit){
    if(!limit)return new Set(allNodes.map(n=>n.node_id));
    return new Set([...allNodes].sort((a,b)=>(degree[b.node_id]||0)-(degree[a.node_id]||0)).slice(0,limit).map(n=>n.node_id));
  }
  let vis=visibleSet(0);
  const liveNodes=list=>list.map((n,i)=>({...n,x:0,y:0,vx:0,vy:0,pinned:false,_i:i}));
  let nodes=liveNodes(allNodes.filter(n=>vis.has(n.node_id)));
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

  const card=host.querySelector('.graph-card');
  const canvas=document.getElementById('gc-'+kind), wrap=card.querySelector('.graph-wrap');
  const ctx=canvas.getContext('2d');
  const DEFAULT_LINK=140, DEFAULT_REPEL=180000;
  const S={scale:0.6,tx:0,ty:0,running:true,spot:null,filter:'',labels:true,link:DEFAULT_LINK,repel:DEFAULT_REPEL,drag:null,pan:null,settled:false,still:0,userView:false,alpha:1};
  sims[kind]={raf:0,S};
  function fitView(){
    if(!nodes.length)return;
    let minx=1e18,miny=1e18,maxx=-1e18,maxy=-1e18;
    for(const n of nodes){minx=Math.min(minx,n.x);miny=Math.min(miny,n.y);maxx=Math.max(maxx,n.x);maxy=Math.max(maxy,n.y);}
    const w=wrap.clientWidth||1100,h=wrap.clientHeight||580,pad=50;
    const bw=Math.max(60,maxx-minx),bh=Math.max(60,maxy-miny);
    S.scale=Math.min(2.5,Math.min((w-pad*2)/bw,(h-pad*2)/bh));
    S.tx=w/2-(minx+maxx)/2*S.scale; S.ty=h/2-(miny+maxy)/2*S.scale;
  }
  let previousSize=null;
  function resize(){
    const dpr=window.devicePixelRatio||1, w=wrap.clientWidth||1100, h=wrap.clientHeight||580;
    if(previousSize&&S.userView){
      S.tx+=(w-previousSize.width)/2;
      S.ty+=(h-previousSize.height)/2;
    }
    previousSize={width:w,height:h};
    canvas.width=Math.max(1,Math.round(w*dpr)); canvas.height=Math.max(1,Math.round(h*dpr));
    ctx.setTransform(dpr,0,0,dpr,0,0);
  }
  resize(); fitView();
  const radius=n=>3.5+Math.sqrt(degree[n.node_id]||0)*1.6;
  function edgeColor(e){return e.evidence_status?(STATUS_COLOR[e.evidence_status]||'#9aa394'):'#9aa394';}
  function wake(level){
    S.settled=false; S.still=0;
    S.alpha=Math.max(S.alpha||0, level==null?1:level);
  }
  function step(){
    const link=S.link, cell=Math.max(link*1.4,100), cutoff=cell;
    const grid=new Map();
    for(const n of nodes){const k=Math.floor(n.x/cell)+':'+Math.floor(n.y/cell); if(!grid.has(k))grid.set(k,[]); grid.get(k).push(n);}
    const fx=new Map(), fy=new Map();
    nodes.forEach(n=>{fx.set(n,0);fy.set(n,0);});
    /* Repulsion acts once per unordered pair and tapers smoothly to zero at
       the grid cutoff, so cells never snap forces across bucket boundaries. */
    for(const n of nodes){
      const cx=Math.floor(n.x/cell), cy=Math.floor(n.y/cell);
      for(let dx=-1;dx<=1;dx++)for(let dy=-1;dy<=1;dy++){
        const bucket=grid.get((cx+dx)+':'+(cy+dy)); if(!bucket)continue;
        for(const m of bucket){ if(m._i<=n._i)continue;
          let ddx=n.x-m.x, ddy=n.y-m.y; let d2=ddx*ddx+ddy*ddy;
          if(d2<1){const a=((n._i||0)-(m._i||0))||1; ddx=a*0.5+0.25; ddy=0.75; d2=ddx*ddx+ddy*ddy;}
          const d=Math.sqrt(d2); if(d>=cutoff)continue;
          const f=Math.min(60,S.repel/Math.max(d2,225)*(1-d/cutoff));
          const ux=ddx/d*f, uy=ddy/d*f;
          fx.set(n,fx.get(n)+ux); fy.set(n,fy.get(n)+uy);
          fx.set(m,fx.get(m)-ux); fy.set(m,fy.get(m)-uy);
        }
      }
    }
    for(const n of nodes){fx.set(n,fx.get(n)-n.x*0.006); fy.set(n,fy.get(n)-n.y*0.006);/* gravity to centre */}
    for(const e of edges){
      const a=nodeById[e.source], b=nodeById[e.target]; if(!a||!b)continue;
      const dx=b.x-a.x, dy=b.y-a.y, d=Math.max(0.01,Math.hypot(dx,dy));
      const f=(d-link)/d*0.035;
      fx.set(a,fx.get(a)+dx*f); fy.set(a,fy.get(a)+dy*f);
      fx.set(b,fx.get(b)-dx*f); fy.set(b,fy.get(b)-dy*f);
    }
    let maxSp=0;
    for(const n of nodes){
      if(n.pinned)continue;
      n.vx=(n.vx+fx.get(n)*0.32*S.alpha)*0.68; n.vy=(n.vy+fy.get(n)*0.32*S.alpha)*0.68;
      let sp=Math.hypot(n.vx,n.vy);
      if(sp>10){n.vx*=10/sp;n.vy*=10/sp;sp=10;}
      if(sp<0.02){n.vx=0;n.vy=0;sp=0;}
      n.x=Math.max(-6000,Math.min(6000,n.x+n.vx)); n.y=Math.max(-6000,Math.min(6000,n.y+n.vy));
      if(sp>maxSp)maxSp=sp;
    }
    /* Cool the layout like a standard force simulation: forces fade out over
       ~115 ticks and the graph freezes instead of jittering forever. */
    if(S.drag){S.still=0; S.alpha=Math.max(S.alpha,0.35);}
    else{
      S.alpha*=0.97;
      if(S.alpha<0.03){S.alpha=0; S.settled=true; if(!S.userView)fitView();}
      else if(maxSp<0.2){S.still++; if(S.still>30){S.alpha=0; S.settled=true; if(!S.userView)fitView();}}
      else S.still=0;
    }
  }
  function draw(){
    const w=wrap.clientWidth||1100, h=wrap.clientHeight||580;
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
  function loop(){ if(S.running&&!S.settled){step();} draw(); sims[kind].raf=requestAnimationFrame(loop); }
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
    S.userView=true;
    if(n){wake(0.45); S.drag={n}; n.pinned=true; canvas.style.cursor='grabbing';}
    else{S.pan={mx,my,tx:S.tx,ty:S.ty}; canvas.style.cursor='grabbing';}
  });
  canvas.addEventListener('mousemove',ev=>{
    const r=canvas.getBoundingClientRect(), mx=ev.clientX-r.left, my=ev.clientY-r.top;
    if(S.drag){const w=toWorld(mx,my); S.drag.n.x=w.x; S.drag.n.y=w.y; S.drag.n.vx=0; S.drag.n.vy=0; wake(0.35);}
    else if(S.pan){S.tx=S.pan.tx+(mx-S.pan.mx); S.ty=S.pan.ty+(my-S.pan.my);}
    else{canvas.style.cursor=hit(mx,my)?'pointer':'grab';}
  });
  const onMouseUp=()=>{
    if(S.drag){S.drag.n.pinned=false; S.drag=null; wake(0.25);}
    S.pan=null; canvas.style.cursor='grab';
  };
  window.addEventListener('mouseup',onMouseUp);
  canvas.addEventListener('wheel',ev=>{
    ev.preventDefault(); S.userView=true;
    const r=canvas.getBoundingClientRect(), mx=ev.clientX-r.left, my=ev.clientY-r.top;
    const before=toWorld(mx,my);
    S.scale=Math.min(4,Math.max(0.12,S.scale*(ev.deltaY<0?1.12:0.89)));
    const after=toWorld(mx,my); S.tx+=(after.x-before.x)*S.scale; S.ty+=(after.y-before.y)*S.scale;
  },{passive:false});
  canvas.addEventListener('dblclick',()=>{S.userView=false; fitView();});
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
    if(!id){det.innerHTML='No node selected.';scheduleFullscreenLayout();return;}
    const n=nodeById[id]||byId[id];
    const inc=allEdges.filter(e=>e.source===id||e.target===id);
    det.innerHTML='<b>'+esc(n.label||id)+'</b> <span class="muted">('+esc(id)+', kind='+esc(n.kind)+', degree '+(degree[id]||0)+')</span>'+
      '<pre>'+esc(JSON.stringify(n.properties||{},null,1))+'</pre><b>Edges ('+inc.length+')</b>'+
      '<table><tr><th>Source</th><th>Relation</th><th>Target</th><th>Status</th><th>Lag / scope</th></tr>'+
      inc.map(e=>'<tr><td>'+esc(label(e.source))+'</td><td>'+esc(e.relation_type)+'</td><td>'+esc(label(e.target))+'</td><td>'+esc(e.evidence_status||'structural')+'</td><td>'+esc((((e.properties||{}).lag||{}).value??'')+(((e.properties||{}).temporal_scope)?' · '+e.properties.temporal_scope:''))+'</td></tr>').join('')+'</table>';
    scheduleFullscreenLayout();
  }
  /* controls */
  document.getElementById('gs-'+kind).addEventListener('keydown',ev=>{
    if(ev.key!=='Enter')return;
    const q=ev.target.value.toLowerCase();
    const hitNode=nodes.find(n=>(n.label||'').toLowerCase().includes(q)||n.node_id.toLowerCase().includes(q));
    if(hitNode){selectNode(hitNode.node_id);
      const w=wrap.clientWidth||1100, h=wrap.clientHeight||580; S.scale=Math.max(S.scale,0.9); S.userView=true;
      S.tx=w/2-hitNode.x*S.scale; S.ty=h/2-hitNode.y*S.scale;}
  });
  document.getElementById('gf-'+kind).onchange=ev=>{S.filter=ev.target.value;};
  document.getElementById('gl-'+kind).onchange=ev=>{
    const lim=parseInt(ev.target.value||'0',10);
    vis=visibleSet(lim); S.spot=null;
    nodes=liveNodes(allNodes.filter(n=>vis.has(n.node_id)));
    nodeById={}; nodes.forEach(n=>nodeById[n.node_id]=n);
    edges=allEdges.filter(e=>vis.has(e.source)&&vis.has(e.target));
    initPositions(); S.userView=false; fitView(); wake();
    document.getElementById('gdetail-'+kind).innerHTML='Showing '+nodes.length+' nodes · '+edges.length+' edges.';
  };
  document.getElementById('gll-'+kind).oninput=ev=>{S.link=+ev.target.value; wake();};
  document.getElementById('gr-'+kind).oninput=ev=>{S.repel=+ev.target.value; wake();};
  document.getElementById('glab-'+kind).onchange=ev=>{S.labels=ev.target.checked;};
  document.getElementById('gpause-'+kind).onclick=ev=>{S.running=!S.running; if(S.running)wake(0.25); ev.target.textContent=S.running?'Pause':'Resume';};
  document.getElementById('greset-'+kind).onclick=()=>{initPositions(); S.userView=false; fitView(); wake();};

  /* full screen: expand this graph card and refit the canvas to the viewport */
  const fsBtn=document.getElementById('gfs-'+kind), fsLabel=fsBtn.querySelector('span');
  const isFs=()=>document.fullscreenElement===card||document.webkitFullscreenElement===card||card.classList.contains('pseudo-fullscreen');
  let fsActive=false;
  function syncFs(){
    const on=isFs();
    fsBtn.setAttribute('aria-pressed',on?'true':'false');
    fsLabel.textContent=on?'Exit full screen':'Full screen';
    fsBtn.title=on?'Exit full screen':'View graph in full screen';
    if(on!==fsActive){
      fsActive=on; if(on)S.userView=false;
      if(!on)wrap.style.removeProperty('height');
      requestAnimationFrame(()=>{if(on)sizeFullscreenWrap(); resize(); fitView();});
    }
  }
  function sizeFullscreenWrap(){
    if(!isFs()){wrap.style.removeProperty('height');return;}
    const cardRect=card.getBoundingClientRect(), wrapRect=wrap.getBoundingClientRect();
    const cardStyle=getComputedStyle(card), detail=card.querySelector('.graph-detail');
    const detailStyle=detail?getComputedStyle(detail):null;
    const bottomPadding=parseFloat(cardStyle.paddingBottom)||0;
    const detailSpace=detail&&detailStyle.display!=='none'
      ? detail.getBoundingClientRect().height+(parseFloat(detailStyle.marginTop)||0)+(parseFloat(detailStyle.marginBottom)||0)
      : 0;
    const height=Math.max(0,cardRect.bottom-bottomPadding-detailSpace-wrapRect.top);
    wrap.style.height=Math.floor(height)+'px';
  }
  function scheduleFullscreenLayout(){
    if(!isFs())return;
    requestAnimationFrame(()=>{
      if(!isFs())return;
      sizeFullscreenWrap(); resize();
      if(!S.userView)fitView();
    });
  }
  async function toggleFs(){
    try{
      if(document.fullscreenElement===card||document.webkitFullscreenElement===card){
        if(document.exitFullscreen)await document.exitFullscreen();
        else if(document.webkitExitFullscreen)document.webkitExitFullscreen();
      }else if(card.classList.contains('pseudo-fullscreen')){
        card.classList.remove('pseudo-fullscreen'); syncFs();
      }else if(card.requestFullscreen){
        await card.requestFullscreen();
      }else if(card.webkitRequestFullscreen){
        card.webkitRequestFullscreen();
      }else{
        card.classList.add('pseudo-fullscreen'); syncFs();
      }
    }catch(e){
      card.classList.toggle('pseudo-fullscreen'); syncFs();
    }
  }
  fsBtn.addEventListener('click',toggleFs);
  const onFsChange=()=>syncFs();
  document.addEventListener('fullscreenchange',onFsChange);
  document.addEventListener('webkitfullscreenchange',onFsChange);
  const onFsKey=ev=>{if(ev.key==='Escape'&&card.classList.contains('pseudo-fullscreen')){card.classList.remove('pseudo-fullscreen'); syncFs();}};
  document.addEventListener('keydown',onFsKey);
  const onWinResize=()=>{
    if(isFs())sizeFullscreenWrap();
    resize();
    if(isFs()&&!S.userView)fitView();
  };
  window.addEventListener('resize',onWinResize);
  const ro=typeof ResizeObserver!=='undefined'?new ResizeObserver(()=>resize()):null;
  if(ro)ro.observe(wrap);
  sims[kind].cleanup=()=>{
    window.removeEventListener('resize',onWinResize);
    window.removeEventListener('mouseup',onMouseUp);
    document.removeEventListener('fullscreenchange',onFsChange);
    document.removeEventListener('webkitfullscreenchange',onFsChange);
    document.removeEventListener('keydown',onFsKey);
    if(ro)ro.disconnect();
  };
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
