'use strict';
// Import review and chart helpers for the local workstation only.
const runView = id => api('/api/run?id='+encodeURIComponent(id)+'&view=worksheet');
const revisionLabel = run => run.previous_id ? ` · v${run.analysis_version} copy` : '';
let reviewGeneration=0;
function showAnalysisReview(run) {
  const generation=++reviewGeneration, status=run.analysis_status, saved=run.analysis;
  const valid=()=>generation===reviewGeneration&&state.run?.id===run.id;
  const previous=saved?.previous?.source_id, available=state.runs.some(r=>r.id===previous);
  const preview=$('analysis-preview'), save=$('analysis-copy'), accept=$('analysis-accept');
  accept.disabled=false;
  $('analysis-previous').hidden=!available;
  $('analysis-previous').onclick=()=>{if(valid()&&available){$('info-dialog').close();loadRun(previous);}};
  $('analysis-version').textContent=saved?
    `v${saved.version} · ${saved.importer} · ${saved.rules} · ${status?.current?'Current rules':'Earlier rules'}`:
    'Earlier import · analysis version unrecorded';
  const meta=[];
  if(run.recording){
    meta.push(`Original IBT · ${run.recording.tick_rate} Hz · ${run.recording.sha256.slice(0,12)}`);
    if(saved?.corner_revision)meta.push(`Corner map at import · ${saved.corner_revision}`);
    if(previous)meta.push(available?'Independent copy':'Previous analysis no longer listed');
  }else meta.push('Summary only. Attach the original recording to preview current rules.');
  $('analysis-source').textContent=meta.join(' · ');
  $('analysis-source').title=run.recording?.sha256||'';
  $('analysis-message').textContent='';
  $('analysis-changes').hidden=true;
  preview.hidden=!status?.can_reanalyze;
  preview.disabled=false;
  preview.onclick=async()=>{
    preview.disabled=true;
    $('analysis-changes').hidden=true;
    $('analysis-message').textContent='Checking original samples and matching manual exclusions…';
    try{
      const p=await post('/api/reanalyze',{id:run.id,action:'preview'});
      if(!valid())return;
      const list=values=>values.length?values.join(', '):'None';
      const row=(name,format,key)=>`<tr><th scope="row">${name}</th><td>${format(p.before[key])}</td><td>${format(p.after[key])}</td></tr>`;
      const notes=[
        ['Timing-line corrections',list(p.corrected)],
        ['Newly eligible laps',list(p.newly_eligible)],
        ['No longer eligible',list(p.no_longer_eligible)],
        ['Manual exclusions matched',String(p.matched_exclusions)]
      ];
      if(p.unknown_original_spans)notes.push(['Original laps without sample ranges',String(p.unknown_original_spans)]);
      if(p.unmatched_exclusions.length)notes.push(['Unmatched exclusions',p.unmatched_exclusions.map(l=>l.number==null?`ID ${l.id}`:`Lap ${l.number}`).join(', ')]);
      $('analysis-diff').innerHTML=`<table><thead><tr><th>Measure</th><th>Saved</th><th>v${esc(p.version)}</th></tr></thead><tbody>${
        row('Usable laps',String,'usable_laps')+row('Best',lapTime,'best')+row('Median',lapTime,'median')
      }</tbody></table><dl>${notes.map(([name,value])=>`<dt>${esc(name)}</dt><dd>${esc(value)}</dd>`).join('')}</dl>`;
      $('analysis-ack').hidden=!p.unmatched_exclusions.length;
      accept.checked=false;
      const enable=()=>save.disabled=Boolean(p.unmatched_exclusions.length&&!accept.checked);
      accept.onchange=enable;
      enable();
      $('analysis-message').textContent=`Preview only · original verdict ${p.original_verdict||'untested'} · ${p.original_answers} saved answers`;
      $('analysis-changes').hidden=false;
      save.onclick=async()=>{
        if(!valid()||save.disabled)return;
        preview.disabled=save.disabled=accept.disabled=true;
        $('analysis-message').textContent='Verifying the preview and saving an independent copy…';
        try{
          const result=await post('/api/reanalyze',{id:run.id,action:'copy',token:p.token,accept_unmatched:accept.checked});
          await refreshRuns();
          if(!valid())return;
          $('info-dialog').close();
          if(await loadRun(result.id))notice('New analysis saved. Open Run info to return to the original.');
        }catch(error){
          if(valid()){
            $('analysis-changes').hidden=true;
            $('analysis-message').textContent=error.message;
          }
        }finally{if(valid())preview.disabled=accept.disabled=false;}
      };
    }catch(error){
      if(valid())$('analysis-message').textContent=error.message;
    }finally{if(valid())preview.disabled=false;}
  };
}

function lapQualityText(lap, excluded){
  const details=[...lap.reasons];
  if(excluded)details.push('Excluded by you');
  if(!details.length)details.push('Eligible · review traffic / tires');
  if(lap.corrected_boundary)details.push('Timing line corrected');
  const timing=lap.timing;
  if(timing?.seconds!=null)details.push(`Simulator ${lapTime(timing.seconds)} · reported ${number(timing.delay_seconds,2)} s after line`);
  return details.join(' · ');
}

function traceWidth(container){
  return Math.max(40,Math.min(4096,(container.clientWidth||940)-71));
}

function supportsTrace(lap,key){
  return !!(lap?.traces?.[key]||lap?.trace_channels?.includes(key));
}

// The cursor follows an original, displayed point. A missing sample or a
// discontinuous interval is a gap, even if both ends have numeric readings.
function traceValue(series,x,focus){
  const xs=series.x,ys=series.y;
  if(!xs?.length)return null;
  if(focus?.distance===x&&focus.lap===series.statLap&&focus.run===(series.statsRunId||state.run?.id)){
    const index=series.samples?.indexOf(focus.sample);
    if(index>=0&&xs[index]===x&&ys[index]!=null)return {value:ys[index],sample:focus.sample,distance:x};
  }
  if(series.reversed||x<xs[0]||x>xs.at(-1))return null;
  if(!series.samples){
    const value=interpolate(xs,ys,x);
    return value==null?null:{value};
  }
  let lo=0,hi=xs.length-1;
  while(lo<hi){const mid=(lo+hi)>>1;if(xs[mid]<x)lo=mid+1;else hi=mid;}
  if(xs[lo]!==x&&series.breaks.has(lo))return null;
  let i=lo;
  if(i>0&&x-xs[i-1]<xs[i]-x)i--;
  if(ys[i]==null)return null;
  return {value:ys[i],sample:series.samples[i],distance:xs[i]};
}

function traceStatus(container, label){
  const panels=Array.from(container.querySelectorAll('[data-trace-kind]'));
  const kinds=panels.map(p=>p.dataset.traceKind);
  const rates=[...new Set(panels.map(p=>p.dataset.traceRate).filter(Boolean))];
  const rate=rates.length?rates.join('/')+' Hz · ':'';
  const mode=kinds.includes('loading')?'Loading samples…':
    kinds.includes('summary')?'Summary only':kinds.includes('envelope')?'Min/max':kinds.includes('native')?'Native':'No samples';
  label.textContent=rate+mode;
  label.title=mode==='Min/max'?'Original low/high samples per horizontal interval. Zoom in for every sample.':
    mode==='Native'?'Every sample in the selected range. Delta uses distance-aligned reference timing.':
    mode==='Summary only'?'Cached traces only. Original-sample statistics require the retained recording.':mode;
}

function applyRecordedTraces(host,items,options){
  if(!options.traceLabel)return;
  const kinds=new Set(), rates=new Set();
  for(const {series,stats} of items){
    const trace=stats?.trace;
    if(trace){
      series.x=trace.x;
      series.y=trace.y;
      series.samples=trace.sample;
      series.breaks=new Set(trace.breaks);
      series.reversed=trace.breaks.some(i=>trace.x[i]<trace.x[i-1]);
      kinds.add(trace.kind);
      rates.add(trace.tick_rate);
    }else if(stats?.provenance?.original_samples||stats?.reason?.includes('continuous')){
      series.x=[];series.y=[];
    }else if(series.x.length){
      kinds.add('summary');
    }
  }
  host.dataset.traceKind=kinds.has('summary')?'summary':kinds.has('envelope')?'envelope':kinds.has('native')?'native':'missing';
  host.dataset.traceRate=[...rates].join('/');
  traceStatus(host.parentElement,options.traceLabel);
  host.drawTraces?.();
}

function markExtremes(box,rows,options){
  if(!options.onExtreme)return;
  for(const [i,cell] of Array.from(box.querySelectorAll('.stat-readout')).entries()){
    const row=rows[i]?.stats;
    if(!row?.trace)continue;
    for(const kind of ['min','max']){
      const point=row.trace[kind], node=cell.querySelector('.stat-'+kind);
      if(!node||!point||point.range[0]>=point.range[1])continue;
      const button=document.createElement('button');
      button.type='button';button.className=node.className;
      button.innerHTML=node.innerHTML;
      button.dataset.sample=point.sample;
      button.title=`Inspect ${kind==='min'?'minimum':'maximum'} · sample ${point.sample} · ${point.distance.toFixed(3)}% · ${point.elapsed.toFixed(3)} s`;
      button.setAttribute('aria-label',`${button.title} · ${cell.dataset.trace} · ${row.channel} ${row[kind].toFixed(3)} ${row.unit}`);
      button.onclick=()=>options.onExtreme({...point,lap:row.lap_id,run:rows[i].run});
      node.replaceWith(button);
    }
  }
}
