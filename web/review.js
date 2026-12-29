'use strict';

// Drafts belong to a run in the current browser tab. Each verdict draft
// also belongs to its own baseline and set of reviewed laps.
const Review=(()=>{
  const fields={'setup-label':'setup_label',objective:'objective',vision:'vision',feedback:'feedback',
    'setup-notes':'setup_notes',changes:'changes','manual-conditions':'manual_conditions'};
  const drafts=new Map(),pending=new Map(),exclusions=new Map();
  let comparisonRequest=0,comparison=null,redraw=null;
  const storageKey=id=>'stint.draft.'+id;
  function draft(id=state.run.id){
    if(!drafts.has(id)){
      let saved;
      try{saved=JSON.parse(sessionStorage.getItem(storageKey(id)));}catch{}
      drafts.set(id,saved?.version===1?saved:{version:1,fields:{},decisions:{}});
    }
    return drafts.get(id);
  }
  function persist(id){
    const d=draft(id);
    try{
      if(Object.keys(d.fields).length||Object.keys(d.decisions).length||d.question||d.map||d.baseline!==undefined)
        sessionStorage.setItem(storageKey(id),JSON.stringify(d));
      else sessionStorage.removeItem(storageKey(id));
      d.memoryOnly=false;
    }catch{d.memoryOnly=true;}
  }
  function updateDraft(el){
    if(!state.run)return;
    const key=fields[el.id],base=state.run.notes[key]??'',d=draft();
    if(el.value===base&&!pending.has(state.run.id))delete d.fields[key];
    else d.fields[key]={value:el.value,base:d.fields[key]?.base??base};
    persist(state.run.id);
    status();
  }
  function conflict(key){
    const item=draft().fields[key],saved=state.run.notes[key]??'';
    return item&&item.base!==saved&&item.value!==saved;
  }
  function status(){
    if(!state.run)return;
    const d=draft(),keys=Object.keys(d.fields);
    const stored=d.memoryOnly?'Unsaved · keep this page open':'Unsaved changes · draft in this tab';
    $('save-status').textContent=keys.some(k=>k!=='manual_conditions')?stored:'Saved locally';
    $('conditions-status').textContent=d.fields.manual_conditions?stored:'';
    for(const area of ['brief','conditions']){
      const target=$(area+'-conflicts');
      const conflicts=keys.filter(k=>(area==='conditions')===(k==='manual_conditions')&&conflict(k));
      target.hidden=!conflicts.length;
      target.innerHTML=conflicts.map(key=>`<div class="review-alert"><strong>${esc(key.replaceAll('_',' '))} changed in another window</strong>
        <p>Saved value · ${esc(state.run.notes[key]||'(empty)')}</p>
        <button type="button" data-keep="${esc(key)}">Keep my draft</button>
        <button type="button" data-saved="${esc(key)}">Use saved value</button></div>`).join('');
      target.querySelectorAll('button').forEach(b=>b.onclick=()=>{
        const key=b.dataset.keep||b.dataset.saved,saved=state.run.notes[key]??'';
        if(b.dataset.keep)d.fields[key].base=saved;
        else{
          delete d.fields[key];
          $(Object.keys(fields).find(id=>fields[id]===key)).value=saved;
        }
        persist(state.run.id);status();
      });
    }
  }
  function question(){
    if(!state.run)return;
    const d=draft();
    if(!$('question').value)delete d.question;
    else d.question={text:$('question').value,scope:selectedScope()};
    persist(state.run.id);
  }
  function submitted(id,text){
    const d=draft(id);
    if(d.question?.text===text){
      delete d.question;persist(id);
      if(state.run?.id===id&&$('question').value===text)$('question').value='';
    }
  }
  function start(run){
    const d=draft(run.id);
    comparisonRequest++;comparison=null;redraw=null;
    editingRun=null;mapDrag=null;
    $('question-corners').replaceChildren();
    $('question').value=d.question?.text||'';
    $('question-scope').value=d.question?.scope?.kind||'run';
    $('ai-include-baseline').checked=false;
    if(d.question?.scope?.kind==='region'){
      const s=d.question.scope;
      if(run.laps.some(l=>l.id===s.lap_id)&&Array.isArray(s.distance_range)){
        state.lap=s.lap_id;state.reference=s.reference_lap_id??null;
        state.zoom=s.distance_range.slice();
      }
    }
    for(const [id,key] of Object.entries(fields)){
      if(d.fields[key]?.value===(run.notes[key]??''))delete d.fields[key];
      $(id).value=d.fields[key]?.value??run.notes[key]??'';
    }
    const selected=d.baseline??run.notes.verdict_context?.baseline?.run_id;
    state.baseline=state.runs.some(r=>r.id===selected&&r.id!==run.id)?selected:null;
    $('baseline-select').value=state.baseline||'';
    $('comparison').innerHTML='<p class="quiet">Choose a baseline from the same car and track layout.</p>';
    $('ai-progress').hidden=true;
    $('cancel-investigation').hidden=true;
    renderVerdict();status();
  }
  function finish(){
    const q=draft().question;
    if(q?.scope?.kind==='corners'){
      for(const o of $('question-corners').options)o.selected=q.scope.corners.includes(o.value);
    }
    updateScopeHint();
    if(state.baseline)void updateComparison();
    if(activeJob)showJobState();
  }
  function bind(){
    for(const id of Object.keys(fields))$(id).addEventListener('input',e=>updateDraft(e.target));
    for(const id of ['question','question-corners','question-scope'])$(id).addEventListener('input',question);
    for(const id of ['verdict','verdict-notes'])$(id).addEventListener('input',recordDecision);
    $('baseline-select').onchange=()=>{
      const d=draft();
      d.baseline=$('baseline-select').value;persist(state.run.id);
      state.baseline=d.baseline||null;comparison=null;
      $('ai-include-baseline').checked=false;
      renderVerdict();
      void updateComparison();
    };
    $('review-reload').onclick=async()=>{
      const id=state.run?.id;
      if(id&&await loadRun(id))notice('Saved session reloaded. Review any draft conflicts before saving.');
    };
  }
  async function settled(id){
    if(pending.has(id))await pending.get(id).catch(()=>{});
  }
  function save(id,notes,extra={}){
    const initial=state.run;
    if(initial?.id!==id)throw new Error('Reopen the session to save this change.');
    const previous=pending.get(id);
    const task=(async()=>{
      const revision=previous?(await previous).revision:initial.notes_revision;
      const result=await post('/api/notes',{id,notes,revision,...extra});
      const d=draft(id);
      for(const [key,value] of Object.entries(notes)){
        if(d.fields[key]?.value===value)delete d.fields[key];
        else if(d.fields[key])d.fields[key].base=value;
      }
      if('verdict' in notes){
        const entry=d.decisions[extra.baseline||''];
        if(entry&&entry.verdict===notes.verdict&&entry.verdict_notes===notes.verdict_notes)
          delete d.decisions[extra.baseline||''];
      }
      persist(id);
      const updated=await runView(id);
      await refreshRuns();
      if(state.run?.id===id){
        state.run=updated;
        for(const [el,key] of Object.entries(fields))if(!d.fields[key])$(el).value=updated.notes[key]??'';
        renderSummaryOnly();renderFindings();renderHistory();renderRuns();
        if('excluded_laps' in notes){
          plotStatsCache.clear();
          renderTelemetry();renderLapPickers();
          window.LapComparison?.runChanged?.(updated);
        }
        status();
        renderVerdict();
        if(state.baseline)await updateComparison();
      }
      return result;
    })();
    pending.set(id,task);
    const clear=()=>{
      if(pending.get(id)===task){
        pending.delete(id);
        if(state.run?.id===id)controls();
      }
    };
    task.then(clear,clear);
    return task;
  }
  async function saveFields(area){
    const run=state.run;
    if(!run)throw new Error('Select a run.');
    const values={};
    for(const [el,key] of Object.entries(fields)){
      if((area==='conditions')!==(key==='manual_conditions'))continue;
      if(conflict(key))throw new Error('Choose a value for each field edited in another window.');
      if($(el).value!==(run.notes[key]??'')||draft().fields[key])values[key]=$(el).value;
    }
    if(!Object.keys(values).length){if(pending.has(run.id))await pending.get(run.id);return;}
    if(area==='brief')$('save-status').textContent='Saving…';
    await save(run.id,values);
  }
  async function changeLap(run,box){
    const id=run.id;
    if(state.run?.id!==id)return;
    const lap=Number(box.dataset.use);
    const selected=new Set(exclusions.get(id)||state.run.notes.excluded_laps);
    box.checked?selected.delete(lap):selected.add(lap);
    exclusions.set(id,selected);
    try{await save(id,{excluded_laps:[...selected].sort((a,b)=>a-b)});}
    catch(error){if(state.run?.id===id)notice(error.message,true);}
    finally{
      if(exclusions.get(id)===selected){
        exclusions.delete(id);
        if(state.run?.id===id)renderLapTable();
      }
    }
  }
  function excluded(run){return exclusions.get(run.id)||new Set(run.notes.excluded_laps);}

  function recordDecision(){
    const id=state.baseline||'',d=draft();
    const previous=d.decisions[id];
    d.decisions[id]={verdict:$('verdict').value,verdict_notes:$('verdict-notes').value,
      token:previous?.token??comparison?.evidence.token};
    persist(state.run.id);
    controls();
  }
  function controls(){
    const item=draft().decisions[state.baseline||''];
    const verdict=$('verdict').value;
    const restricted=['keep','revert'].includes(verdict)&&!comparison?.independent;
    const saved=state.run.notes.verdict_context;
    const token=item?item.token:(saved?.baseline.run_id===state.baseline?saved.token:null);
    const outdated=!!token&&token!==comparison?.evidence.token;
    const valid=comparison?.compatible&&!outdated&&!restricted&&!pending.has(state.run.id);
    $('save-verdict').disabled=!valid;
    $('rebind-verdict').hidden=!(comparison?.compatible&&outdated);
    $('rebind-verdict').onclick=()=>{
      if(!item)return recordDecision();
      item.token=comparison.evidence.token;persist(state.run.id);controls();
    };
    $('verdict').disabled=$('verdict-notes').disabled=!comparison?.compatible;
    $('review-status').textContent=!state.baseline?'Choose a baseline to record your decision.':
      !comparison?'Waiting for a comparison.':!comparison.compatible?'Choose a matching car and layout.':
      outdated?'The evidence changed. Check the updated comparison before reusing this decision.':
      restricted?'Keep or revert requires two independent runs with eligible laps.':
      item?'Unsaved verdict · draft in this tab':'';
    $('ai-baseline-option').hidden=!comparison?.compatible;
    $('ai-baseline-name').textContent=comparison?.compatible?`Include baseline · ${comparison.evidence.baseline.filename}`:'';
  }
  const decisionLabel=value=>({keep:'Keep the change',revert:'Revert the change',inconclusive:'Inconclusive',untested:'Not yet evaluated'})[value]||value;
  function decisionDetails(context){
    const when=context.captured_at?new Date(context.captured_at).toLocaleString():'';
    return `<p class="decision-runs"><b>Tested</b> ${esc(context.current.filename)} <b>Baseline</b> ${esc(context.baseline.filename)}</p>
      <span class="quiet">${delta(context.median_delta)} median · ${esc(when)}</span>
      ${selectionTable(context,'Saved lap selection')}
      ${context.setup_changes?`<details><summary>Setup and warnings at save</summary>
      ${renderChanges(context.setup_changes)}<ul class="warning-list">${context.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul></details>`:''}`;
  }
  function selectionNotes(run){
    const omitted=run.omitted_laps||[];
    const skipped=omitted.map(l=>`<span>L${l.number} · ${esc([...(l.manual?['excluded by hand']:[]),...l.reasons].join(', ')||'flagged')}</span>`);
    return `${skipped.length?`<p>${skipped.join(' / ')}</p>`:''}
      ${run.manual_conditions?`<p>Condition notes · ${esc(run.manual_conditions)}</p>`:''}`;
  }
  function renderVerdict(){
    const r=state.run,n=r.notes,base=state.baseline||'',saved=n.verdict_context,d=draft();
    const entry=d.decisions[base]||((saved?.baseline?.run_id||'')===base?n:{});
    $('verdict').value=entry.verdict||'untested';
    $('verdict-notes').value=entry.verdict_notes||'';
    const notices={baseline_missing:'Baseline removed',current_changed:'This run has changed',
      baseline_changed:'Baseline changed',legacy:'Earlier verdict · no recorded baseline',current:'Saved verdict'};
    let status=r.verdict_state;
    if(saved&&comparison&&saved.baseline.run_id===base&&saved.token!==comparison.evidence.token)
      status=saved.current.revision!==comparison.evidence.current.revision?'current_changed':'baseline_changed';
    const panel=$('saved-decision'),prior=r.experiments||[];
    panel.hidden=status==='none'&&!prior.length;
    panel.classList.toggle('outdated',!['none','current'].includes(status));
    panel.innerHTML=(status==='none'?'':`<strong>${esc(notices[status]||'Saved verdict')} · ${esc(decisionLabel(n.verdict))}</strong>
      ${n.verdict_notes?`<p>${esc(n.verdict_notes)}</p>`:''}${saved?decisionDetails(saved):''}`)+
      (prior.length?`<details><summary>Previous decisions (${prior.length})</summary>${[...prior].reverse().map(old=>
        `<section><strong>${esc(decisionLabel(old.verdict))}</strong>
        <p>${esc(old.verdict_notes||'')}</p>${old.verdict_context?decisionDetails(old.verdict_context):''}</section>`
      ).join('')}</details>`:'');
    controls();
  }
  async function decide(){
    const c=comparison,id=state.run.id;
    if(!c||$('save-verdict').disabled)return;
    $('save-verdict').disabled=true;
    try{
      await save(id,{verdict:$('verdict').value,verdict_notes:$('verdict-notes').value},
        {baseline:c.baseline_id,comparison_token:c.evidence.token});
      if(state.run?.id===id&&state.baseline===c.baseline_id)notice('Experiment verdict saved.');
    }catch(e){
      if(state.run?.id===id){
        notice(e.message,true);
        if(state.baseline===c.baseline_id)await updateComparison();
      }
    }
  }
  function selectionTable(context,title){
    const label=lap=>`L${lap.number}${lap.corrected_boundary?'*':''}`;
    const describe=(name,run)=>`<div><b>${name} · ${esc(run.filename||run.run_id)}</b>
      <p>${run.included.length?run.included.map(l=>`<span title="Session ${l.session} · lap ID ${l.id} · ${l.sample_start==null?'summary only':`samples ${l.sample_start}–${l.sample_stop-1}`}">${label(l)} ${lapTime(l.duration)}</span>`).join('  ·  '):'No eligible laps'}</p>
      <p class="quiet">${run.manual_exclusions.length} excluded by hand · ${run.flagged.length} flagged · ${esc(run.rules||'Earlier rules')} · ${esc(run.recording_sha256?.slice(0,12)||'Summary only')}</p>${selectionNotes(run)}</div>`;
    return `<details class="selection-list"><summary>${title}</summary>${describe('Baseline',context.baseline)}
      ${describe('Current',context.current)}<small>* Timing line corrected. Sample ranges refer to the original recording.</small></details>`;
  }
  function summaryTable(ctx){
    const cell=(v,unit='',digits=1)=>v==null?'—':number(v,digits)+unit;
    return `<div class="table-wrap"><table class="pace-table"><thead><tr><th>Run</th><th>Laps</th><th>Median</th>
      <th>Best</th><th>Std. dev.</th><th>Start fuel¹</th><th>Track temp¹</th></tr></thead><tbody>${['baseline','current'].map(key=>{
      const run=ctx[key],s=run.summary;
      return `<tr><th>${key==='current'?'Current':'Baseline'}</th><td>${s.usable_laps}</td>
        <td>${lapTime(s.median)}</td><td>${lapTime(s.best)}</td><td>${cell(s.stdev,' s',3)}</td>
        <td>${cell(run.median_start_fuel,' L')}</td><td>${cell(run.median_track_temp,' °C')}</td></tr>`;
    }).join('')}</tbody></table></div>
      <p class="quiet">¹ Medians across eligible laps with a recorded value.</p>${selectionTable(ctx,'Inspect included laps')}`;
  }
  function contextInspector(host, report, context){
    const {pairs}=report, limits=context.limits;
    const laps=side=>new Map(report[side].laps.map(l=>[l.id,l]));
    const baseline=laps('baseline'),current=laps('current');
    const name=lap=>`S${esc(lap.session)} L${esc(lap.number)}`;
    const labels=pairs.map(p=>`${name(baseline.get(p.baseline))} → ${name(current.get(p.current))}`);
    host.innerHTML=`<h4>Tire history and traffic</h4>
      <p>Check the same pairs without changing the original match or saved decision.</p>
      <div class="pair-filters">
        <label><input type="checkbox" value="tires"> Same compound · each wheel within ${limits.odometer_m/1000} km</label>
        <label><input type="checkbox" value="controls"> Stable matching controls</label>
        <label><input type="checkbox" value="traffic"> Traffic ≥ ${limits.traffic_m} m throughout</label>
      </div>
      <p class="pair-result" role="status"></p>
      <label>Inspect pair <select class="pair-choice"></select></label>
      <div class="pair-readings"></div>
      <p class="quiet">Wheel odometers at lap start in LF / RF / LR / RR order. A running period starts on track or after a pit exit.
      A reset alone cannot confirm a tire change. Controls require stable ABS and TC settings and brake bias within ${limits.bias_points} percentage point.
      Traffic requires complete readings ahead and behind. Missing evidence fails the selected check.</p>`;
    const choice=host.querySelector('select'),checks=host.querySelectorAll('input');
    const wheel=(r,side)=>side.map(w=>number(r.odometer_m[w]==null?null:r.odometer_m[w]/1000)).join(' / ');
    const setting=(r,key,digits=0)=>{
      const s=r.settings[key];
      if(!s||s.start==null||s.start<0)return '—';
      return number(s.start,digits)+(s.changed?' · changed':'')+(s.complete?'':' · partial');
    };
    const gap=(r,key)=>{
      const t=r.traffic[key];
      if(t?.minimum_m==null)return 'Unknown';
      return number(t.minimum_m)+' m'+(t.known_samples===r.samples?'':' · partial');
    };
    function inspect(){
      const i=choice.selectedIndex,p=pairs[i];
      const b=context.baseline.laps[p.baseline],a=context.current.laps[p.current];
      const row=(title,value)=>`<span>${title}</span><span>${value(b)}</span><span>${value(a)}</span>`;
      const issues=Object.values(context.checks[i]);
      host.querySelector('.pair-readings').innerHTML=`<p>${delta(p.delta_s)} · ${issues.length?issues.map(esc).join(' · '):'All three checks passed'}</p>
        <div class="pair-grid"><b>Recorded</b><b>Baseline</b><b>Current</b>
        ${row('Running period',r=>r.stint??'—')}${row('LF / RF · km',r=>wheel(r,['LF','RF']))}
        ${row('LR / RR · km',r=>wheel(r,['LR','RR']))}
        ${row('Compound ID',r=>setting(r,'PlayerTireCompound'))}
        ${row('Brake bias · %',r=>setting(r,'dcBrakeBias',2))}
        ${row('ABS / TC',r=>setting(r,'dcABS')+' / '+setting(r,'dcTractionControl'))}
        ${row('Closest ahead',r=>gap(r,'CarDistAhead'))}${row('Closest behind',r=>gap(r,'CarDistBehind'))}</div>`;
    }
    function refresh(){
      const index=Math.max(0,choice.selectedIndex), active=[...checks].filter(c=>c.checked).map(c=>c.value);
      const kept=[];
      choice.innerHTML=labels.map((label,i)=>{
        const keep=active.every(k=>!context.checks[i][k]);
        if(keep)kept.push(pairs[i].delta_s);
        return `<option>${label}${keep?'':' · excluded'}</option>`;
      }).join('');
      choice.selectedIndex=index;
      kept.sort((a,b)=>a-b);
      const n=kept.length,mid=(kept[Math.floor((n-1)/2)]+kept[Math.floor(n/2)])/2;
      host.querySelector('.pair-result').textContent=`${n} of ${pairs.length} pairs · ${n?delta(mid)+' median change':'Inconclusive. No pairs pass.'}`;
      inspect();
    }
    checks.forEach(c=>c.onchange=refresh);
    choice.onchange=inspect;
    refresh();
  }

  function bindContext(host,comparison,live){
    const button=host.querySelector('.inspect-context');
    if(!button)return;
    button.onclick=async()=>{
      const box=host.querySelector('.pair-context');
      button.disabled=true;
      box.textContent='Reading original samples…';
      try{
        const query=new URLSearchParams({current:comparison.current_id,baseline:comparison.baseline_id,token:comparison.evidence.token});
        const context=await api('/api/compare/context?'+query);
        if(!live())return;
        contextInspector(box,comparison.matched,context);
        button.remove();
      }catch(e){
        if(live()){box.textContent=e.message;button.disabled=false;}
      }
    };
  }

  function matchedLaps(report){
    const {baseline,current,pairs,rules,unmatched,leave_one_out_s:span}=report;
    const laps=run=>new Map(run.laps.map(l=>[l.id,l]));
    const byId={baseline:laps(baseline),current:laps(current)};
    const label=l=>`S${esc(l.session)} L${esc(l.number)}`;
    const pairRows=pairs.map(pair=>{
      const b=byId.baseline.get(pair.baseline),a=byId.current.get(pair.current);
      const values=(key,digits)=>`${number(b[key],digits)} → ${number(a[key],digits)}`;
      return `<tr><td>${label(b)} → ${label(a)}</td><td>${delta(pair.delta_s)}</td>
        <td data-title="Start (L)">${values('fuel_start_l',2)}</td><td data-title="Track (°C)">${values('TrackTemp',1)}</td>
        <td data-title="Wetness">${esc(a.TrackWetness)}</td>
        <td data-title="Lap times">${lapTime(b.duration)} → ${lapTime(a.duration)}</td></tr>`;
    }).join('');
    const reasons=new Map();
    for(const item of unmatched){
      const key=(item.side==='current'?'Current':'Baseline')+' · '+esc(item.reason);
      if(!reasons.has(key))reasons.set(key,[]);
      reasons.get(key).push(label(byId[item.side].get(item.id)));
    }
    const flip=span&&span[0]<0&&span[1]>0;
    return `<section class="matched-review" aria-label="Matched laps"><h3>Matched laps</h3>
      ${pairs.length?`<p><strong>${delta(report.median_s)}</strong> median paired change · ${report.faster} of ${pairs.length} quicker
      ${report.mad_s==null?' · Single pair':` · Median absolute deviation ${number(report.mad_s,3)} s`}</p>
      ${span?`<p>Drop one pair at a time · ${span[0]===span[1]?'unchanged at '+delta(span[0]):delta(span[0])+' to '+delta(span[1])}
      ${flip?'<b> · The advantage can change sides.</b>':''}</p>`:''}`:`<p>Inconclusive. ${esc(report.reason)}</p>`}
      <p class="quiet">Each lap pairs once. Start fuel within ${rules.fuel_l} L, median track temperature within ${rules.track_c} °C and the same known median wetness.
      Tire age, traffic and driver inputs can still explain time differences.</p>
      ${pairs.length?'<button type="button" class="inspect-context">Check tire history and traffic</button><div class="pair-context"></div>':''}
      ${pairs.length||unmatched.length?`<details><summary>Inspect ${pairs.length} matched ${pairs.length===1?'pair':'pairs'} · ${unmatched.length} unmatched ${unmatched.length===1?'lap':'laps'}</summary>
        <p>Baseline → current · ${esc(baseline.setup_label)} → ${esc(current.setup_label)}</p>
        ${pairs.length?`<div class="table-wrap"><table><thead><tr><th>Session / lap</th><th>Change</th>
          <th>Start (L)</th><th>Track (°C)</th><th>Wetness</th><th>Lap times</th></tr></thead><tbody>${pairRows}</tbody></table></div>`:''}
        ${[...reasons].map(([reason,items])=>`<p><b>${reason}</b> · ${items.join(', ')}</p>`).join('')}
        <p class="quiet">Selection maximizes overlap, then minimizes fuel and temperature gaps relative to their limits. Lap time plays no part in matching. See “Inspect included laps” for sample ranges and exclusions.</p>
      </details>`:''}</section>`;
  }
  async function updateComparison(){
    const current=state.run;
    if(!current)return;
    const id=state.baseline,request=++comparisonRequest,host=$('comparison');
    const live=()=>request===comparisonRequest&&state.run?.id===current.id&&state.baseline===id;
    comparison=null;redraw=null;controls();
    if(!id){host.innerHTML='<p class="quiet">Choose a baseline run to compare.</p>';return;}
    host.textContent='Comparing runs…';
    try{
      const c=await api(`/api/compare?current=${current.id}&baseline=${id}`);
      if(!live())return;
      if(c.evidence.current.revision!==state.run.comparison_revision)
        throw new Error('This session changed in another window. Reload the saved run before comparing.');
      if(!c.compatible){
        comparison=c;
        host.innerHTML=`<div class="review-alert" role="status"><strong>${esc(c.verdict)}</strong><p>${c.blocked.map(esc).join(' ')}</p>
          <p>Lap comparison can still compare cars on the same layout.</p></div>`;
        renderVerdict();return;
      }
      const other=await runView(id);
      if(!live())return;
      if(c.evidence.baseline.revision!==other.comparison_revision)
        throw new Error('The baseline changed while loading. Review the comparison again.');
      comparison=c;
      host.innerHTML=`<div class="compare-pace"><div class="comparison-result">
          <span class="quiet">${esc(c.evidence.current.filename)} minus ${esc(c.evidence.baseline.filename)}</span>
          <strong class="delta">${delta(c.median_delta)}</strong>
          <p>All eligible laps · negative is faster<br>Best-lap change ${delta(c.best_delta)}</p>
          <p><strong>${esc(c.verdict)}</strong></p>
        </div><div>${summaryTable(c.evidence)}</div></div>
        ${matchedLaps(c.matched)}
        <h3>Comparison constraints</h3><ul class="warning-list">${c.warnings.map(w=>`<li>${esc(w)}</li>`).join('')}</ul>
        <h3>Recorded setup differences</h3><p class="quiet">Garage readings and calculated values are separated from candidate adjustable settings.</p>
        ${renderChanges(c.matched.changes.map(c=>({...c,before:c.baseline,after:c.current})))}
        ${c.median_delta==null?'':`<h3>Cross-run traces</h3><p class="quiet">Best eligible laps from each run. Confirm similar fuel and tire state before interpreting.</p>
        <div id="review-trace-label"></div><div id="cross-run-chart"></div>`}`;
      bindContext(host,c,live);
      if(c.median_delta!=null){
        const a=current.laps.find(l=>l.id===c.current.best_lap_id);
        const b=other.laps.find(l=>l.id===c.baseline.best_lap_id);
        const traces=[{...series(a,'Speed','Current',colors.selected),statsRunId:current.id,statsRecording:current.recording?.sha256},
          {...series(b,'Speed','Baseline',colors.reference),statsRunId:other.id,statsRecording:other.recording?.sha256}].filter(x=>x.statChannel);
        let previousWidth=-1;
        redraw=()=>{
          const width=traceWidth(host);
          if(!live()||!host.clientWidth||width===previousWidth)return;
          previousWidth=width;
          const chart=$('cross-run-chart'),label=$('review-trace-label');
          chart.replaceChildren();label.textContent='Loading samples…';
          const statsPromises=Object.fromEntries(traces.map(s=>[s.statsRunId,requestPlotStats({run_id:s.statsRunId,trace_pixels:width,
            lap_ids:[s.statLap],distance_range:[0,100],channels:['Speed']},s.statsRecording)]));
          makeChart(chart,'Best eligible lap speed','km/h',traces,
            {statsPromises,traceLabel:label,range:[0,100]});
        };
        redraw();
      }
      renderVerdict();
    }catch(error){
      if(!live())return;
      comparison=null;host.textContent=error.message;controls();
    }
  }
  function baselineForAI(){
    if(!$('ai-include-baseline').checked)return {};
    if(!comparison?.compatible||comparison.baseline_id!==state.baseline)
      throw new Error('Review the selected baseline before including it in an investigation.');
    return {baseline:comparison.baseline_id,comparison_token:comparison.evidence.token};
  }
  return {start,finish,bind,question,submitted,changeLap,excluded,settled,saveFields,
    draft,persist,status,updateComparison,resize:()=>redraw?.(),decide,baselineForAI};
})();
