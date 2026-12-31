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
  function pairedMedian(xs){
    const sorted=xs.filter(x=>x!=null).sort((a,b)=>a-b),n=sorted.length;
    return n?(sorted[(n-1)>>1]+sorted[n>>1])/2:null;
  }
  const sectorMetrics=[['elapsed_s','Time · s',3],['entry_speed_kph','Entry · km/h',1],
    ['min_speed_kph','Min · km/h',1],['exit_speed_kph','Exit · km/h',1],
    ['braking_s','Brake · s',3],['full_throttle_s','Full gas · s',3],['coasting_s','Coast · s',3]];
  function sectorDiffs(included,k,key){
    return included.flatMap(p=>{
      const a=p.current[k][key],b=p.baseline[k][key];
      return a==null||b==null?[]:[a-b];
    });
  }
  const signed=(v,d)=>v==null?'—':(Number(number(v,d))>0?'+':'')+number(v,d);

  const wheels=['LF','RF','LR','RR'];
  const tireMetrics=[
    ['pressure_kpa',0,'Start pressure · kPa'],['pressure_kpa',1,'End pressure · kPa'],
    ['surface_c',0,'Start surface · °C'],['surface_c',1,'End surface · °C'],
    ['peak_c',null,'Peak surface · °C'],['prior_c',null,'Prior 30 s · °C']
  ];
  const treadMetrics=[
    ['tread_c',0,'Left · °C'],['tread_c',1,'Middle · °C'],['tread_c',2,'Right · °C'],
    ['edge_delta_c',null,'Left − right · °C'],['center_delta_c',null,'Middle − shoulders · °C'],
    ['spread_c',null,'Tread spread · °C']
  ];
  const thermalMetrics=[
    ['mean_c',null,'Prior mean · °C'],['peak_c',null,'Prior peak · °C'],
    ['peak_age_s',null,'Since prior peak · s'],['drop_c',null,'Largest drop · °C'],
    ['reheat_c',null,'Reheat after drop · °C']
  ];
  const eventFields=['extended','sustained'];
  function eventMetrics(context){
    return eventFields.flatMap(field=>{
      const duration=context.sustained_rule?.[field]??'—';
      const suffix=' · '+duration+' s hold';
      return [['drops',null,'Drops'+suffix,field],['rises',null,'Reheats'+suffix,field],
        ['drops_per_min',null,'Drops/min'+suffix,field],['rises_per_min',null,'Reheats/min'+suffix,field],
        ...[['drop_delay_s','Cooling delay (s)'],['reheat_delay_s','Reheat delay (s)'],
          ['confirmation_gap_s','Confirmation gap (s)'],['restored_pct','Drop regained (%)']]
          .map(([k,label])=>[k,null,label+suffix,field,'median'])];
    });
  }
  const onsetNote='Onset is the final 2 °C departure that leads to a confirmed hold. Delay runs from onset to confirmation. Recovery uses completed reheats only and can exceed 100%.';
  const exposureNote='Rates use all observed off-pit time before the lap. Each band shows confirmations per minute, with count and seconds below. Short observations can exaggerate rates. A dash means no usable exposure or insufficient history.';
  const bandLabel=i=>i===10?'Unknown':i*10+'–'+(i+1)*10+'%';
  const exposureSeconds=s=>s>0&&s<.05?'<0.05':number(s,1);
  function exposureBand(report,phase,i){
    const x=report?.exposure;
    return {seconds:x?.by_position_s[i]??null,count:report?.by_position?.[phase]?.[i]??0,
      rate:x?.[phase+'_by_position_per_min'][i]??null};
  }
  function exposureSummary(report,phase){
    if(!report?.exposure)return '—';
    return report.exposure.by_position_s.flatMap((s,i)=>{
      const b=exposureBand(report,phase,i);
      return s>0?[bandLabel(i)+' '+number(b.rate,2)+' ('+b.count+' / '+exposureSeconds(s)+' s)']:[];
    }).join(' · ')||'—';
  }
  function exposureTable(context,pair,metric,wheel){
    const phase=metric[0].split('_')[0],field=metric[3];
    const reports=['baseline','current'].map(side=>context[side].laps[pair[side]].wheel_history?.[wheel]?.[field]);
    const rows=Array.from({length:11},(_,i)=>{
      const [b,a]=reports.map(report=>exposureBand(report,phase,i));
      if(i===10&&!a.seconds&&!b.seconds)return '';
      const cell=v=>v.rate==null?'<td>—</td>':'<td>'+number(v.rate,2)+
        '<small>'+v.count+' / '+esc(exposureSeconds(v.seconds))+' s</small></td>';
      const change=a.rate==null||b.rate==null?null:a.rate-b.rate;
      return '<tr><th scope="row">'+bandLabel(i)+'</th>'+cell(b)+cell(a)+
        '<td'+(change!=null&&Math.abs(change)>=.005?' class="rate-change"':'')+'>'+signed(change,2)+'</td></tr>';
    });
    return '<table><caption>'+esc(metric[2])+' · '+wheel+'</caption><thead><tr><th>Lap %</th>'+
      '<th>Baseline</th><th>Current</th><th>Δ/min</th></tr></thead><tbody>'+rows.join('')+'</tbody></table>';
  }
  function eventNote(context,field){
    const rule=context.sustained_rule;
    if(!rule)return 'Sustained changes unavailable. Reopen the comparison.';
    return 'Each level must hold for '+rule[field]+' s, at least '+rule.change_c+
      ' °C apart. Counts cover this wheel’s history. Temperatures show the latest drop and any recovery. Pit entry ends a sequence. Surface events cannot establish heat cycles.';
  }
  const positionNote='Positions mark observations. A drop may develop over several segments.';
  const trackPoint=p=>p?'L'+p.lap+' · '+p.pct.toFixed(1)+'%':'—';
  function eventPositions(context,event){
    const track=event?.track;
    const span=key=>track?.[key]?.map(trackPoint).join(' → ')??'—';
    const p=track?.confirmed;
    const segment=p&&context.corners?.segments?.find(s=>s.ranges.some(([a,b])=>a<=p.pct%100&&p.pct%100<b));
    return [trackPoint(p)+(segment?' · '+segment.label:''),span('high'),span('low'),span('rise')];
  }
  function positionCounts(report,phase,onset=false){
    const bins=(onset?report?.timing?.onset_by_position:report?.by_position)?.[phase];
    if(!bins)return report?.[phase]===0?'None':'—';
    return bins.flatMap((n,i)=>n?[bandLabel(i)+' × '+n]:[]).join(' · ')||'None';
  }
  function recoveryLabel(t){
    if(!t)return '—';
    if(t.status==='interrupted')return 'Interrupted before reheat';
    if(t.status==='open')return 'Reheat unconfirmed at lap start';
    return number(t.confirmation_gap_s,2)+' s between confirmations · '+number(t.restored_pct,1)+'% of drop regained';
  }
  function timingDetail(report){
    const t=report.timing;
    if(!t)return '';
    const row=(label,format)=>'<dt>'+esc(label)+'</dt>'+[t.drop,t.reheat].map(
      phase=>'<dd>'+esc(phase?format(phase):'—')+'</dd>').join('');
    return '<div class="thermal-timing"><dl><dt>Latest event</dt><dd>Cooling</dd><dd>Reheat</dd>'+
      row('Onset · '+t.departure_c+' °C',p=>trackPoint(p.onset_position))+
      row('Hold starts',p=>trackPoint(p.threshold_position))+
      row('Confirmed',p=>trackPoint(p.confirmed_position))+
      row('Onset to hold',p=>number(p.onset_to_threshold_s,2)+' s')+
      row('Total delay',p=>number(p.onset_to_confirm_s,2)+' s')+
      '</dl><p>'+esc(recoveryLabel(t))+'</p></div>'+
      '<p>Onset estimates · by lap distance</p><dl><dt>Drops</dt><dd>'+esc(positionCounts(report,'drops',true))+
      '</dd><dt>Reheats</dt><dd>'+esc(positionCounts(report,'rises',true))+'</dd></dl>';
  }
  const driverChannels=[['Throttle','Throttle · pp'],['Brake','Brake · pp'],
    ['SteeringWheelAngle','Steering |°|'],['Speed','Speed · km/h']];
  const driverNote='Onset lap minus previous lap at the same position. Compare the 2 s before onset with the surface change over the next 2 s. Positive ρ means larger input differences tend to accompany more warming or less cooling. Rank correlation needs five pairs with variation. Inputs can change together, so this cannot establish cause.';
  function driverCells(group,key){
    const c=group?.channels[key];
    return [signed(c?.median_delta??null,2),number(c?.n??0,0),signed(c?.rho??null,2)];
  }
  function missedPairs(group){
    const reasons=[['no_previous_position','no matching position'],['incomplete_window','incomplete or overlapping windows'],
      ['no_valid_inputs','no shared inputs']];
    return reasons.filter(([k])=>group.skipped[k]).map(([k,label])=>label+' × '+group.skipped[k]).join(' · ');
  }
  const cornerNote='Both passes must land in the same corner. Each lap contributes one median per channel. ρ needs five laps with variation. The two-second windows can extend beyond the corner.';
  function cornerRows(map,group){
    const zones=group?.corners?.groups;
    return zones?(map?.segments||[]).filter(s=>zones[s.id]).map(s=>[s,zones[s.id]]):[];
  }
  const cornerBounds=s=>s.ranges.map(r=>r.map(v=>number(v,2)).join('–')+'%').join(' + ');
  function cornerDetail(map,group,title,row,source){
    if(!group.corners)return '<p>Corner breakdown needs a saved or confirmed comparison map.</p>';
    const {outside,different_corner}=group.corners;
    const summary=cornerRows(map,group).map(([s,c])=>
      '<details class="corner-input"><summary>'+esc(s.label)+' · '+c.paired+' paired · '+c.laps+
      (c.laps===1?' lap':' laps')+' · '+esc(cornerBounds(s))+'</summary><p>Median difference in surface change · '+
      signed(c.median_change_delta_c,2)+' °C</p><div role="table" aria-label="'+esc(s.label)+' '+title+' inputs">'+
      row(['Before onset','Median Δ','Laps','ρ'],true)+
      driverChannels.map(([key,label])=>row([label,...driverCells(c,key)])).join('')+
      '</div></details>').join('');
    return '<div class="corner-inputs"><strong>By corner · '+title+' · '+esc(source)+'</strong>'+
      (summary||'<p>No pairs inside the same corner.</p>')+
      (outside||different_corner?'<p>Outside corners · '+outside+' &nbsp; Across a boundary · '+different_corner+'</p>':'')+
      (summary?'<p>'+esc(cornerNote)+'</p>':'')+'</div>';
  }
  function driverDetail(report,map,source){
    if(!report.driver)return '';
    const phases=['drops','rises'].map((phase,i)=>{
      const group=report.driver[phase];
      if(!report[phase])return '';
      const title=i?'Reheat':'Cooling',pair=group.last_pair;
      const skipped=missedPairs(group);
      const heading='<h5>'+title+' · '+group.paired+' of '+report[phase]+' paired</h5>'+
        (skipped?'<p>Skipped · '+esc(skipped)+'</p>':'');
      if(!pair)return heading+'<p>No comparable previous pass with usable inputs.</p>';
      const row=(values,header=false)=>'<div role="row">'+values.map((value,j)=>
        '<span role="'+(header?'columnheader':j?'cell':'rowheader')+'">'+esc(value)+'</span>').join('')+'</div>';
      return heading+'<p>Median difference in surface change · '+signed(group.median_change_delta_c,2)+' °C</p>'+
        '<div role="table" aria-label="'+title+' input differences">'+
        row(['Before onset','Median Δ','Pairs','ρ'],true)+
        driverChannels.map(([key,label])=>row([label,...driverCells(group,key)])).join('')+
        '</div><p>Last pair · '+esc(trackPoint(pair.event))+' vs '+esc(trackPoint(pair.previous))+'</p>'+cornerDetail(map,group,title,row,source);
    }).join('');
    return '<details class="driver-study"><summary>Inputs vs previous lap</summary>'+phases+
      '<p>'+esc(driverNote)+' Pedals use percentage points (pp). Steering uses absolute wheel angle.</p></details>';
  }
  const windowNote='Each column averages inputs before onset and measures surface change afterward for the same duration. Values are median differences, event minus reference. Each channel uses the same laps across widths. Pedals use percentage points (pp). Rank correlation (ρ) needs five laps with variation and cannot establish cause.';
  function controlNote(study){
    return 'Non-event passes come from the preceding '+study.lookback+' laps, with no confirmed onset in this corner and no overlapping change near the reference. A lap is used once per corner and direction. The two comparisons can use different events.';
  }
  function windowRows(map,study){
    return ['drops','rises'].flatMap((phase,j)=>(map.segments||[]).filter(s=>study[phase][s.id])
      .map(s=>[s,j?'Reheat':'Cooling',study[phase][s.id]]));
  }
  function skippedControls(g){
    const labels={short_event:'incomplete event window',repeat_lap:'already paired on lap',no_control:'no eligible pass'};
    return Object.entries(g.skipped).map(([k,n])=>labels[k]+' × '+n).join(' · ');
  }
  function stateRule(study){
    const r=study.state_rule;
    return 'At '+r.lead_s+' s before onset, match surface temperature within '+r.surface_c+' °C, the preceding '+
      r.history_s+' s mean within '+r.mean_c+' °C and wheel distance within '+number(r.distance_m/1000,0)+
      ' km. Choose the closest combined match from eligible non-event passes in the last '+study.lookback+' laps.';
  }
  function stateMiss(g){
    const labels={short_event:'incomplete event window',repeat_lap:'already paired on lap',missing_history:'missing history',
      no_control:'no eligible pass',outside_limits:'outside state limits'};
    return Object.entries(g.state_skipped).map(([k,n])=>labels[k]+' × '+n).join(' · ');
  }
  function stateDetail(study,map,source,table){
    if(!study.state_rule)return '';
    const entries=windowRows(map,study);
    const count=entries.reduce((sum,[,,g])=>sum+(g.state?.pairs||0),0);
    return '<details class="state-review"><summary>Initial tire state · '+count+' matched</summary>'+
      '<p>'+esc(stateRule(study))+'</p>'+entries.map(([s,phase,g])=>{
        const m=g.state,miss=stateMiss(g);
        const heading='<details class="corner-input"><summary>'+esc(s.label)+' · '+phase+' · '+(m?.pairs||0)+
          ' of '+g.events+' matched</summary><p>'+esc(source)+' · '+esc(cornerBounds(s))+'</p>';
        const end=(miss?'<p>Unmatched · '+esc(miss)+'</p>':'')+'</details>';
        if(!m)return heading+end;
        const metrics=[['surface_c','Surface °C',1],['mean_c','Prior mean °C',1],['distance_m','Distance km',1000]];
        const row=(values,h=false)=>'<div role="row">'+values.map((v,i)=>'<span role="'+
          (h?'columnheader':i?'cell':'rowheader')+'">'+esc(v)+'</span>').join('')+'</div>';
        return heading+'<p>Last match · Event L'+m.last_laps[0]+' vs control L'+m.last_laps[1]+'</p>'+
          '<div role="table" aria-label="Initial tire readings">'+row(['Last pair','Event','Control','Med gap'],true)+
          metrics.map(([k,label,scale])=>row([label,...[m.last_event,m.last_reference,m.median_gaps].map(x=>number(x[k]/scale,2))])).join('')+
          '</div><p>Median absolute gaps across matched pairs. Distance uses the recorded wheel odometer.</p>'+
          table('State matched',m)+end;
      }).join('')+'</details>';
  }
  function setupNote(context){
    const s=context.thermal_setup;
    if(s?.status==='same')return 'Recorded setup settings match. Fuel load and readouts are excluded.';
    if(s?.status==='different')return s.changed.length+' recorded setup value'+(s.changed.length===1?' differs':'s differ')+
      '. Excluded from same-setup validation.';
    return 'Setup evidence incomplete. Excluded from same-setup validation.';
  }
  function serviceState(entry){
    if(!entry)return 'Unknown';
    return (entry.state==='reused'?'Reused':'New')+' · '+entry.tire;
  }
  function logView(context,p,interactive){
    const sides=['baseline','current'],names=['Baseline','Current'];
    const records=sides.map(k=>context[k].laps[p[k]].documented_tires||{});
    const all=records.flatMap(x=>Object.values(x));
    const count=all.filter(x=>x.state==='reused').length;
    const note=all.length?count+' reused · '+all.length+' of 8 documented':'No confirmed tire history at lap start';
    const detail=sides.map((k,i)=>{
      const log=context[k].service_log;
      const items=(context[k].laps[p[k]].service_records||[]).map(x=>'<p>'+esc(x.wheel)+' · '+
        (x.sample?'Stall sample '+x.sample:'Log start')+' · '+esc(x.state)+' · '+esc(x.tire)+
        ' · '+esc(x.source)+(x.prior_use?' · Prior use '+esc(x.prior_use):'')+'</p>').join('');
      if(log?.error)return '<p>'+names[i]+' · Service sheet unavailable. '+esc(log.error)+'</p>';
      const button=interactive&&log&&!log.entries?'<button type="button" data-sheet="'+k+'">'+names[i]+' template</button>':'';
      return (items?'<strong>'+names[i]+'</strong>'+items:'')+button;
    }).join('');
    return '<details class="service-ledger"'+(interactive?'':' open')+'><summary>Tire service log · '+note+'</summary>'+
      historyTable('Documented at installation',['Wheel',...names],wheels.map(w=>[w,...records.map(r=>serviceState(r[w]))]))+
      '<p>Reuse requires a service record and a prior-use reference. Distance resets alone leave identity unknown.</p>'+
      detail+(interactive?'<p>Keep only documented rows. Enter a tire ID, source and state (new, reused or retained). For reused tires, fill in prior_use. Save the JSON in data/tire-service/ with its original filename, then reopen the comparison.</p>':'')+'</details>';
  }
  function serviceSheet(run){
    const entries=[];
    const add=(sample,wheel)=>entries.push({sample,wheel,tire:'',state:'',source:'',prior_use:''});
    wheels.forEach(w=>add(0,w));
    for(const stop of run.service_stops)for(const w of wheels)add(stop.sample_start,w);
    const sha=run.service_log.recording_sha256;
    const body=JSON.stringify({version:1,recording_sha256:sha,entries},null,2);
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([body],{type:'application/json'}));
    link.download=sha+'.json';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),1000);
  }
  function sessionDetail(context,i,field){
    const check=context.thermal_sessions?.[i];
    if(!check)return '';
    const message={same:'Both recordings share a session.',unknown:'A confirmed session ID is missing.',
      incompatible:'Car or build evidence is missing or differs.',different:'Distinct session IDs.'}[check.relation];
    const rows=check.rows.filter(r=>r.hold===field);
    const strict=rows.filter(r=>context.thermal_setup?.status==='same'&&['new','reused'].includes(r.service)).length;
    const note='Compare the two-second surface change difference for state-matched passes. Each run needs '+
      check.min_laps+' matched laps on the same wheel and corner. This pair is exploratory.';
    return '<details class="session-thermal"><summary>Session check · '+esc(message)+'</summary><p><strong>'+esc(setupNote(context))+'</strong></p>'+
      (context.thermal_setup?.differences?.length?'<details class="setup-contrast"><summary>Changed setup values</summary>'+
        historyTable('Setup values',['Setting','Baseline','Current'],context.thermal_setup.differences)+'</details>':'')+
      '<p>'+strict+' of '+rows.length+' comparisons match setup and documented tire use. '+esc(note)+'</p>'+
      (rows.length?historyTable('State-matched differences · °C',['Turn','Wheel','Tires','Base','Current','Δ'],rows.map(r=>[
        (context.corners.segments.find(s=>s.id===r.corner)?.label||'—')+' · '+(r.phase==='drops'?'Cooling':'Reheat'),
        r.wheel,r.service||'unknown',...[r.baseline_c,r.current_c,r.error_c].map(v=>signed(v,2))])):
        '<p>No qualifying cross-session comparison.</p>')+'</details>';
  }
  function windowDetail(study,map,source){
    if(!study)return '';
    const table=(label,data)=>{
      if(!data)return '<p>'+label+' · No comparable passes</p>';
      const row=(head,cells,header=false)=>'<div role="row"><span role="'+(header?'columnheader':'rowheader')+'">'+esc(head)+'</span>'+
        cells.map(cell=>'<span role="'+(header?'columnheader':'cell')+'">'+cell+'</span>').join('')+'</div>';
      return '<h5>'+label+' · '+data.pairs+' paired · '+data.laps+(data.laps===1?' lap':' laps')+'</h5>'+
        '<div role="table" aria-label="'+label+' window comparison">'+row('Window',study.seconds.map(v=>v+' s'),true)+
        row('Surface Δ °C',data.change_c.map(v=>signed(v,2)))+
        driverChannels.map(([k,title])=>{
          const c=data.channels[k];
          return c?row(title+(c.laps!==data.laps?' ('+c.laps+' laps)':''),c.delta.map((v,i)=>
            signed(v,2)+'<small>ρ '+signed(c.rho[i],2)+'</small>')):'';
        }).join('')+'</div>';
    };
    return '<details class="window-study"><summary>Time windows and non-event passes</summary>'+
      '<p>'+esc(windowNote)+'</p>'+stateDetail(study,map,source,table)+windowRows(map,study).map(([s,phase,g])=>
        '<details class="corner-input"><summary>'+esc(s.label)+' · '+phase+' · '+g.events+(g.events===1?' event':' events')+
        '</summary><p>'+esc(source)+' · '+esc(cornerBounds(s))+'</p>'+table('Previous lap',g.previous)+
        table('Non-event',g.control)+(skippedControls(g)?'<p>Unmatched · '+esc(skippedControls(g))+'</p>':'')+
        '</details>').join('')+'<p>'+esc(controlNote(study))+'</p></details>';
  }
  function eventLocations(context,lap,field,run){
    const rows=wheels.map(w=>{
      const report=lap.wheel_history?.[w]?.[field],latest=report?.latest;
      if(!latest)return '';
      const [where,...windows]=eventPositions(context,latest);
      const pct=latest.track?.confirmed?.pct;
      const rail=pct==null?'':'<svg class="drop-rail" aria-hidden="true" viewBox="0 0 100 10" preserveAspectRatio="none">'+
        '<path d="M0 5H100"/><line x1="'+pct+'" x2="'+pct+'" y1="0" y2="10"/></svg>';
      return '<details class="drop-location"><summary><strong>'+w+'</strong> · '+
        (where==='—'?'Position unavailable':esc(where))+rail+'</summary><dl>'+
        ['High','Lowest','Reheat'].map((phase,i)=>'<dt>'+phase+'</dt><dd>'+esc(windows[i])+'</dd>').join('')+
        '</dl>'+timingDetail(report)+'<p>All confirmations · by lap distance</p><dl><dt>Drops</dt><dd>'+esc(positionCounts(report,'drops'))+
        '</dd><dt>Reheats</dt><dd>'+esc(positionCounts(report,'rises'))+'</dd></dl>'+driverDetail(report,context.corners,w+' · '+run)+
        windowDetail(report.windows,context.corners,w+' · '+run)+'</details>';
    }).join('');
    return rows?'<div class="drop-positions"><p>Latest drop confirmed · lap position</p>'+rows+'</div>':'';
  }
  const thermalNote='Off-pit surface readings before lap start. Drop is the largest fall from an earlier high. Reheat is the largest rise from that low. A change can span a stop. Surface readings alone cannot establish heat cycles.';
  const treadNote='Lap averages use elapsed time. Spread tracks the hottest minus coolest point at each instant. Shoulders use the mean of left and right.';
  function tireValues(context,p,w,metric){
    const [key,index]=metric;
    const get=side=>{
      const lap=context[side].laps[p[side]];
      const source=metric[3]?lap.wheel_history?.[w]?.[metric[3]]:
        thermalMetrics.includes(metric)?lap.wheel_history?.[w]?.thermal:lap.tire_readings?.[w];
      if(metric[4]==='median')return source?.timing?.medians?.[key]??null;
      const value=key.endsWith('_per_min')?source?.exposure?.[key]:source?.[key];
      return (index===null?value:value?.[index])??null;
    };
    const b=get('baseline'),a=get('current');
    return [b,a,b==null||a==null?null:a-b];
  }
  const serviceNote='Likely change requires a distance reset to zero with a pressure drop of at least 5 kPa and a surface drop of at least 5 °C. Heat cycles remain unknown.';
  const exitHeaders=['Wheel','Requested','Exit','+30 s','+60 s'];
  const exitNote='Requested shows the tire selection at stall entry. Tread readings stop at lap start. A dash means the reading is unavailable.';
  const serviceHeaders=['Wheel','Evidence','kPa in → out','°C in → out'];
  function earlierStops(context,pairs){
    return ['baseline','current'].flatMap(side=>{
      const run=context[side];
      const cutoffs=new Map();
      for(const p of pairs){
        const lap=run.laps[p[side]];
        for(const id of lap.stop_indices||[])cutoffs.set(id,Math.max(cutoffs.get(id)??0,lap.sample_start));
      }
      return [...cutoffs.keys()].sort((a,b)=>a-b).map(id=>{
        const stop=run.service_stops[id];
        const label=(side==='baseline'?'Baseline':'Current')+' · Stop '+(id+1)+' · '+number(stop.duration_s)+' s';
        const span=v=>v?v.map(n=>number(n)).join(' → '):'—';
        const rows=wheels.map(w=>{
          const r=stop.wheels[w];
          return [w,r.evidence,span(r.pressure_kpa),span(r.surface_c)];
        });
        const observed=(stop.after_exit||[]).filter(pt=>pt.sample<=cutoffs.get(id));
        const exitRows=wheels.map(w=>[w,stop.wheels[w].requested??'Unknown',
          ...[0,30,60].map(offset=>number(observed.find(pt=>pt.offset_s===offset)?.surface_c[w]??null))]);
        return {label,rows,exitRows,sample:stop.sample_start};
      });
    });
  }
  const wheelHistoryHeaders=['Wheel','Since','km','Track min','Peak °C'];
  const wheelHistoryNote='A stop number marks a likely tire change. Distance includes pit road. Track minutes and peak tread temperature exclude pit road. History may cover only part of the tire’s life.';
  function wheelHistoryRows(lap){
    return wheels.map(w=>{
      const row=lap.wheel_history?.[w];
      return row?[w,row.origin,number(row.distance_m/1000,2),number(row.outside_pit_s/60,1),number(row.peak_c??null)]:
        [w,'Unknown','—','—','—'];
    });
  }
  const installationNote='Stop numbers belong to each recording. A match compares observed changes, compound and distance. Check the service log for documented identity and prior use.';
  function installationRows(lap){
    const set=lap.tire_installation;
    if(!set)return ['Unavailable','No fitting evidence'];
    const parts=set.groups.map(g=>'Stop '+g.stop+' · '+g.wheels.join(' + '));
    if(set.initial.length)parts.push('Log start · '+set.initial.join(' + '));
    if(set.unresolved.length)parts.push('Unresolved · '+set.unresolved.join(' + '));
    return [set.status,parts.join(' / ')];
  }
  function installationResult(context,i,b,a){
    if(!b.tire_installation||!a.tire_installation)return 'Tire change evidence unavailable';
    const reason=context.checks[i].installation||'Matching tire changes, compound and distance';
    const gaps=wheels.map(w=>Math.abs(a.odometer_m[w]-b.odometer_m[w]));
    if(!gaps.every(Number.isFinite))return reason+' · Incomplete wheel distances';
    const gap=Math.max(...gaps);
    if(!gap)return reason+' · Equal wheel distances';
    const names=wheels.filter((w,j)=>gaps[j]===gap).join(' + ');
    return reason+' · Largest gap '+names+' '+number(gap/1000,2)+' km';
  }
  function installationView(host,b,a,result){
    host.innerHTML='<h4>Tire changes at lap start</h4>'+
      [['Baseline',b],['Current',a]].map(([name,lap])=>{
        const [status,origins]=installationRows(lap);
        return '<div><b>'+name+'</b><span>'+esc(status)+'</span><span>'+esc(origins)+'</span></div>';
      }).join('')+'<p>'+esc(result)+'</p><p class="quiet">'+installationNote+'</p>';
  }
  function wheelHistory(host,baseline,current){
    const open=host.querySelector('details')?.open;
    host.innerHTML=`<details ${open?'open':''}><summary>Wheel history at lap start</summary>
      ${[['Baseline',baseline],['Current',current]].map(([caption,lap])=>historyTable(caption,wheelHistoryHeaders,wheelHistoryRows(lap))).join('')}
      <p class="quiet">${wheelHistoryNote}</p></details>`;
  }
  function serviceHistory(host,stops){
    const open=host.querySelector('details')?.open;
    host.innerHTML=stops.length?`<details ${open?'open':''}><summary>Earlier pit stops (${stops.length})</summary>
      ${stops.map(s=>historyTable(s.label,serviceHeaders,s.rows)+
        historyTable('Tread after pit exit · °C',exitHeaders,s.exitRows)).join('')}
      <p class="quiet">${exitNote}</p><p class="quiet">${serviceNote}</p></details>`:'';
  }
  function historyTable(caption,headers,rows){
    return `<table><caption>${esc(caption)}</caption>
      <thead><tr>${headers.map(h=>'<th>'+h+'</th>').join('')}</tr></thead>
      <tbody>${rows.map(([w,...values])=>`<tr><th scope="row">${esc(w)}</th>${values.map(v=>'<td>'+esc(v)+'</td>').join('')}</tr>`).join('')}</tbody></table>`;
  }
  function tireInspector(host,pairs,context){
    const events=eventMetrics(context);
    const metrics=[...tireMetrics,...treadMetrics,...thermalMetrics,...events];
    const options=list=>list.map(m=>`<option value="${metrics.indexOf(m)}">${m[2]}</option>`).join('');
    host.innerHTML=`<div class="tire-heading"><h4>Tire condition</h4>
      <select aria-label="Tire measurement"><optgroup label="Lap readings">${options(tireMetrics)}</optgroup>
      <optgroup label="Across the tread · lap mean">${options(treadMetrics)}</optgroup>
      <optgroup label="Thermal history · before lap">${options(thermalMetrics)}</optgroup>
      <optgroup label="Sustained surface changes">${options(events.filter(m=>!m[4]))}</optgroup>
      <optgroup label="Onset and recovery · wheel medians">${options(events.filter(m=>m[4]))}</optgroup></select></div>
      <div class="tire-result"></div>
      <div class="tread-profile"></div>
      <div class="thermal-exposure" hidden>
        <div role="group" aria-label="Exposure by wheel">${wheels.map(w=>`<button type="button">${w}</button>`).join('')}</div>
        <p class="quiet">${esc(exposureNote)}</p><div class="exposure-bands"></div>
      </div>
      <div class="session-check"></div><div class="thermal-detail"></div>
      <p class="quiet tire-hint"></p>`;
    const select=host.querySelector('select'),exposure=host.querySelector('.thermal-exposure');
    let wheel=wheels[0];
    function render(i,indices){
      const metric=metrics[Number(select.value)],profile=treadMetrics.includes(metric);
      const points=(w,side)=>treadMetrics.slice(0,3).map(m=>number(tireValues(context,pairs[i],w,m)[side])).join(' / ');
      host.querySelector('.tread-profile').innerHTML=profile?`
        <table><caption>Lap mean · Left / Middle / Right · °C</caption>
        <thead><tr><th>Wheel</th><th>Baseline</th><th>Current</th></tr></thead>
        <tbody>${wheels.map(w=>`<tr><th scope="row">${w}</th><td>${points(w,0)}</td><td>${points(w,1)}</td></tr>`).join('')}</tbody></table>`:'';
      const event=metric[3],thermal=thermalMetrics.includes(metric)||event;
      const rate=metric[0].endsWith('_per_min'),median=metric[4]==='median',digits=rate||median?2:event?0:1;
      exposure.hidden=!rate;
      if(rate){
        const buttons=exposure.querySelectorAll('button');
        const show=w=>{
          wheel=w;
          buttons.forEach(btn=>btn.setAttribute('aria-pressed',String(btn.textContent===w)));
          exposure.querySelector('.exposure-bands').innerHTML=exposureTable(context,pairs[i],metric,w);
        };
        buttons.forEach(btn=>btn.onclick=()=>show(btn.textContent));
        show(wheel);
      }
      host.querySelector('.session-check').innerHTML=event?sessionDetail(context,i,event):'';
      host.querySelector('.thermal-detail').innerHTML=thermal?['baseline','current'].map(side=>{
        const lap=context[side].laps[pairs[i][side]];
        const readings=wheels.map(w=>{
          if(event){
            const e=lap.wheel_history?.[w]?.[event];
            return [w,e?.drops??'—',e?.rises??'—',...['high_c','low_c','rise_c'].map(k=>number(e?.latest?.[k]??null))];
          }
          const t=lap.wheel_history?.[w]?.thermal;
          return [w,...['mean_c','peak_c','drop_c','reheat_c'].map(k=>number(t?.[k]??null))];
        });
        const run=side==='baseline'?'Baseline':'Current';
        if(event)return historyTable(run+' · latest sustained levels in °C',
          ['Wheel','Drops','Rises','High','Low','Rise to'],readings)+eventLocations(context,lap,event,run);
        return historyTable(run+' · prior surface °C',
          ['Wheel','Mean','Peak','Drop','Reheat'],readings);
      }).join(''):'';
      host.querySelector('.tire-hint').textContent=(event?eventNote(context,event)+' '+positionNote+' '+onsetNote:thermal?thermalNote:profile?treadNote:
        'Surface uses the mean across the tread. Prior 30 s covers continuous running before the lap.')+
        (event?' A dash means insufficient history or no confirmed level.':thermal?' A dash means insufficient readings or no later observation.':' A dash means the reading was missing, fixed or incomplete.');
      const rows=wheels.map(w=>{
        const [b,a,d]=tireValues(context,pairs[i],w,metric);
        const diffs=indices.map(j=>tireValues(context,pairs[j],w,metric)[2]).filter(v=>v!=null);
        return `<tr><th scope="row">${w}</th><td>${number(b,digits)}</td><td>${number(a,digits)}</td><td>${signed(d,digits)}</td>
          <td>${signed(pairedMedian(diffs),rate||median?2:1)}${diffs.length!==indices.length?' ('+diffs.length+')':''}</td></tr>`;
      });
      host.querySelector('.tire-result').innerHTML=`<table><thead><tr><th>Wheel</th><th>Baseline</th><th>Current</th>
        <th>Δ pair</th><th>Median Δ</th></tr></thead><tbody>${rows.join('')}</tbody></table>
        <p>${median?'Wheel history medians · ':''}${indices.includes(i)?'Selected pair':'Selected pair excluded'} · Median across ${indices.length} retained pair${indices.length===1?'':'s'}. Counts in parentheses show partial coverage.</p>`;
      select.onchange=()=>render(i,indices);
    }
    return render;
  }

  function exportExperiment(report,context,indices,filters){
    const {baseline:b,current:a,pairs,changes,rules}=report,map=context.corners;
    const table=(headers,rows)=>`<div class="sheet"><table><thead><tr>${headers.map(h=>'<th>'+esc(h)+'</th>').join('')}</tr></thead>
      <tbody>${rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v??'—')+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
    const tireTable=metrics=>table(['Wheel',...metrics.map(m=>m[2])],wheels.map(w=>[w,...metrics.map(m=>{
      const ds=indices.map(j=>tireValues(context,pairs[j],w,m)[2]).filter(v=>v!=null);
      return signed(pairedMedian(ds),m[4]||m[0].endsWith('_per_min')?2:1)+' ('+ds.length+')';
    })]));
    const fields=values=>values.length?table(['Group','Field','Baseline','Current'],values.map(c=>[c.group,c.setting,c.baseline,c.current])):'No recorded differences.';
    const deltas=indices.map(i=>pairs[i].delta_s),med=pairedMedian(deltas);
    const segmentRows=indices.map(i=>map.pairs?.[i]).filter(p=>p&&!p.error);
    const lap=(run,id)=>run.laps.find(l=>l.id===id);
    const label=l=>'S'+l.session+' L'+l.number;
    const thermalRows=(values,field='thermal')=>indices.flatMap(i=>
      [['Baseline',b,'baseline'],['Current',a,'current']].flatMap(([name,run,key])=>{
        const id=pairs[i][key],row=context[key].laps[id];
        return wheels.map(w=>[name,label(lap(run,id)),w,...values(row.wheel_history?.[w]?.[field])]);
      }));
    const cornerInputs=field=>{
      const rows=[];
      for(const i of indices)for(const [name,run,key] of [['Baseline',b,'baseline'],['Current',a,'current']]){
        const id=pairs[i][key],history=context[key].laps[id].wheel_history;
        for(const w of wheels)for(const phase of ['drops','rises']){
          const group=history?.[w]?.[field]?.driver?.[phase];
          for(const [segment,c] of cornerRows(map,group)){
            rows.push([name,label(lap(run,id)),w,phase==='drops'?'Cooling':'Reheat',segment.label+' · '+cornerBounds(segment),
              c.paired,c.laps,signed(c.median_change_delta_c,2),
              ...driverChannels.map(([k])=>c.channels[k]?driverCells(c,k).join(' / '):'—')]);
          }
        }
      }
      if(!rows.length)return '';
      return '<h4>Inputs by corner</h4><p>'+esc(cornerNote)+' Cells show median difference / laps / ρ.</p>'+
        table(['Run','Lap','Wheel','Phase','Corner','Pairs','Laps','Surface Δ °C',...driverChannels.map(c=>c[1])],rows);
    };
    const windowInputs=field=>{
      const rows=[];
      let note='';
      for(const i of indices)for(const [name,run,key] of [['Baseline',b,'baseline'],['Current',a,'current']]){
        const id=pairs[i][key],history=context[key].laps[id].wheel_history;
        for(const w of wheels){
          const study=history?.[w]?.[field]?.windows;
          if(!study)continue;
          note=controlNote(study)+(study.state_rule?' '+stateRule(study):'');
          for(const [segment,phase,g] of windowRows(map,study)){
            for(const [labelRef,data] of [['Previous lap',g.previous],['Non-event',g.control],['State matched',g.state]]){
              let reference=labelRef;
              if(labelRef==='State matched'&&g.state_skipped){
                if(data){
                  const gaps=data.median_gaps;
                  reference+=' · L'+data.last_laps[0]+' vs L'+data.last_laps[1]+' · median gaps '+number(gaps.surface_c,2)+' °C / '+number(gaps.mean_c,2)+' °C / '+
                    number(gaps.distance_m/1000,2)+' km';
                }
                if(stateMiss(g))reference+=' · '+stateMiss(g);
              }
              const prefix=[name,label(lap(run,id)),w,phase,segment.label+' · '+cornerBounds(segment),reference];
              if(!data){
                rows.push([...prefix,'0 / '+g.events,...Array(7).fill('—')]);
                continue;
              }
              const series=values=>values.map(v=>signed(v,2)).join(' / ');
              rows.push([...prefix,data.pairs+' / '+g.events,data.laps,series(data.change_c),
                ...driverChannels.map(([k])=>{
                  const c=data.channels[k];
                  return c?c.laps+' laps · '+series(c.delta)+' · ρ '+series(c.rho):'—';
                }),data.last_samples.join(' vs ')]);
            }
          }
        }
      }
      return rows.length?'<h4>Time windows and non-event passes</h4><p>'+esc(windowNote)+' '+esc(note)+
        ' Series run in order 1 / 2 / 3 seconds.</p>'+table(['Run','Lap','Wheel','Phase','Corner','Reference','Pairs / events',
          'Laps','Surface Δ °C',...driverChannels.map(c=>c[1]),'Last samples'],rows):'';
    };
    const summarizePair=(p,i)=>{
      const x=lap(b,p.baseline),y=lap(a,p.current);
      const span=l=>l.sample_start+'–'+l.sample_stop;
      return [label(x)+' → '+label(y),indices.includes(i)?'In':'Out',delta(p.delta_s),
        [x,y].map(l=>number(l.fuel_start_l,2)).join(' → '),[x,y].map(l=>number(l.TrackTemp,1)).join(' → '),
        x.TrackWetness,span(x)+' → '+span(y),
        [...Object.values(context.checks[i]),map.pairs?.[i]?.error].filter(Boolean).join(' · ')||'Clear'];
    };
    const body=`<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
      <title>Stint · Setup experiment</title><style>
      body{max-width:1100px;margin:4% auto;padding:0 3%;font:15px/1.45 system-ui;color:#142639;overflow-wrap:anywhere}
      h1,h2{line-height:1.2}h2{margin-top:1.6em}strong{color:#006067}table{font-size:13px;width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
      th,td{padding:6px;text-align:left;border-bottom:1px solid #bbc8ce}th{background:#edf4f5}
      .scroll-tip{display:none}@media screen and (max-width:760px){.scroll-tip{display:block;margin-bottom:6px}.sheet{overflow:auto}.sheet:first-of-type table{width:100%;font-size:12px}.sheet:first-of-type td{padding:3px}table{font-size:13px;width:max-content;min-width:100%}td,th{padding:6px;max-width:180px}td:first-child,th:first-child{position:sticky;left:0;background:#edf4f5}}
      @media print{body{font-size:10pt}table{font-size:8pt}tr{break-inside:avoid}h2{break-after:avoid}}
      </style><body><small>STINT / SETUP EXPERIMENT · ${new Date().toISOString()}</small>
      <h1>${esc(b.setup_label)} → ${esc(a.setup_label)}</h1>
      <p><strong>${med==null?'Inconclusive':delta(med)+' median change'}</strong> · ${indices.length} of ${pairs.length} pairs retained · ${deltas.filter(v=>v<0).length} quicker</p>
      <p>Current minus baseline. Negative time is quicker. Each lap pairs once within ${rules.fuel_l} L and ${rules.track_c} °C at the same known wetness. Active checks · ${esc(filters.join(' / ')||'none')}.</p>
      <p>Observed comparison only. Driver inputs, tire state, traffic and conditions can affect the result. Temporary filters are included. Saved verdicts and private notes are omitted.</p>
      <h2>Candidate settings and fuel</h2>${fields(changes.filter(c=>c.group!=='readouts'))}
      <h2>Segment changes</h2>${map.error?esc(map.error):`
      <p>${esc(map.source)} · ${esc(map.revision)} · ${segmentRows.length} usable pairs. Medians use available paired readings. Counts in parentheses indicate partial coverage. Segment medians need not sum to the lap median.</p><small class="scroll-tip">Swipe across the table for speed and pedal changes.</small>
      ${table(['Segment','Lap %','Quicker',...sectorMetrics.map(m=>m[1])],map.segments.map((s,i)=>{
        const t=sectorDiffs(segmentRows,i,'elapsed_s');
        return [s.label,s.ranges.map(r=>r.map(v=>number(v,3)).join('–')).join(' + '),t.filter(v=>v<0).length+'/'+t.length,...sectorMetrics.map(([key,,d])=>{
          const ds=sectorDiffs(segmentRows,i,key);
          return signed(pairedMedian(ds),d)+(ds.length!==segmentRows.length?' ('+ds.length+')':'');
        })];
      }))}`}
      <h2>Tire condition</h2>
      <p>Median current minus baseline across retained pairs. Each cell includes its paired count. Surface is the mean of three tread readings. Prior 30 s requires continuous history. Missing or fixed readings are omitted.</p>
      ${tireTable(tireMetrics)}
      <h3>Across the tread · median differences</h3><p>${treadNote}</p>
      ${tireTable(treadMetrics)}
      ${indices.length?`<h3>Thermal history · median differences</h3><p>${thermalNote}</p>
        ${tireTable(thermalMetrics)}
        <h3>Thermal history · retained laps</h3>
        <p>Sample numbers refer to each original recording. Peak age includes pit time. Mean coverage excludes pit intervals.</p>
        ${table(['Run','Lap','Wheel','Coverage s','Mean °C','Peak °C','Peak sample','Peak age s'],
          thermalRows(t=>[number(t?.observed_s??null),number(t?.mean_c??null),number(t?.peak_c??null),t?.peak_sample,number(t?.peak_age_s??null)]))}
        <h3>Largest drop and subsequent rise</h3>
        ${table(['Run','Lap','Wheel','Drop °C','From sample','To sample','Low °C','Reheat °C','Reheat sample'],
          thermalRows(t=>[number(t?.drop_c??null),t?.drop_start,t?.drop_end,number(t?.trough_c??null),number(t?.reheat_c??null),t?.reheat_sample]))}`:''}
      ${indices.length?eventFields.map(field=>`<h3>Sustained surface events · ${esc(context.sustained_rule?.[field]??'—')} s</h3>
        <p>${esc(eventNote(context,field))}</p>
        ${tireTable(eventMetrics(context).filter(m=>m[3]===field&&!m[4]))}
        <h4>Wheel history medians · paired differences</h4><p>${esc(onsetNote)}</p>
        ${tireTable(eventMetrics(context).filter(m=>m[3]===field&&m[4]))}
        <p>Counts accumulate before each lap. Repeated laps can share events. Sample ranges include both endpoints.</p>
        ${table(['Run','Lap','Wheel','Drops','Rises','Latest high °C','Low °C','Rise to °C'],
          thermalRows(e=>[e?.drops,e?.rises,...['high_c','low_c','rise_c'].map(k=>number(e?.latest?.[k]??null))],field))}
        ${table(['Run','Lap','Wheel','High samples','Drop confirmed','Lowest window','Rise samples'],
          thermalRows(e=>[e?.latest?.high_samples.join('–'),e?.latest?.confirmed_at,
            e?.latest?.low_samples.join('–'),e?.latest?.rise_samples?.join('–')],field))}
        <h4>Track positions · latest drop</h4><p>${esc(positionNote)}</p>
        ${table(['Run','Reviewed lap','Wheel','Drop confirmed','High window','Lowest window','Reheat window'],
          thermalRows(e=>eventPositions(context,e?.latest),field))}
        <h4>Estimated onset and recovery</h4>
        <p>Onset marks the final 2 °C departure leading into a confirmed hold. Positions include sample numbers. Recovery compares the sustained rise with the full high-to-low drop.</p>
        ${['drop','reheat'].map(phase=>table(['Run','Reviewed lap','Wheel',phase==='drop'?'Cooling onset':'Reheat onset','Hold starts','Confirmed','Onset to hold (s)','Onset to confirmation (s)'],
          thermalRows(e=>{
            const t=e?.timing?.[phase];
            return ['onset','threshold','confirmed'].map(k=>t?trackPoint(t[k+'_position'])+' · #'+t[k]:'—')
              .concat([number(t?.onset_to_threshold_s??null,2),number(t?.onset_to_confirm_s??null,2)]);
          },field))).join('')}
        ${table(['Run','Reviewed lap','Wheel','Recovery','Drop onsets','Reheat onsets'],
          thermalRows(e=>[recoveryLabel(e?.timing),positionCounts(e,'drops',true),positionCounts(e,'rises',true)],field))}
        <h4>All confirmations · by lap distance</h4><p>Counts accumulate through each wheel history. Do not add overlapping histories. The timing line begins the first band.</p>
        ${table(['Run','Reviewed lap','Wheel','Drops','Reheats'],
          thermalRows(e=>[positionCounts(e,'drops'),positionCounts(e,'rises')],field))}
        <h4>Inputs vs previous lap</h4><p>${esc(driverNote)} Pedals use percentage points. Steering uses absolute wheel angle. Each input cell shows median difference, pair count and ρ.</p>
        ${['drops','rises'].map((phase,j)=>table(['Run','Lap','Wheel',j?'Reheat pairs':'Cooling pairs','Surface Δ °C',
          ...driverChannels.map(c=>c[1]),'Last pair samples'],thermalRows(e=>{
            const g=e?.driver?.[phase],p=g?.last_pair;
            return [g?[g.paired+' / '+e[phase],missedPairs(g)].filter(Boolean).join(' · '):'—',number(g?.median_change_delta_c??null,2),
              ...driverChannels.map(([key])=>g?.channels[key]?driverCells(g,key).join(' / '):'—'),
              p?p.event.sample+' vs '+p.previous.sample:'—'];
          },field))).join('')}
        ${cornerInputs(field)}
        ${windowInputs(field)}
        ${indices.length&&context.thermal_sessions?'<h4>Session checks</h4>'+indices.map(i=>
          '<p>Pair '+(i+1)+'</p>'+sessionDetail(context,i,field).replace('<details ','<details open ')).join(''):''}
        <h4>Exposure by lap distance</h4><p>Rates per observed off-pit minute before lap start. Parentheses give count and seconds. Only observed bands appear. Short observations can exaggerate rates.</p>
        ${table(['Run','Reviewed lap','Wheel','Seconds','Drops/min','Reheats/min','Drops/min by band','Reheats/min by band'],
          thermalRows(e=>[number(e?.exposure?.seconds??null,1),number(e?.exposure?.drops_per_min??null,2),
            number(e?.exposure?.rises_per_min??null,2),exposureSummary(e,'drops'),exposureSummary(e,'rises')],field))}`).join(''):''}
      ${indices.length?'<h2>Recorded setup and tire use</h2><p>'+esc(setupNote(context))+'</p>'+
        indices.map(i=>'<h3>Pair '+(i+1)+'</h3>'+logView(context,pairs[i],false)).join(''):''}
      ${earlierStops(context,indices.map(i=>pairs[i])).map((s,i)=>`
        ${i===0?'<h2>Earlier pit stops</h2><p>Complete stops before retained laps. '+serviceNote+'</p>':''}
        <h3>${esc(s.label)} · sample ${s.sample}</h3>${table(serviceHeaders,s.rows)}
        <h4>Tread after pit exit · °C</h4>${table(exitHeaders,s.exitRows)}
        <p>Requests at stall entry. Readings through the last retained lap start for this stop.</p>`).join('')}
      ${indices.length?`<h2>Tire changes at lap start</h2><p>${installationNote}</p>
        ${table(['Pair','Run','Lap','Pattern','Wheel origins','Change check'],indices.flatMap(i=>
          [['Baseline',b,'baseline'],['Current',a,'current']].map(([name,run,key])=>{
            const id=pairs[i][key];
            return [i+1,name,label(lap(run,id)),...installationRows(context[key].laps[id]),
              installationResult(context,i,context.baseline.laps[pairs[i].baseline],context.current.laps[pairs[i].current])];
          })))}`:''}
      ${indices.length?`<h2>Wheel history at lap start</h2><p>${wheelHistoryNote}</p>
        ${table(['Run','Lap',...wheelHistoryHeaders,'First sample'],indices.flatMap(i=>
          [['Baseline',b,'baseline'],['Current',a,'current']].flatMap(([name,run,key])=>{
            const id=pairs[i][key],row=context[key].laps[id];
            return wheelHistoryRows(row).map(values=>[name,label(lap(run,id)),...values,row.wheel_history?.[values[0]]?.sample]);
          })))}`:''}
      <h2>Matched laps</h2><p>Sample stops are exclusive. All check findings are listed, even for inactive checks.</p>
      ${table(['Base → current','Used','Δ time','Fuel · L','Track · °C','Wetness','Samples','Findings'],pairs.map(summarizePair))}
      <h2>Other laps</h2>${table(['Run','Lap','Reason'],[...report.unmatched.map(x=>[x.side,label(lap(report[x.side],x.id)),x.reason]),
        ...['baseline','current'].flatMap(side=>report[side].omitted.map(l=>[side,label(l),[l.manual?'Manual exclusion':'',...l.reasons].filter(Boolean).join(' · ')||'Ineligible']))])}
      ${report.repeatability?Object.values(repeatText(report.repeatability)).map((v,i)=>i===0?'<h2>Across events</h2><p>'+esc(v)+'</p>':'<p>'+esc(v)+'</p>').join('')+
        table(['Date UTC','Event','Pairs','Change'],repeatRows(report.repeatability)):''}
      <h2>Garage readout changes</h2>${fields(changes.filter(c=>c.group==='readouts'))}
      <h2>Original recordings</h2>${[b,a].map(r=>`<p>${esc(r.setup_label)} · Car ${esc(r.car_id)} · Track ${esc(r.track_id)} ${esc(r.configuration)} · Build ${esc(r.build)} · Analysis ${esc(r.analysis.version)}<br>SHA-256 ${esc(r.recording_sha256)}</p>`).join('')}
      </body></html>`;
    const link=document.createElement('a');
    link.download='Stint-experiment-'+b.recording_sha256.slice(0,8)+'-'+a.recording_sha256.slice(0,8)+'.html';
    link.href=URL.createObjectURL(new Blob([body],{type:'text/html;charset=utf-8'}));
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }

  function cornerEvidence(host,report,context,labels){
    const map=context.corners,median=pairedMedian;
    if(map.error){
      host.textContent=map.error;
      return ()=>{};
    }
    const changes=report.changes.filter(c=>c.group==='candidates');
    host.innerHTML=`<h4>Where did the time change?</h4>
      <p>${esc(report.baseline.setup_label)} → ${esc(report.current.setup_label)} · ${changes.length===1?
        esc(changes[0].setting)+' '+esc(changes[0].baseline??'—')+' → '+esc(changes[0].current??'—'):
        changes.length+' candidate changes'}</p>
      <p class="quiet">${esc(map.source)} · ${esc(map.revision)} · Current minus baseline. Negative time is quicker.</p>
      <label>Inspect segment <select class="sector-choice">${map.segments.map(s=>`<option>${esc(s.label)}</option>`).join('')}</select></label>
      <div class="sector-detail"></div>
      <details><summary>All segments in lap order</summary><div class="sector-overview"></div></details>
      <p class="quiet">Medians use paired differences. They need not add up to the lap median. Driver inputs and conditions can also explain a change.</p>`;
    const select=host.querySelector('select');
    select.selectedIndex=map.segments.findIndex(s=>s.kind==='corner');
    function render(index,indices){
      const included=indices.map(i=>map.pairs[i]).filter(p=>!p.error);
      const pair=map.pairs[index],j=select.selectedIndex,segment=map.segments[j];
      const diffs=(k,key)=>sectorDiffs(included,k,key);
      const rows=sectorMetrics.map(([key,label,digits])=>{
        const ds=diffs(j,key);
        const cell=side=>pair.error?'—':number(pair[side][j][key],digits);
        return `<span>${label}</span><span>${cell('baseline')}</span><span>${cell('current')}</span>
          <b>${signed(median(ds),digits)}${ds.length!==included.length?' ('+ds.length+')':''}</b>`;
      }).join('');
      const bounds=cornerBounds(segment);
      const times=diffs(j,'elapsed_s');
      host.querySelector('.sector-detail').innerHTML=`<p>${bounds} · ${times.length?
        `<strong>${signed(median(times),3)} s</strong> · ${times.filter(t=>t<0).length} of ${times.length} quicker`:'No usable pairs'}
        ${included.length<indices.length?' · '+(indices.length-included.length)+' unavailable':''}</p>
        <p class="quiet">${labels[index]}${indices.includes(index)?'':' · filtered out'}${pair.error?' · '+esc(pair.error):''}</p>
        <div class="sector-grid"><b>Selected pair</b><b>Base</b><b>Current</b><b>Median Δ</b>${rows}</div>
        <p class="quiet">Base and current show this pair. Median Δ uses all passing pairs with data for that row.</p>`;
      host.querySelector('.sector-overview').innerHTML=`<div class="sector-grid"><b>Segment</b><b>Quicker</b><b>Δ s</b><b>Δ exit km/h</b>${
        map.segments.map((s,i)=>{
          const ds=diffs(i,'elapsed_s');
          return `<button type="button" class="text-button" data-segment="${i}">${esc(s.label)}</button>
            <span>${ds.filter(x=>x<0).length}/${ds.length}</span><span>${signed(median(ds),3)}</span>
            <span>${signed(median(diffs(i,'exit_speed_kph')),1)}</span>`;
        }).join('')}</div>`;
      select.onchange=()=>render(index,indices);
      host.querySelectorAll('[data-segment]').forEach(button=>button.onclick=()=>{
        select.selectedIndex=Number(button.dataset.segment);
        render(index,indices);
        select.focus();
        select.scrollIntoView({block:'center'});
      });
    }
    return render;
  }

  function contextInspector(host, report, context){
    const {pairs}=report, limits=context.limits;
    const laps=side=>new Map(report[side].laps.map(l=>[l.id,l]));
    const baseline=laps('baseline'),current=laps('current');
    const name=lap=>`S${esc(lap.session)} L${esc(lap.number)}`;
    const labels=pairs.map(p=>`${name(baseline.get(p.baseline))} → ${name(current.get(p.current))}`);
    host.innerHTML=`<h4>Matched pair checks</h4>
      <p>Check the same pairs without changing the original match or saved decision.</p>
      <div class="pair-filters">
        <label><input type="checkbox" value="tires"> Same compound · each wheel within ${limits.odometer_m/1000} km</label>
        <label><input type="checkbox" value="installation"> Matching observed changes + compound and distance</label>
        <label><input type="checkbox" value="controls"> Stable matching controls</label>
        <label><input type="checkbox" value="traffic"> Traffic ≥ ${limits.traffic_m} m throughout</label>
      </div>
      <p class="pair-result" role="status"></p>
      <button type="button" class="export-experiment">Export experiment report</button>
      <label>Inspect pair <select class="pair-choice"></select></label>
      <div class="sector-panel"></div>
      <div class="tire-panel"></div>
      <div class="service-documents"></div>
      <div class="installation-view"></div>
      <div class="service-history"></div>
      <div class="wheel-history"></div>
      <div class="pair-readings"></div>
      <p class="quiet">Wheel odometers at lap start in LF / RF / LR / RR order. A running period starts on track or after a pit exit.
      A reset alone cannot confirm a tire change. Controls require stable ABS and TC settings and brake bias within ${limits.bias_points} percentage point.
      Traffic requires complete readings ahead and behind. Missing evidence fails the selected check.</p>`;
    const choice=host.querySelector('select'),checks=host.querySelectorAll('input');
    const renderTires=tireInspector(host.querySelector('.tire-panel'),pairs,context);
    const renderCorners=cornerEvidence(host.querySelector('.sector-panel'),report,context,labels);
    let indices=[];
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
      renderCorners(i,indices);
      renderTires(i,indices);
      const ledger=host.querySelector('.service-documents');
      ledger.innerHTML=logView(context,p,true);
      ledger.querySelectorAll('[data-sheet]').forEach(btn=>btn.onclick=()=>serviceSheet(context[btn.dataset.sheet]));
      serviceHistory(host.querySelector('.service-history'),earlierStops(context,[p]));
      installationView(host.querySelector('.installation-view'),b,a,installationResult(context,i,b,a));
      wheelHistory(host.querySelector('.wheel-history'),b,a);
      const issues=Object.entries(context.checks[i]).filter(([key])=>key!=='installation').map(([,reason])=>reason);
      host.querySelector('.pair-readings').innerHTML=`<p>${delta(p.delta_s)} · ${issues.length?issues.map(esc).join(' · '):'Distance, compound, controls and traffic checks passed'}</p>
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
      indices=[];
      choice.innerHTML=labels.map((label,i)=>{
        const keep=active.every(k=>!context.checks[i][k]&&(k!=='installation'||
          (context.baseline.laps[pairs[i].baseline].tire_installation&&context.current.laps[pairs[i].current].tire_installation)));
        if(keep){kept.push(pairs[i].delta_s);indices.push(i);}
        return `<option>${label}${keep?'':' · excluded'}</option>`;
      }).join('');
      choice.selectedIndex=index;
      kept.sort((a,b)=>a-b);
      const n=kept.length,mid=(kept[Math.floor((n-1)/2)]+kept[Math.floor(n/2)])/2;
      host.querySelector('.pair-result').textContent=`${n} of ${pairs.length} pairs · ${n?delta(mid)+' median change':'Inconclusive. No pairs pass.'}`;
      inspect();
    }
    host.querySelector('.export-experiment').onclick=()=>exportExperiment(report,context,indices,
      [...checks].filter(c=>c.checked).map(c=>c.parentElement.textContent.trim()));
    checks.forEach(c=>c.onchange=refresh);
    choice.onchange=inspect;
    refresh();
  }

  function repeatText(result){
    const {summary:s,used,excluded:x,events}=result;
    const drift=result.mode==='drift';
    const headline=drift?`Same settings · ${used} comparisons with the earliest known event`:
      s?`${delta(s.median_s)} median · current quicker in ${s.faster} of ${used} events`:
        `Inconclusive · ${used} of 2 required events with matched laps on both setups`;
    const explain=drift?'Each comparison shares the same reference. These changes describe run-to-run drift.':
      'Each event counts once. Both setups must appear in the same event. A negative change favors the current settings.';
    const spread=s?`Median absolute deviation ${number(s.mad_s,3)} s · Drop one event ${delta(s.drop_event_s[0])} to ${delta(s.drop_event_s[1])}${s.drop_event_s[0]<0&&s.drop_event_s[1]>0?' · Advantage can reverse.':''}`:'';
    const counts=[`${events.length} known event${events.length===1?'':'s'}`,
      x.unknown_event&&`${x.unknown_event} recording${x.unknown_event===1?'':'s'} without event IDs`,
      x.duplicate&&`Duplicate imports omitted · ${x.duplicate}`,x.no_laps&&`No eligible laps · ${x.no_laps}`,
      result.skipped&&`Library issues · ${result.skipped}`].filter(Boolean).join(' · ');
    return {headline,spread,counts,explain:explain+' Uses saved lap exclusions and fuel, temperature and wetness matching. Temporary pair filters do not apply.'};
  }

  function repeatRows(result){
    return result.events.map(e=>[e.date?.slice(0,10)||'Unknown',e.group.slice(0,10),
      e.pairs.length,e.reason||delta(e.median_s)]);
  }

  function bindPlanner(host,c,live){
    const panel=host.querySelector('.test-plan');
    const changes=c.matched.changes.filter(x=>x.group==='candidates'&&x.baseline!=null&&x.current!=null);
    panel.innerHTML=`<h3>Plan a controlled test</h3>
      <p class="quiet">Start with the baseline. Repeat it or carry over one recorded change from the current run.</p>
      <label>Setting to test<select class="plan-factor">
        <option value="">Repeat baseline · A/A</option>
        ${changes.map(x=>`<option value="${esc(x.setting)}">${esc(x.setting)}</option>`).join('')}
      </select></label>
      <p class="plan-change"></p>
      <div class="plan-options">
        <label>First session<select class="plan-order"><option value="AB">A then B</option><option value="BA">B then A</option></select></label>
        <label>Min pairs per session<input type="number" min="1" max="50" value="3" step="1" class="plan-min"></label>
        <button type="button" class="plan-build">Build test plan</button>
      </div><div class="plan-result" role="status"></div>`;
    const one=s=>panel.querySelector(s),factor=one('.plan-factor'),order=one('.plan-order'),
      minimum=one('.plan-min'),build=one('.plan-build'),box=one('.plan-result');
    let revision=0;
    function edit(){
      revision++;
      box.replaceChildren();
      build.disabled=false;
      const x=changes.find(r=>r.setting===factor.value);
      order.parentElement.hidden=!x;
      one('.plan-change').textContent=x?'A · '+x.baseline+'  →  B · '+x.current+
        '   /   Keep all other baseline values.':'A then A in both sessions · measure second-run drift.';
    }
    factor.value=changes[0]?.setting||'';
    factor.onchange=order.onchange=minimum.oninput=edit;
    edit();
    build.onclick=async()=>{
      const id=++revision;
      if(!minimum.value||!minimum.checkValidity()){box.textContent='Choose 1 to 50 whole pairs.';return;}
      build.disabled=true;
      box.textContent='Checking saved recordings…';
      try{
        const q=new URLSearchParams({current:c.current_id,baseline:c.baseline_id,token:c.evidence.token,
          setting:factor.value,first:order.value,minimum:minimum.value});
        const result=await api('/api/compare/plan?'+q);
        if(!live()||revision!==id)return;
        const p=result.plan,s=p.setting,h=p.library;
        const run=k=>k+(s?' · '+esc((k==='A'?p.baseline:p.variant)[s]):' · Baseline');
        box.innerHTML=`<table><caption>Two fresh sessions · four recordings</caption>
          <thead><tr><th>Session</th><th>Run 1</th><th>Run 2</th></tr></thead>
          <tbody>${p.orders.map((o,i)=>`<tr><th>${i+1}</th><td>${run(o[0])}</td><td>${run(o[1])}</td></tr>`).join('')}</tbody></table>
          <p>Library · Both runs found in ${h.represented} of ${h.known_with_laps} known sessions by setup alone.
            Missing session IDs · ${h.unidentified}. Skipped · ${result.skipped}. Use newer recordings.</p>
          <p>Verify the setting in the garage. Match fuel within ${p.protocol.matching.fuel_l} L, track temperature within
            ${p.protocol.matching.track_c} °C and the same wetness. Keep controls stable, avoid traffic and log all four tires.</p>
          <p>Target · ${p.minimum}+ matched pairs in each session. Compare ${s?'B minus A':'second minus first'} in seconds.</p>
          <div class="plan-options"><label>Experiment name<input class="test-name" maxlength="90"></label>
          <button type="button" class="keep-plan">Save to library</button>
          <button type="button" class="plan-save">Download plan</button></div><p class="plan-status" role="status"></p>
          <span class="quiet"> ${esc(result.plan_id.slice(0,10))} · local JSON</span>
          <details><summary>How to score the test</summary><p>Save the plan, import four new recordings and select them in the experiment library. The Stint guide also covers offline scoring.</p></details>`;
        const name=one('.test-name'),keep=one('.keep-plan'),status=one('.plan-status');
        name.value=(s?s.split(' / ').slice(-2).join(' · '):'Baseline repeat').slice(0,90);
        keep.onclick=async()=>{
          keep.disabled=true;
          try{
            await ExperimentLibrary.save(result,name.value);
            status.textContent='Saved in the experiment library.';
          }catch(e){status.textContent=e.message;}
          finally{keep.disabled=false;}
        };
        one('.plan-save').onclick=()=>{
          const link=document.createElement('a');
          link.href=URL.createObjectURL(new Blob([result.download],{type:'application/json'}));
          link.download='stint-plan-'+result.plan_id.slice(0,10)+'.json';
          link.click();
          setTimeout(()=>URL.revokeObjectURL(link.href),1000);
        };
      }catch(e){if(live()&&id===revision)box.textContent=e.message;}
      finally{if(id===revision)build.disabled=false;}
    };
  }

  function bindRepeatability(host,c,live){
    const button=host.querySelector('.check-events'),box=host.querySelector('.event-result');
    button.onclick=async()=>{
      button.disabled=true;
      delete c.matched.repeatability;
      box.textContent='Checking original event IDs and saved laps…';
      try{
        const q=new URLSearchParams({current:c.current_id,baseline:c.baseline_id,token:c.evidence.token});
        const result=await api('/api/compare/repeatability?'+q);
        if(!live())return;
        const t=repeatText(result);
        const short=id=>id.slice(0,10);
        box.innerHTML=`<p><strong>${esc(t.headline)}</strong></p>
          ${t.spread?`<p>${esc(t.spread)}</p>`:''}
          <p class="quiet">${esc(t.counts)}</p>
          ${repeatRows(result).map(([date,group,n,change],i)=>{
            const event=result.events[i];
            const ids=keys=>keys.map(short).join(', ')||'—';
            return `<details><summary><span>${esc(date)} · ${esc(group)}</span> <span>${n} ${n===1?'pair':'pairs'}</span> <b>${esc(change)}</b></summary>
              <p>Baseline files · ${esc(ids(event.baseline))}<br>Current files · ${esc(ids(event.current))}</p>
              ${event.pairs.map(p=>`<div>${esc(p.baseline.slice(0,10))} ${esc(p.baseline_lap)} → ${esc(p.current.slice(0,10))} ${esc(p.current_lap)} · ${delta(p.delta_s)}</div>`).join('')}
              ${n?'<p class="quiet">Original checksums · session and lap numbers</p>':''}</details>`;
          }).join('')}
          <p class="quiet">${esc(t.explain)}</p>`;
        c.matched.repeatability=result;
        button.textContent='Refresh event check';
      }catch(error){if(live())box.textContent=error.message;}
      finally{button.disabled=false;}
    };
  }

  function bindContext(host,comparison,live){
    bindRepeatability(host,comparison,live);
    bindPlanner(host,comparison,live);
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
      ${pairs.length?'<button type="button" class="inspect-context">Check corners, tire history and traffic</button><div class="pair-context"></div>':''}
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
        <section class="event-check"><h3>Cross-event repeatability</h3>
          <button type="button" class="check-events">Check other events</button>
          <div class="event-result" role="status"><p class="quiet">Search saved recordings for the same settings, car, layout and build.</p></div>
        </section>
        <section class="test-plan"></section>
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
