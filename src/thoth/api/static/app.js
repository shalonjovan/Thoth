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
    const wfLink=document.getElementById('answerWorkflowLink');
    if(wfLink){wfLink.classList.add('hidden'); wfLink.dataset.workflowRun='';}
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
function traceStepsHtml(trace){
  if(!Array.isArray(trace)||!trace.length)return '';
  const grouped={}; TRACE_ORDER.forEach(k=>grouped[k]=[]);
  trace.forEach(event=>{if(event&&grouped[event.layer])grouped[event.layer].push(event);});
  return TRACE_ORDER.map(layer=>{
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
}
function renderTraceInto(trace, card){
  if(!card)return;
  const host=card.querySelector('.trace-steps');
  if(!host)return;
  try{
    const html=traceStepsHtml(trace);
    host.innerHTML=html;
    card.classList.toggle('hidden',!html);
  }catch(e){
    card.classList.add('hidden'); host.innerHTML='';
  }
}
function renderTrace(trace){
  renderTraceInto(trace, document.getElementById('traceCard'));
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
document.addEventListener('click',event=>{
  const btn=event.target.closest('[data-ontology-node]');
  if(btn)focusOntologyNode(btn.dataset.ontologyNode);
});
function ledgerParts(j){
  const ev=j.evidence_bundle||{}, plan=j.plan||{}, parsed=j.parsed_query||{};
  const queryUsed=ev.query_summary||'—';
  const querySql=ev.query_sql_like||'—';
  const planPre=
    'intent: '+plan.intent+'\nperiod: '+(plan.period_start||'?')+' … '+(plan.period_end||'?')+
    '\noperations:\n- '+(plan.operations||[]).join('\n- ')+
    (plan.missing_datasets&&plan.missing_datasets.length?'\nmissing:\n- '+plan.missing_datasets.map(m=>m.reason).join('\n- '):'')+
    (plan.clarification_needed&&plan.clarification_needed.length?'\nclarifications:\n- '+plan.clarification_needed.join('\n- '):'');
  const obs=ev.observations||[];
  let evidenceHtml=obs.length?
    '<table><tr><th>Period</th><th>Value</th><th>Unit</th><th>Release</th><th>Observation ID</th></tr>'+
    obs.slice(0,60).map(o=>'<tr><td>'+esc(o.period||'')+'</td><td>'+esc(o.value)+'</td><td>'+esc(o.unit||'')+'</td><td>'+esc(o.release_status||'')+'</td><td><code>'+esc((o.observation_id||'').slice(0,12))+'…</code></td></tr>').join('')+
    (obs.length>60?'<tr><td colspan="5" class="muted">… '+(obs.length-60)+' more</td></tr>':'')+'</table>'
    :'<span class="muted">No observations (see plan / missing data).</span>';
  const revs=ev.source_revisions||[];
  if(revs.length){
    evidenceHtml+='<p class="muted"><strong>Preserved source revision</strong> — pinned assignment fixture (as on 3 Dec 2026) and live source version kept side by side:</p>'+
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
  const calcHtml=
    '<ul>'+((ev.calculations||[]).map(c=>'<li>'+esc(c)+'</li>').join('')||'<li class="muted">—</li>')+'</ul>'+
    '<p class="muted">Graph version: <code>'+esc(ctx.graph_version||'—')+'</code> · Releases: '+esc(relSummary)+'</p>'+
    (rels.length?'<details><summary>Release vintages ('+rels.length+')</summary><pre>'+esc(rels.map(r=>r.source_release_id+' ('+r.status+')').join('\n'))+'</pre></details>':'');
  const ge=ev.graph_evidence||[];
  const graphHtml=ge.length?
    '<table><tr><th>Edge</th><th>Relation</th><th>Evidence status</th><th>Lag</th><th>Claim allowed</th></tr>'+
    ge.map(e=>'<tr><td>'+esc(e.source)+' → '+esc(e.target)+'</td><td>'+esc(e.relation_type)+'</td><td>'+esc(e.evidence_status||'structural')+'</td><td>'+esc(((e.properties||{}).lag||{}).value??'—')+'</td><td>'+esc(e.causal_claim_allowed)+'</td></tr>').join('')+'</table>'
    :'<span class="muted">No graph evidence used for this answer.</span>';
  const ext=ev.external_estimate;
  const externalHtml=ext
    ?'<p><b>'+esc(ext.value)+' '+esc(ext.unit||'')+'</b> — credibility '+esc(ext.credibility)+' / 1.00 · '+esc(ext.domains.length)+' independent sources</p><pre>'+esc(ext.domains.join(', '))+'</pre><p class="muted">External web estimate — lower credibility than official statistics. Stored separately, never merged into official data.</p>'
    :'';
  const cv=ev.claim_validation||{};
  let validHtml='<p>'+(cv.valid?'<span class="valid-ok">✓</span> Claim &amp; number validation passed':'<span class="valid-warn">⚠</span> Issues: '+esc((cv.issues||[]).join('; ')))+'</p>'+
    '<p class="muted">Parsed: intent='+esc(parsed.intent||'')+', measure='+esc(parsed.measurement||'')+', geography='+esc(parsed.geography_code||'')+', category='+esc(parsed.category_code||'')+', sector='+esc(parsed.sector||'')+'</p>';
  const _tr=ev.agent_trace;
  if(_tr&&_tr.length){validHtml+='<p class="muted">Agent trace: '+_tr.map(s=>esc(s.step)+':'+(s.ok?'ok':'FAILED')).join(' · ')+'</p>';}
  return {queryUsed,querySql,planPre,evidenceHtml,calcHtml,graphHtml,externalHtml,validHtml};
}
function renderLedgerIn(root, parts){
  if(!root)return;
  const put=(name,value,html)=>{
    const el=root.querySelector('[data-ledger="'+name+'"]');
    if(!el)return;
    if(html)el.innerHTML=value; else el.textContent=value;
  };
  put('queryUsed',parts.queryUsed);
  put('querySql',parts.querySql);
  put('planPre',parts.planPre);
  put('evidenceDiv',parts.evidenceHtml,true);
  put('calcDiv',parts.calcHtml,true);
  put('validDiv',parts.validHtml,true);
  put('graphDiv',parts.graphHtml,true);
  const extCard=root.querySelector('[data-ledger-card="externalCard"]');
  const extDiv=root.querySelector('[data-ledger="externalDiv"]');
  if(parts.externalHtml){
    if(extCard)extCard.classList.remove('hidden');
    if(extDiv)extDiv.innerHTML=parts.externalHtml;
  }else{
    if(extCard)extCard.classList.add('hidden');
    if(extDiv)extDiv.innerHTML='—';
  }
}
function renderAnswer(j){
  document.getElementById('result').classList.remove('hidden');
  const badge=document.getElementById('statusBadge'); badge.className='badge '+(j.status||''); badge.textContent=j.status||'';
  document.getElementById('answerText').innerHTML=answerHtml(j.answer||'(no answer text)');
  renderTrace(j.layer_trace);
  renderLedgerIn(document.getElementById('result'), ledgerParts(j));
  const wfLink=document.getElementById('answerWorkflowLink');
  if(wfLink){
    if(j.question_id){wfLink.dataset.workflowRun=j.question_id; wfLink.classList.remove('hidden');}
    else{wfLink.dataset.workflowRun=''; wfLink.classList.add('hidden');}
  }
  const res=document.getElementById('result');
  if(res)res.scrollIntoView({behavior:'smooth',block:'start'});
}
/* ---------- question history ---------- */
let historySelectedId=null, historyRequestSeq=0, historyDetailSeq=0;
function formatHistoryTime(value){
  if(!value)return '—';
  const d=new Date(value);
  return isNaN(d.getTime())?String(value):d.toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'});
}
function formatHistoryDuration(ms){
  const n=Number(ms)||0;
  return n>=1000?(n/1000).toFixed(2)+' s':n+' ms';
}
function historyStatusBadge(status){
  const s=status||'UNKNOWN';
  return '<span class="badge '+esc(s)+'">'+esc(s)+'</span>';
}
function renderHistoryList(rows){
  const list=document.getElementById('historyList'), empty=document.getElementById('historyListEmpty');
  if(!list)return;
  if(!rows.length){
    list.innerHTML='';
    if(empty)empty.classList.remove('hidden');
    return;
  }
  if(empty)empty.classList.add('hidden');
  list.innerHTML=rows.map(row=>{
    const active=row.run_id===historySelectedId;
    const steps=Number(row.layer_count)||0;
    return '<button type="button" class="history-item'+(active?' active':'')+'" data-run-id="'+esc(row.run_id)+'" aria-pressed="'+(active?'true':'false')+'">'+
      '<span class="history-item-top">'+historyStatusBadge(row.status)+
        '<time class="history-time" datetime="'+esc(row.created_at||'')+'">'+esc(formatHistoryTime(row.created_at))+'</time></span>'+
      '<span class="history-question">'+esc(row.question||'(no question text)')+'</span>'+
      '<span class="history-item-meta">'+esc(row.engine||'—')+' · '+steps+' layer step'+(steps===1?'':'s')+' · '+esc(formatHistoryDuration(row.duration_ms))+'</span>'+
      (row.answer_preview?'<span class="history-preview">'+esc(row.answer_preview)+'</span>':'')+
    '</button>';
  }).join('');
}
function renderHistoryDetail(record){
  const detail=document.getElementById('historyDetail');
  if(!detail)return;
  const status=record.status||'UNKNOWN';
  const traceHtml=traceStepsHtml(record.layer_trace);
  detail.innerHTML=
    '<div class="history-record-head card">'+
      '<div class="history-record-top"><p class="card-eyebrow">Recorded question</p>'+
        '<div class="answer-head-actions">'+historyStatusBadge(status)+
          '<button type="button" class="workflow-link" data-workflow-run="'+esc(record.run_id||record.question_id||'')+'">View agent workflow</button>'+
        '</div>'+
      '</div>'+
      '<h2 class="history-record-question">'+esc(record.question||'')+'</h2>'+
      '<dl class="history-meta-list">'+
        '<div><dt>Asked</dt><dd><time datetime="'+esc(record.created_at||'')+'">'+esc(formatHistoryTime(record.created_at))+'</time></dd></div>'+
        '<div><dt>Engine</dt><dd>'+esc(record.engine||'—')+'</dd></div>'+
        '<div><dt>Duration</dt><dd>'+esc(formatHistoryDuration(record.duration_ms))+'</dd></div>'+
        '<div><dt>Run ID</dt><dd><code>'+esc(record.run_id||record.question_id||'')+'</code></dd></div>'+
      '</dl>'+
    '</div>'+
    '<div class="answer-card">'+
      '<div class="answer-head"><p class="card-eyebrow">Answer</p>'+historyStatusBadge(status)+'</div>'+
      '<div class="answer-text">'+answerHtml(record.answer||'(no answer text)')+'</div>'+
    '</div>'+
    '<section class="trace-card'+(traceHtml?'':' hidden')+'">'+
      '<div class="trace-head"><div><p class="card-eyebrow">Question trace</p><h2>How this answer was built</h2></div>'+
      '<p class="trace-lede">Replayed from the saved layer trace — Layer 3 understanding and plan → Layer 2 semantics → Layer 1 data → validation.</p></div>'+
      '<ol class="trace-steps">'+traceHtml+'</ol>'+
    '</section>'+
    '<div class="section-head"><h2>Evidence ledger</h2><p>Replayed from the evidence bundle stored with this answer.</p></div>'+
    '<div class="grid">'+
      '<div class="card">'+
        '<h3><span class="card-num">01</span> Query used <small>— what was retrieved &amp; how</small></h3>'+
        '<pre data-ledger="queryUsed">—</pre>'+
        '<details><summary>Equivalent SQL</summary><pre data-ledger="querySql">—</pre></details>'+
      '</div>'+
      '<div class="card">'+
        '<h3><span class="card-num">02</span> Plan <small>— intent &amp; operations</small></h3>'+
        '<pre data-ledger="planPre">—</pre>'+
      '</div>'+
      '<div class="card span-2">'+
        '<h3><span class="card-num">03</span> Evidence <small>— observations behind every number</small></h3>'+
        '<div data-ledger="evidenceDiv">—</div>'+
      '</div>'+
      '<div class="card">'+
        '<h3><span class="card-num">04</span> Calculations &amp; sources</h3>'+
        '<div data-ledger="calcDiv">—</div>'+
      '</div>'+
      '<div class="card">'+
        '<h3><span class="card-num">05</span> Validation</h3>'+
        '<div data-ledger="validDiv">—</div>'+
      '</div>'+
      '<div class="card span-2">'+
        '<h3><span class="card-num">06</span> Graph evidence <small>— relation ≠ evidence status</small></h3>'+
        '<div data-ledger="graphDiv">—</div>'+
      '</div>'+
      '<div class="card span-2" data-ledger-card="externalCard">'+
        '<h3><span class="card-num">07</span> External estimate <small>— web-acquired, unverified, never official</small></h3>'+
        '<div data-ledger="externalDiv">—</div>'+
      '</div>'+
    '</div>';
  renderLedgerIn(detail, ledgerParts(record));
}
async function openHistoryRun(runId){
  if(!runId)return;
  historySelectedId=runId;
  document.querySelectorAll('#historyList .history-item').forEach(btn=>{
    const on=btn.dataset.runId===runId;
    btn.classList.toggle('active',on);
    btn.setAttribute('aria-pressed',on?'true':'false');
  });
  const detail=document.getElementById('historyDetail');
  if(!detail)return;
  const seq=++historyDetailSeq;
  detail.setAttribute('aria-busy','true');
  try{
    const r=await fetch('/questions/'+encodeURIComponent(runId));
    const j=await r.json().catch(()=>({}));
    if(!r.ok)throw new Error(j.error||('HTTP '+r.status));
    if(seq!==historyDetailSeq)return;
    renderHistoryDetail(j);
  }catch(e){
    if(seq!==historyDetailSeq)return;
    detail.innerHTML='<div class="card history-error" role="alert"><p class="muted">Could not load this recorded question.</p><p>'+esc(e.message||String(e))+'</p></div>';
  }finally{
    if(seq===historyDetailSeq)detail.setAttribute('aria-busy','false');
  }
}
async function loadHistory(){
  const list=document.getElementById('historyList'), count=document.getElementById('historyCount'), empty=document.getElementById('historyListEmpty');
  if(!list)return;
  const seq=++historyRequestSeq;
  if(count)count.textContent='Loading history…';
  if(empty)empty.classList.add('hidden');
  try{
    const r=await fetch('/questions?limit=100');
    const j=await r.json().catch(()=>({}));
    if(!r.ok)throw new Error(j.error||(r.status===401?'Authentication required':('HTTP '+r.status)));
    if(seq!==historyRequestSeq)return;
    const rows=Array.isArray(j.questions)?j.questions:[];
    if(count)count.textContent=rows.length
      ? rows.length+' saved question'+(rows.length===1?'':'s')+' · newest first'
      : 'No saved questions yet';
    if(!rows.length){
      renderHistoryList([]);
      const detail=document.getElementById('historyDetail');
      if(detail)detail.innerHTML='<div class="card history-placeholder"><p class="muted">No recorded questions to replay yet.</p></div>';
      return;
    }
    let selected=rows.find(row=>row.run_id===historySelectedId);
    if(!selected){ selected=rows[0]; historySelectedId=selected.run_id; }
    renderHistoryList(rows);
    openHistoryRun(selected.run_id);
  }catch(e){
    if(seq!==historyRequestSeq)return;
    if(count)count.textContent='Could not load history';
    list.innerHTML='<p class="history-error" role="alert">'+esc(e.message||String(e))+'</p>';
  }
}
document.getElementById('historyRefreshBtn')?.addEventListener('click',()=>{loadHistory();});
document.addEventListener('click',event=>{
  const item=event.target.closest('#historyList .history-item');
  if(item)openHistoryRun(item.dataset.runId);
});
/* ---------- agent workflow visibility ---------- */
let workflowState={topology:null,workflows:{layer3:null,layer2:null},diagrams:{},selected:{kind:null,nodeId:null}};
let workflowRequestSeq=0, workflowPendingRunId=null;
const WF_KIND_LABEL={agent:'LLM agent',tool:'deterministic tool',gate:'gate',fallback:'fallback',
  component:'deterministic component'};
const WF_STATUS_LABEL={ok:'ok',warn:'warn',error:'error',skipped:'skipped'};
function wfTopology(kind){
  return workflowState.topology&&workflowState.topology[kind]
    ? workflowState.topology[kind] : {nodes:[],edges:[]};
}
function wfWorkflow(kind){return workflowState.workflows[kind]||null;}
function wfNodeStatusLabel(status){return WF_STATUS_LABEL[status]||String(status||'skipped');}
function populateWorkflowRuns(rows, selectedRunId, currentRun){
  const sel=document.getElementById('workflowRunSelect');
  if(!sel)return;
  const wanted=selectedRunId||'';
  const opts=['<option value="">Latest recorded question</option>'];
  const seen=new Set();
  const add=(row)=>{
    if(!row||!row.run_id||seen.has(row.run_id))return;
    seen.add(row.run_id);
    const q=String(row.question||'(no question text)');
    const short=q.length>78?q.slice(0,75)+'…':q;
    opts.push('<option value="'+esc(row.run_id)+'">'+
      esc(short+' — '+(row.status||'UNKNOWN')+' · '+formatHistoryTime(row.created_at))+'</option>');
  };
  (Array.isArray(rows)?rows:[]).forEach(add);
  if(wanted&&!seen.has(wanted)&&currentRun)add(currentRun);
  sel.innerHTML=opts.join('');
  sel.value=(wanted&&seen.has(wanted))?wanted:'';
}
function renderWorkflowDiagram(kind, topologyPart, workflow){
  const host=document.getElementById(kind==='layer3'?'agentDiagram':'semanticDiagram');
  if(!host)return;
  topologyPart=topologyPart||{nodes:[],edges:[]};
  workflowState.diagrams[kind]={topology:topologyPart,workflow:workflow||null};
  host.dataset.kind=kind;
  host.innerHTML='';
  if(!workflow){
    host.classList.add('is-empty');
    const msg=kind==='layer3'
      ? 'No recorded question to display yet. Ask Thoth a question and its agent/tool path and per-node outputs will appear here.'
      : 'Semantic pipeline state is unavailable right now.';
    host.innerHTML='<div class="workflow-empty"><p class="muted">'+esc(msg)+'</p></div>';
    return;
  }
  host.classList.remove('is-empty');
  const path=Array.isArray(workflow.path)?workflow.path:[];
  const taken=new Set((Array.isArray(workflow.edges_taken)?workflow.edges_taken:[])
    .filter(pair=>Array.isArray(pair)&&pair.length>=2)
    .map(pair=>String(pair[0])+'→'+String(pair[1])));
  const wfNodes=(workflow.nodes&&typeof workflow.nodes==='object')?workflow.nodes:{};

  const edgeSvg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  edgeSvg.setAttribute('class','wf-edges');
  edgeSvg.setAttribute('aria-hidden','true');
  edgeSvg.setAttribute('focusable','false');
  host.appendChild(edgeSvg);

  (topologyPart.nodes||[]).forEach(def=>{
    const n=wfNodes[def.id]||{status:'skipped',ran:false,summary:'Not recorded for this run.',output:{}};
    const status=wfNodeStatusLabel(n.status);
    const onPath=path.includes(def.id);
    const btn=document.createElement('button');
    btn.type='button';
    btn.className='wf-node'+(onPath?' on-path':'')+(n.ran?' ran':' is-skipped');
    btn.dataset.nodeId=def.id;
    btn.dataset.status=status;
    btn.dataset.llm=def.llm?'true':'false';
    btn.setAttribute('aria-pressed',workflowState.selected.kind===kind&&workflowState.selected.nodeId===def.id?'true':'false');
    btn.setAttribute('title',(def.role||'')+(n.summary?' — '+n.summary:''));
    const duration=(typeof n.duration_ms==='number')?formatHistoryDuration(n.duration_ms):'';
    btn.innerHTML=
      '<span class="wf-node-top">'+
        '<span class="wf-node-dot" aria-hidden="true"></span>'+
        '<span class="wf-node-status">'+esc(status)+'</span>'+
        (def.llm?'<span class="wf-node-llm">LLM</span>':'')+
      '</span>'+
      '<span class="wf-node-label">'+esc(def.label||def.id)+'</span>'+
      '<span class="wf-node-summary">'+esc(n.summary||(n.ran?'Ran':'Skipped'))+'</span>'+
      (duration?'<span class="wf-node-duration">'+esc(duration)+'</span>':'');
    host.appendChild(btn);
  });

  // Keep an edge key list for the SVG draw pass.
  host._wfEdges=(topologyPart.edges||[]).map(e=>({
    source:e.source,target:e.target,label:e.label||'',
    active:taken.has(String(e.source)+'→'+String(e.target))
  }));
  requestAnimationFrame(()=>drawWorkflowEdges(kind));
}
function drawWorkflowEdges(kind){
  const host=document.getElementById(kind==='layer3'?'agentDiagram':'semanticDiagram');
  if(!host)return;
  const svg=host.querySelector('svg.wf-edges');
  if(!svg)return;
  const hostRect=host.getBoundingClientRect();
  if(hostRect.width<2||hostRect.height<2)return;
  const w=hostRect.width, h=hostRect.height;
  svg.setAttribute('viewBox','0 0 '+w+' '+h);
  svg.setAttribute('width',String(w));
  svg.setAttribute('height',String(h));
  const nodes={};
  const nodeEls=Array.from(host.querySelectorAll('.wf-node'));
  nodeEls.forEach((el,index)=>{
    const r=el.getBoundingClientRect();
    nodes[el.dataset.nodeId]={
      el,index,
      x:r.left-hostRect.left,y:r.top-hostRect.top,w:r.width,h:r.height,
      cx:r.left-hostRect.left+r.width/2,cy:r.top-hostRect.top+r.height/2
    };
  });
  const topo=wfTopology(kind).nodes||[];
  const orderIds=topo.map(n=>n.id);
  const stacked=(()=>{
    const a=nodes[orderIds[0]],b=nodes[orderIds[1]];
    return !!(a&&b&&(b.y-a.y)>24&&Math.abs(b.cx-a.cx)<Math.max(60,a.w*0.6));
  })();
  const activeColor='#166350', idleColor='#c9c0aa';
  const markerId='wf-arrow-'+kind;
  let html='<defs>'+
    '<marker id="'+markerId+'-active" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="8.5" markerHeight="8.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10 Z" fill="'+activeColor+'"/></marker>'+
    '<marker id="'+markerId+'-idle" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="7.5" markerHeight="7.5" orient="auto-start-reverse"><path d="M0 0L10 5L0 10 Z" fill="'+idleColor+'"/></marker>'+
    '</defs>';
  (host._wfEdges||[]).forEach(edge=>{
    const a=nodes[edge.source],b=nodes[edge.target];
    if(!a||!b)return;
    let d,labelX,labelY;
    const idxA=orderIds.indexOf(edge.source), idxB=orderIds.indexOf(edge.target);
    if(stacked){
      const skip=Math.abs(idxB-idxA)>1;
      if(skip&&idxB>idxA){
        const gx=w-7;
        const x1=a.x+a.w, y1=a.cy, x2=b.x+b.w, y2=b.cy;
        d='M '+x1.toFixed(1)+' '+y1.toFixed(1)+' C '+gx.toFixed(1)+' '+y1.toFixed(1)+', '+gx.toFixed(1)+' '+y2.toFixed(1)+', '+x2.toFixed(1)+' '+y2.toFixed(1);
        labelX=gx-4; labelY=(y1+y2)/2;
      }else{
        const x1=a.cx,y1=a.y+a.h,x2=b.cx,y2=b.y;
        const dy=Math.max(18,(y2-y1)*0.5);
        d='M '+x1.toFixed(1)+' '+y1.toFixed(1)+' C '+x1.toFixed(1)+' '+(y1+dy).toFixed(1)+', '+x2.toFixed(1)+' '+(y2-dy).toFixed(1)+', '+x2.toFixed(1)+' '+y2.toFixed(1);
        labelX=(x1+x2)/2; labelY=(y1+y2)/2;
      }
    }else{
      const dy=b.cy-a.cy;
      if(Math.abs(dy)>25){
        // Drop to a lower row (e.g. evaluate/tools → fallback): bottom to top.
        const x1=a.cx,y1=a.y+a.h,x2=b.cx,y2=b.y;
        const c=Math.max(26,Math.abs(y2-y1)*0.5);
        d='M '+x1.toFixed(1)+' '+y1.toFixed(1)+' C '+x1.toFixed(1)+' '+(y1+c).toFixed(1)+', '+x2.toFixed(1)+' '+(y2-c).toFixed(1)+', '+x2.toFixed(1)+' '+y2.toFixed(1);
        labelX=(x1+x2)/2; labelY=(y1+y2)/2;
      }else{
        const x1=a.x+a.w,y1=a.cy,x2=b.x,y2=b.cy;
        const dx=Math.max(16,(x2-x1)*0.45);
        d='M '+x1.toFixed(1)+' '+y1.toFixed(1)+' C '+(x1+dx).toFixed(1)+' '+y1.toFixed(1)+', '+(x2-dx).toFixed(1)+' '+y2.toFixed(1)+', '+x2.toFixed(1)+' '+y2.toFixed(1);
        labelX=(x1+x2)/2; labelY=(y1+y2)/2;
      }
    }
    const cls='wf-edge'+(edge.active?' active':'');
    const marker='url(#'+markerId+(edge.active?'-active':'-idle')+')';
    html+='<path class="'+cls+'" d="'+d+'" marker-end="'+marker+'" data-source="'+esc(edge.source)+'" data-target="'+esc(edge.target)+'"><title>'+esc((edge.source)+' → '+(edge.target)+(edge.label?' · '+edge.label:''))+'</title></path>';
    if(edge.active){
      let lx=Math.min(Math.max(labelX,26),w-26);
      let ly=Math.min(Math.max(labelY,12),h-10);
      const anchor=(stacked&&Math.abs(idxB-idxA)>1)?'end':'middle';
      html+='<text class="wf-edge-label" x="'+lx.toFixed(1)+'" y="'+ly.toFixed(1)+'" text-anchor="'+anchor+'">'+esc(edge.label||'')+'</text>';
    }
  });
  svg.innerHTML=html;
}
function defaultNodeId(kind,workflow){
  const topo=wfTopology(kind);
  const ids=new Set((topo.nodes||[]).map(n=>n.id));
  const path=workflow&&Array.isArray(workflow.path)?workflow.path:[];
  if(path.length){
    const last=path[path.length-1];
    if(ids.has(last))return last;
  }
  const preferred=kind==='layer3'?['fallback','accept','tools']:['semantic_validate','graph','ontology'];
  for(const id of preferred)if(ids.has(id))return id;
  return topo.nodes&&topo.nodes.length?topo.nodes[0].id:null;
}
function selectWorkflowNode(kind,nodeId){
  if(!nodeId)return;
  workflowState.selected={kind,nodeId};
  document.querySelectorAll('.workflow-canvas .wf-node').forEach(btn=>{
    const host=btn.closest('.workflow-canvas');
    const btnKind=host&&host.id==='agentDiagram'?'layer3':'layer2';
    const on=btnKind===kind&&btn.dataset.nodeId===nodeId;
    btn.classList.toggle('selected',on);
    btn.setAttribute('aria-pressed',on?'true':'false');
  });
  renderWorkflowInspector(kind,nodeId);
}
function renderWorkflowInspector(kind,nodeId){
  const inspector=document.getElementById('workflowInspector');
  if(!inspector)return;
  const topo=wfTopology(kind);
  const workflow=wfWorkflow(kind);
  const def=(topo.nodes||[]).find(n=>n.id===nodeId);
  if(!def){
    inspector.innerHTML='<div class="workflow-placeholder"><p class="muted">Select a workflow node to inspect its recorded output and connections.</p></div>';
    return;
  }
  const n=(workflow&&workflow.nodes&&workflow.nodes[nodeId])||{status:'skipped',ran:false,duration_ms:null,summary:'Not recorded for this run.',output:{}};
  const status=wfNodeStatusLabel(n.status);
  const path=workflow&&Array.isArray(workflow.path)?workflow.path:[];
  const onPath=path.includes(nodeId);
  const incoming=(topo.edges||[]).filter(e=>e.target===nodeId);
  const outgoing=(topo.edges||[]).filter(e=>e.source===nodeId);
  const nodeLabel=id=>{
    const found=(topo.nodes||[]).find(item=>item.id===id);
    return found?found.label:id;
  };
  const connectionList=edges=>edges.length
    ? '<ul>'+edges.map(e=>'<li><strong>'+esc(nodeLabel(e.source))+'</strong> → <strong>'+esc(nodeLabel(e.target))+'</strong>'+
        (e.label?' <span class="muted">('+esc(e.label)+')</span>':'')+'</li>').join('')+'</ul>'
    : '<p class="muted">None</p>';
  const output=n.output&&typeof n.output==='object'?n.output:{};
  let jsonText='{}';
  try{jsonText=JSON.stringify(output,null,2)||'{}';}catch(e){jsonText=String(output);}
  const readable=[];
  if(typeof output.final_answer==='string'&&output.final_answer.trim())readable.push(['Final answer',output.final_answer]);
  if(typeof output.draft_answer==='string'&&output.draft_answer.trim())readable.push(['Deterministic draft answer',output.draft_answer]);
  if(typeof output.text==='string'&&output.text.trim())readable.push(['Rewrite produced',output.text]);
  const kindText=def.llm?'LLM agent':(WF_KIND_LABEL[def.kind]||def.kind||'node');
  const layerText=kind==='layer3'?'Layer 3 · question workflow':'Layer 2 · semantic pipeline';
  const duration=(typeof n.duration_ms==='number')?formatHistoryDuration(n.duration_ms):'—';
  inspector.innerHTML=
    '<div class="wf-inspector-head">'+
      '<div>'+
        '<p class="card-eyebrow">Node output · '+esc(layerText)+'</p>'+
        '<h2>'+esc(def.label||def.id)+'</h2>'+
        '<p class="wf-inspector-role">'+esc(def.role||'')+'</p>'+
      '</div>'+
      '<div class="wf-inspector-badges">'+
        '<span class="wf-status wf-status-'+esc(status)+'">'+esc(status)+'</span>'+
        '<span class="wf-kind-badge'+(def.llm?' is-llm':'')+'">'+esc(kindText)+'</span>'+
      '</div>'+
    '</div>'+
    '<p class="wf-inspector-summary">'+esc(n.summary||(n.ran?'Ran':'Skipped'))+'</p>'+
    '<dl class="wf-inspector-meta">'+
      '<div><dt>Ran</dt><dd>'+(n.ran?'Yes':'No')+'</dd></div>'+
      '<div><dt>Duration</dt><dd>'+esc(duration)+'</dd></div>'+
      '<div><dt>On taken path</dt><dd>'+(onPath?'Yes':'No')+'</dd></div>'+
      '<div><dt>Node ID</dt><dd><code>'+esc(def.id)+'</code></dd></div>'+
    '</dl>'+
    (readable.length?'<div class="wf-readable">'+readable.map(([label,text])=>
      '<div><p class="card-eyebrow">'+esc(label)+'</p><p class="wf-answer-preview">'+answerHtml(text)+'</p></div>').join('')+'</div>':'')+
    '<div class="wf-output-block">'+
      '<h3 class="wf-inspector-subhead">Recorded output</h3>'+
      '<pre class="wf-output" tabindex="0">'+esc(jsonText)+'</pre>'+
    '</div>'+
    '<div class="wf-connections">'+
      '<div><h3 class="wf-inspector-subhead">Incoming</h3>'+connectionList(incoming)+'</div>'+
      '<div><h3 class="wf-inspector-subhead">Outgoing</h3>'+connectionList(outgoing)+'</div>'+
    '</div>';
}
async function loadAgentWorkflow(runId){
  const meta=document.getElementById('workflowMeta');
  const questionEl=document.getElementById('workflowQuestion');
  const tab=document.getElementById('tab-agents');
  const seq=++workflowRequestSeq;
  const requested=runId||'';
  if(meta)meta.textContent='Loading agent workflow…';
  if(questionEl)questionEl.textContent='';
  if(tab)tab.setAttribute('aria-busy','true');
  const wfUrl='/agent-workflow'+(requested?'?run_id='+encodeURIComponent(requested):'');
  try{
    const [qResp,wfResp]=await Promise.all([
      fetch('/questions?limit=20').catch(()=>null),
      fetch(wfUrl)
    ]);
    let questionRows=[];
    if(qResp&&qResp.ok){
      const qj=await qResp.json().catch(()=>({}));
      questionRows=Array.isArray(qj.questions)?qj.questions:[];
    }
    const j=await wfResp.json().catch(()=>({}));
    if(seq!==workflowRequestSeq)return;
    if(!wfResp.ok)throw new Error(j.error||(wfResp.status===401?'Authentication required':('HTTP '+wfResp.status)));
    workflowState.topology=j.topology||null;
    workflowState.workflows={layer3:j.run||null,layer2:j.semantic||null};
    const run=j.run||null;
    populateWorkflowRuns(questionRows,requested,run);
    const qsel=document.getElementById('workflowRunSelect');
    if(qsel&&requested&&run&&run.run_id)qsel.value=requested;
    if(meta){
      meta.textContent=run
        ? (run.status||'UNKNOWN')+' · '+(run.engine||'deterministic')+' · '+
          ((run.path&&run.path.length)||0)+' nodes · '+formatHistoryDuration(run.duration_ms)+
          ' · '+formatHistoryTime(run.created_at)
        : 'No recorded question yet · showing latest semantic pipeline';
    }
    if(questionEl){
      questionEl.textContent=run
        ? (run.question||'')+'  ·  run '+String(run.run_id||'')
        : '';
    }
    renderWorkflowDiagram('layer3',wfTopology('layer3'),run);
    renderWorkflowDiagram('layer2',wfTopology('layer2'),j.semantic||null);
    const agentSummary=document.getElementById('agentPathSummary');
    if(agentSummary){
      if(run&&Array.isArray(run.path)&&run.path.length){
        const labels=run.path.map(id=>{
          const def=(wfTopology('layer3').nodes||[]).find(n=>n.id===id);
          return def?def.label:id;
        });
        agentSummary.textContent='Path taken: '+labels.join(' → ');
      }else{
        agentSummary.textContent=run?'No agent path recorded for this run.':'No recorded question selected.';
      }
    }
    const semantic=document.getElementById('semanticPathSummary');
    if(semantic){
      const sem=j.semantic||{};
      if(Array.isArray(sem.path)&&sem.path.length){
        const labels=sem.path.map(id=>{
          const def=(wfTopology('layer2').nodes||[]).find(n=>n.id===id);
          return def?def.label:id;
        });
        semantic.textContent='Build path: '+labels.join(' → ')+' · status: '+(sem.status||'unknown');
      }else{
        semantic.textContent=sem.status==='not_run'
          ? 'Not run — no knowledge graph has been built yet.'
          : 'No semantic pipeline path recorded.';
      }
    }
    workflowState.selected={kind:null,nodeId:null};
    const firstKind=run?'layer3':'layer2';
    const firstId=defaultNodeId(firstKind,wfWorkflow(firstKind));
    if(firstId)selectWorkflowNode(firstKind,firstId);
    else{
      const inspector=document.getElementById('workflowInspector');
      if(inspector)inspector.innerHTML='<div class="workflow-placeholder"><p class="muted">Select a workflow node to inspect its recorded output and connections.</p></div>';
    }
    requestAnimationFrame(()=>{drawWorkflowEdges('layer3');drawWorkflowEdges('layer2');});
  }catch(e){
    if(seq!==workflowRequestSeq)return;
    if(meta)meta.textContent='Could not load agent workflow';
    const msg=e.message||String(e);
    ['agentDiagram','semanticDiagram'].forEach(id=>{
      const host=document.getElementById(id);
      if(!host)return;
      host.dataset.kind='';
      host.classList.add('is-empty');
      host.innerHTML='<div class="workflow-empty" role="alert"><p class="muted">Could not load workflow: '+esc(msg)+'</p></div>';
    });
    const inspector=document.getElementById('workflowInspector');
    if(inspector)inspector.innerHTML='<div class="workflow-placeholder" role="alert"><p class="muted">Could not load workflow: '+esc(msg)+'</p></div>';
  }finally{
    if(seq===workflowRequestSeq&&tab)tab.setAttribute('aria-busy','false');
  }
}
function openWorkflowRun(runId){
  if(!runId)return;
  const tabBtn=document.querySelector('nav button[data-tab="agents"]');
  const onAgents=tabBtn&&tabBtn.classList.contains('active');
  if(!onAgents){
    workflowPendingRunId=runId;
    if(tabBtn)tabBtn.click();
  }else{
    const sel=document.getElementById('workflowRunSelect');
    if(sel)sel.value=runId;
    loadAgentWorkflow(runId);
  }
}
document.getElementById('workflowRefreshBtn')?.addEventListener('click',()=>{
  const sel=document.getElementById('workflowRunSelect');
  loadAgentWorkflow(sel?sel.value:'');
});
document.getElementById('workflowRunSelect')?.addEventListener('change',event=>{
  loadAgentWorkflow(event.target.value||'');
});
document.addEventListener('click',event=>{
  const wfNode=event.target.closest('.workflow-canvas .wf-node');
  if(wfNode){
    const host=wfNode.closest('.workflow-canvas');
    selectWorkflowNode(host&&host.id==='agentDiagram'?'layer3':'layer2',wfNode.dataset.nodeId);
    return;
  }
  const wfLink=event.target.closest('[data-workflow-run]');
  if(wfLink){
    event.preventDefault();
    openWorkflowRun(wfLink.dataset.workflowRun);
  }
});
let workflowResizeRaf=0;
function scheduleWorkflowEdgeDraw(){
  if(workflowResizeRaf)return;
  workflowResizeRaf=requestAnimationFrame(()=>{
    workflowResizeRaf=0;
    drawWorkflowEdges('layer3');
    drawWorkflowEdges('layer2');
  });
}
window.addEventListener('resize',scheduleWorkflowEdgeDraw);
if(window.ResizeObserver){
  const ro=new ResizeObserver(scheduleWorkflowEdgeDraw);
  ['agentDiagram','semanticDiagram'].forEach(id=>{
    const el=document.getElementById(id);
    if(el)ro.observe(el);
  });
}
/* ---------- tabs ---------- */
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('nav button').forEach(x=>x.classList.remove('active')); b.classList.add('active');
  ['ask','history','agents','ontology','causal','unified','catalogue'].forEach(t=>document.getElementById('tab-'+t).classList.toggle('hidden',t!==b.dataset.tab));
  if(b.dataset.tab==='history')loadHistory();
  if(b.dataset.tab==='agents'){
    const pending=workflowPendingRunId; workflowPendingRunId=null;
    const sel=document.getElementById('workflowRunSelect');
    loadAgentWorkflow(pending||(sel?sel.value:''));
  }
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

/* deep-link: #ontology / #causal / #unified / #catalogue / #history / #agents / #ask opens that tab; /history and /agents open their pages */
(function(){
  const path=location.pathname.replace(/\/+$/,'')||'/';
  const tab=(location.hash||'').slice(1);
  const initial=path==='/history'?'history':path==='/agents'?'agents':tab;
  if(['ontology','causal','unified','catalogue','history','agents','ask'].includes(initial)){
    const btn=document.querySelector('nav button[data-tab="'+initial+'"]');
    if(btn)btn.click();
  }
})();
