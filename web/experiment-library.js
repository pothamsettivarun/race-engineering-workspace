'use strict';

const ExperimentLibrary=(()=>{
  const root=document.getElementById('experiment-library'), shelf=root.querySelector('.experiment-shelf');
  const q=s=>shelf.querySelector(s);
  let active='', revision=0, loaded=false;
  const date=t=>new Date(t).toLocaleString();
  function download(text,name){
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));
    a.download=name+'.json';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  function table(head,body){
    return '<table><thead><tr>'+head.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+
      body.map(row=>'<tr>'+row.map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  }
  function resultView(record){
    const {result:r,files}=record.evidence;
    const mode=r.mode==='repeat'?'Second run minus first':'B minus A';
    const section=(key,title)=>{
      const v=r[key],ok=v.status==='scored';
      return '<section><h4>'+title+'</h4>'+
        (ok?'<strong>'+delta(v.median_s)+'</strong> · '+mode+
          '<p>Session spread '+v.spread_s.toFixed(3)+' s · Second-run effect '+delta(v.second_run_effect_s)+'</p>'+
          (v.sign_reversal?'<p class="reverse">Direction reversed between sessions.</p>':''):
          '<p>Insufficient evidence · need '+r.minimum+' matched pairs in each session.</p>')+
        table(['Session','Order','Pairs','Median'],r.events.map((e,i)=>[i+1,e.order,e[key].pairs.length,delta(e[key].median_s)]))+'</section>';
    };
    return '<div class="score-panels">'+section('provisional','Telemetry checks')+
      section('documented','With tire records')+'</div><p class="quiet">Negative favors '+(r.mode==='repeat'?'the second run':'B')+
      '. Each session counts once. Two sessions cannot establish a general advantage.</p>'+
      r.events.map((e,i)=>{
        const documented=new Set(e.documented.pairs.map(p=>p.current));
        const order=e.order==='BA'?[1,0]:[0,1];
        const lap=(side,id)=>files[e.files[order[side]]].laps?.[id]??('ID '+id);
        const missing={};
        for(const row of e.unmatched)missing[row.reason]=(missing[row.reason]||0)+1;
        const reasons=x=>Object.entries(x).map(([k,n])=>esc(k)+' × '+n).join(' · ');
        return '<details><summary>Session '+(i+1)+' · '+e.order+' · '+e.matched+' original pairs</summary>'+
          e.files.map((sha,j)=>'<p>Run '+(j+1)+' · '+esc(files[sha].filename)+' · '+esc(date(files[sha].recorded_at))+'</p>').join('')+
          (e.reason?'<p>'+esc(e.reason)+'</p>':'')+
          (e.provisional.pairs.length?table([r.mode==='repeat'?'First lap':'A lap',r.mode==='repeat'?'Second lap':'B lap','Change','Tire match'],
            e.provisional.pairs.map(p=>[lap(0,p.baseline),lap(1,p.current),delta(p.delta_s),documented.has(p.current)?'Yes':'Unverified'])):'')+
          (e.unmatched.length?'<p>Unmatched laps · '+reasons(missing)+'</p>':'')+
          (Object.keys(e.excluded).length?'<p>Exclusion reasons · '+reasons(e.excluded)+'</p>':'')+'</details>';
      }).join('');
  }
  function validationPanel(host,repeats,record){
    const box=document.createElement('details');
    box.className='drift-check';
    box.innerHTML='<summary>Check against same-setup drift</summary>';
    host.append(box);
    if(!repeats.length){
      box.innerHTML+='<p>Score an earlier A/A test with the same baseline, car, layout, build, analysis rules and pair minimum to compare drift.</p>';
      return;
    }
    box.innerHTML+='<div class="result-actions"><label>Earlier A/A result<select>'+
      repeats.map((r,i)=>'<option value="'+i+'">'+esc(r.name)+' · '+esc(date(r.saved_at))+' · '+esc(r.result_id.slice(0,7))+'</option>').join('')+
      '</select></label><button type="button">Check drift</button></div><div role="status"></div>';
    const choice=box.querySelector('select'),button=box.querySelector('button'),output=box.querySelector('[role=status]');
    const labels={
      insufficient:'Too few pairs in at least one session.',
      mixed_direction:'The crossover changed direction.',
      zero_contrast:'One or both crossover medians were zero.',
      within_drift:'At least one crossover median falls within A/A drift.',
      at_minimum:'Both exceeded drift. Too few pairs to check removal.',
      pair_sensitive:'Removing pairs can erase the margin over drift.',
      separated:'Both exceed drift even after removing pairs.'
    };
    function panel(title,v){
      const precise=v=>v==null?'—':(v>=0?'+':'')+v.toFixed(v===Number(v.toFixed(3))?3:5)+' s';
      const range=([a,b])=>a===b?precise(a):precise(a)+' to '+precise(b);
      return '<section><h4>'+title+'</h4><p class="'+(v.status==='separated'?'':'reverse')+'">'+labels[v.status]+'</p>'+
        (v.max_drift_s==null?'':'<p>Largest A/A drift <b>'+precise(v.max_drift_s).slice(1)+'</b>'+
          (v.deletion_margin_s==null?'':' · Margin after removal <b>'+precise(v.deletion_margin_s)+'</b>')+'</p>')+
        table(['Order','Pairs','Median','Remove one pair'],v.sessions.map((r,i)=>[
          i<2?'AA '+(i+1):r.order,r.pairs,precise(r.median_s),r.deletion_range_s?range(r.deletion_range_s):'—']))+'</section>';
    }
    choice.onchange=()=>output.replaceChildren();
    button.onclick=async()=>{
      const r=repeats[choice.selectedIndex];
      button.disabled=choice.disabled=true;
      output.textContent='Checking four sessions…';
      try{
        const check=await post('/api/experiments/validate',{repeat_plan:r.plan_id,repeat_result:r.result_id,
          contrast_plan:record.evidence.result.plan_id,contrast_result:record.id});
        const start=i=>esc(date(check.recording_times_s[i]*1000));
        output.innerHTML='<div class="quiet drift-dates"><span>First A/A run '+start(0)+'</span><span>First crossover run '+start(4)+'</span></div>'+
          '<div class="score-panels">'+panel('Telemetry checks',check.provisional)+
          panel('With tire records',check.documented)+'</div>'+
          '<p class="quiet">A/A measures second run minus first. AB and BA measure B minus A. A dash means too few pairs. Removal tests drop one pair per session. Four sessions cannot establish a general advantage.</p>'+
          '<button type="button">Export drift check</button>';
        output.querySelector('button').onclick=()=>download(JSON.stringify(check,null,2),'stint-drift-'+record.id.slice(0,10)+'-'+r.result_id.slice(0,10));
      }catch(e){output.textContent=e.message;}
      finally{button.disabled=choice.disabled=false;}
    };
  }
  function preflight(box,key){
    const body=box.querySelector('.prep-body');
    let loaded=false;
    box.ontoggle=async()=>{
      if(!box.open||loaded)return;
      loaded=true;
      body.textContent='Checking plan history…';
      try{
        const info=await post('/api/experiments/preflight',{id:key});
        const {sheet:s,options}=info;
        const manual=['Confirm IBT logging and a separate file for each run.',
          'Use two fresh session IDs and the scheduled setup order.',
          'Hold driver, weather, fuel target and warm-up procedure constant.',
          'Record tire IDs, prior use and every service at all four wheels.'];
        const setup=r=>r.setup+(s.setting?' · '+r.value:'');
        const rows=[0,2].map(i=>[s.schedule[i].session,setup(s.schedule[i]),setup(s.schedule[i+1])]);
        const action=options.length?
          '<div class="result-actions"><label>Rehearse with a plan recording<select class="prep-source">'+
          options.map(r=>'<option value="'+esc(r.id)+'">'+esc(r.setup||'Other')+' · '+esc(r.filename)+'</option>').join('')+
          '</select></label><button type="button" class="prep-check">Check recording</button></div>':
          '<p class="reverse">No plan recordings in this library. Restore a historical IBT to rehearse.</p>';
        body.innerHTML='<div class="score-panels"><section><h4>Run order</h4>'+
          '<p class="quiet">'+esc(s.setting||'Same-setup repeat')+'</p>'+table(['Session','First','Second'],rows)+
          '<p>Aim for <b>'+s.target_per_run+' usable laps per run</b> to allow a pair removal. Minimum '+s.minimum_pairs+' matched pairs per session.</p>'+
          '<p class="quiet">Match starting fuel within '+s.matching.fuel_l+' L and track temperature within '+s.matching.track_c+' °C at the same wetness level.</p>'+
          '</section><section class="prep-list"><h4>Confirm at the simulator</h4>'+
          manual.map(t=>'<label><input type="checkbox"><span>'+t+'</span></label>').join('')+'</section></div>'+
          (info.telemetry_folders?'<p>Telemetry folders found · '+info.telemetry_folders+'. Live logging is unverified.</p>':
            '<p class="reverse">No telemetry folder detected. Check the logging path or import files manually.</p>')+
          (info.unavailable?'<p class="reverse">Unavailable plan recordings · '+info.unavailable+'</p>':'')+
          action+'<div class="prep-report" role="status"></div>'+
          '<p class="quiet">Checks apply to a historical recording only. Confirmations reset when the plan reloads.</p>'+
          '<button type="button" class="prep-export">Export run sheet</button>';
        const save=body.querySelector('.prep-export'),report=body.querySelector('.prep-report');
        const select=body.querySelector('.prep-source'),check=body.querySelector('.prep-check');
        let snapshot=info;
        save.onclick=()=>{
          const {options,...sheet}=snapshot;
          const confirmations=[...body.querySelectorAll('.prep-list input')].map((el,i)=>({item:manual[i],confirmed:el.checked}));
          download(JSON.stringify({...sheet,confirmations,exported_at:new Date().toISOString()},null,2),'stint-preflight-'+key.slice(0,10));
        };
        if(!select)return;
        select.onchange=()=>{report.replaceChildren();snapshot=info;};
        check.onclick=async()=>{
          check.disabled=select.disabled=save.disabled=true;
          snapshot=info;
          report.textContent='Checking original samples…';
          try{
            snapshot=await post('/api/experiments/preflight',{id:key,run:select.value});
            const r=snapshot.rehearsal;
            report.innerHTML='<p>Setup '+esc(r.setup||'outside plan')+' · Session ID '+(r.session_known?'present':'missing')+'</p>'+
              table(['Eligible laps','Usable laps','With tire records'],[[r.eligible,r.usable,r.documented]])+
              (r.issues.length?r.issues.map(x=>'<p class="reverse">'+esc(x)+'</p>').join(''):'<p>Historical checks passed.</p>')+
              Object.entries(r.excluded).map(([k,n])=>'<p>'+esc(k)+' × '+n+'</p>').join('');
          }catch(e){report.textContent=e.message;}
          finally{check.disabled=select.disabled=save.disabled=false;}
        };
      }catch(e){loaded=false;body.textContent=e.message;}
    };
  }
  function progress(host,history,plan,checks,change){
    const items=history.items;
    const order=plan.orders.join('');
    function show(selected){
      const item=items[selected],report=item?.check,runs=report?.runs||[],n=runs.length;
      const next=n===4?'All four runs checked':'Next · Session '+(1+Math.floor(n/2))+' · Run '+(1+n%2)+' · Setup '+order[n];
      const summary=n<4?'':!report.enough_pairs?'Too few usable pairs to meet the plan.':
        !report.enough_documented?'Telemetry minimum met. Tire records are incomplete or differ.':
        'Both pair minimums met. Score separately to reveal pace.';
      const options=items.map((it,i)=>'<option value="'+i+'" '+(i===selected?'selected':'')+'>'+
        esc(date(it.saved_at))+' · '+it.check.runs.length+' / 4 · '+esc(it.id.slice(0,7))+(it.stale?' · Review':'')+'</option>');
      const revision=items.length?'<div class="result-actions"><label>Saved progress<select class="progress-revision">'+
        options.join('')+'</select></label><button type="button" class="resume-runs">Select saved runs</button>'+
        '<button type="button" class="export-check">Export check</button></div>':'';
      const rows=[...order].map((code,i)=>{
        const r=runs[i];
        return ['S'+(1+Math.floor(i/2))+' · '+(1+i%2)+' · '+code,r?.filename??(i===n?'Next':'—'),
          r?r.usable+' / '+r.eligible:'—',r?.documented??'—'];
      });
      const sessions=(report?.sessions||[]).map((s,i)=>{
        const detail=[s.reason,...Object.entries(s.excluded).map(([k,v])=>k+' × '+v)].filter(Boolean);
        return '<p><b>Session '+(i+1)+'</b> · '+s.usable+' usable pairs · '+s.documented+' with tire records'+
          (detail.length?'<br><span class="quiet">'+esc(detail.join(' · '))+'</span>':'')+'</p>';
      }).join('');
      const issues=runs.map((r,i)=>{
        const reasons=[...r.issues,...Object.entries(r.excluded).map(([k,v])=>k+' × '+v)];
        return reasons.length?'<p><b>'+esc(r.filename)+'</b> · '+esc(reasons.join(' · '))+'</p>':'';
      }).join('');
      host.innerHTML=revision+(history.issues?'<p class="reverse">Unreadable checks skipped · '+history.issues+'</p>':'')+
        '<p class="progress-next"><b>'+n+' / 4</b> '+next+'</p>'+
        (item?.stale?'<p class="reverse">Original missing or tire records changed. Restore the files or verify again.</p>':'')+
        (n?table(['Run','Recording','Usable / eligible','Tire records'],rows)+sessions:'')+
        (summary?'<p class="'+(report.enough_documented?'quiet':'reverse')+'">'+summary+'</p>':'')+
        (issues?'<details><summary>Run warnings and exclusions</summary>'+issues+'</details>':'')+
        (n<4&&n?'<p class="quiet">To resume, select saved runs and add the next recording.</p>':'');
      if(!n)return;
      host.querySelector('select').onchange=e=>{
        checks.forEach(x=>x.checked=false);
        change();
        show(Number(e.target.value));
      };
      host.querySelector('.export-check').onclick=()=>download(JSON.stringify(item,null,2),'stint-progress-'+item.id.slice(0,10));
      const button=host.querySelector('.resume-runs');
      const saved=new Set(runs.map(r=>r.sha256));
      if(checks.filter(x=>saved.has(x.dataset.sha)).length!==n){
        button.disabled=true;
        button.textContent='Runs unavailable';
      }
      button.onclick=()=>{
        checks.forEach(x=>x.checked=saved.has(x.dataset.sha));
        change(n===4?item.id:null,item.stale);
      };
    }
    show(0);
    return item=>{
      const i=items.findIndex(x=>x.id===item.id);
      if(i>=0)items[i]=item;
      else items.unshift(item);
      show(i>=0?i:0);
    };
  }
  function display(data,preferred){
    const {frozen:f,results}=data,p=f.plan,k=p.setting;
    const options=data.candidates;
    const target=q('.experiment-detail');
    const planLabel=k?esc(k)+' · '+esc(p.baseline[k])+' → '+esc(p.variant[k]):'A/A · Baseline repeat';
    target.innerHTML=`<h4>${planLabel}</h4>
      <p>${p.orders.join(' / ')} · ${p.minimum}+ pairs per session · ${esc(p.scope[2]||'Default layout')} · Build ${esc(p.scope[3])}</p>
      <button type="button" class="export-plan">Download plan</button>
      <details class="preflight"><summary>Pre-session checks</summary><div class="prep-body"></div></details>
      <details class="choose-test" ${results.length?'':'open'}><summary>Post-run checks · Score four new recordings</summary>
      <div class="run-progress"></div>
      <p>Select all runs so far to verify without revealing pace. Scoring needs two runs from each of two fresh sessions.</p>
      <p class="quiet">Stint checks original files in recording order. Worksheet exclusions do not apply.</p>
      ${options.length?'<div class="test-files">'+options.map(r=>'<label><input type="checkbox" value="'+esc(r.id)+'" data-sha="'+esc(r.sha256)+'"><span>'+esc(r.filename)+
        ' · '+esc(date(r.recorded_at))+'</span></label>').join('')+'</div>':''}
      ${options.length<4?'<p>Found '+options.length+' newer recordings. Select Refresh after each import.</p>':''}
      <div class="result-actions"><button type="button" class="verify-runs" disabled>Verify and save progress</button>
      <button type="button" class="score-test" disabled>Score selected runs</button> <span class="chosen-count">0 / 4 selected</span></div>
      <p role="status" class="score-status"></p></details>
      ${results.length?`<div class="result-actions"><label>Saved results<select class="test-history">
      ${results.map((r,i)=>'<option value="'+i+'">'+esc(date(r.saved_at))+' · '+r.evidence.result.events.map(e=>e.provisional.pairs.length).join(' / ')+' pairs</option>').join('')}
      </select></label><button type="button" class="export-result">Export result</button></div><div class="test-analysis"></div>`:'<p class="quiet">No scored sessions yet.</p>'}`;
    preflight(q('.preflight'),active);
    q('.export-plan').onclick=()=>download(data.download,'stint-plan-'+active.slice(0,10));
    const checks=[...target.querySelectorAll('.test-files input')],chosen=()=>checks.filter(x=>x.checked).map(x=>x.value);
    const score=q('.score-test'),status=q('.score-status');
    const verify=q('.verify-runs'),host=q('.run-progress');
    let progressID=null;
    function change(token=null,stale=false){
      progressID=token;
      status.classList.remove('reverse');
      status.textContent=token?'Scoring will check the saved recording and tire record versions.':'';
      const n=chosen().length;
      verify.disabled=!n;
      checks.forEach(x=>x.disabled=!x.checked&&n>=4);
      score.disabled=n!==4;
      if(stale&&token){
        score.disabled=true;
        status.classList.add('reverse');
        status.textContent='Saved evidence changed. Verify and save progress again before scoring.';
      }
      q('.chosen-count').textContent=n+' / 4 selected';
    }
    checks.forEach(x=>x.onchange=()=>change());
    const saved=progress(host,data.progress,p,checks,change);
    verify.onclick=async()=>{
      const id=revision;
      verify.disabled=score.disabled=true;
      host.inert=true;
      checks.forEach(x=>x.disabled=true);
      status.textContent='Verifying original recordings and matching completed sessions…';
      try{
        const item=await post('/api/experiments/verify',{id:active,runs:chosen()});
        if(id===revision){
          saved(item);
          change(item.check.runs.length===4?item.id:null);
          status.textContent=progressID?'Progress saved. Scoring will recheck these files and tire records.':'Progress saved. Pace remains hidden.';
          host.scrollIntoView({block:'center'});
        }
      }catch(e){if(id===revision){
        change(progressID,true);
        status.classList.add('reverse');
        status.textContent=e.message;
      }}
      finally{host.inert=false;}
    };
    score.onclick=async()=>{
      const id=revision;
      verify.disabled=score.disabled=true;
      host.inert=true;
      checks.forEach(x=>x.disabled=true);
      status.textContent='Checking original recordings and tire service evidence…';
      try{
        const res=await post('/api/experiments/score',{id:active,runs:chosen(),progress_id:progressID});
        if(id===revision)await refresh(active,res.result_id);
      }catch(e){if(id===revision){
        change(progressID,true);
        status.classList.add('reverse');
        status.textContent=e.message;
      }}
      finally{host.inert=false;}
    };
    if(results.length){
      const select=q('.test-history');
      if(preferred)select.selectedIndex=Math.max(0,results.findIndex(r=>r.id===preferred));
      const current=()=>results[select.selectedIndex];
      select.onchange=()=>{
        const host=q('.test-analysis');
        host.innerHTML=resultView(current());
        if(k)validationPanel(host,data.repeats,current());
      };
      select.onchange();
      q('.export-result').onclick=()=>download(JSON.stringify(current(),null,2),'stint-result-'+current().id.slice(0,10));
    }
  }
  async function show(key,preferred){
    const id=++revision;
    active=key;
    const target=q('.experiment-detail');
    target.textContent='Loading experiment…';
    try{
      const data=await api('/api/experiments?id='+encodeURIComponent(key));
      if(id===revision)display(data,preferred);
    }catch(e){if(id===revision)target.textContent=e.message;}
  }
  async function refresh(key=active,preferred){
    const id=++revision;
    loaded=true;
    shelf.textContent='Loading saved plans…';
    try{
      const {items,issues}=await api('/api/experiments');
      if(id!==revision)return;
      shelf.innerHTML=`<div class="result-actions">${items.length?`<label>Saved plans<select class="saved-plans">
        ${items.map(r=>'<option value="'+esc(r.plan_id)+'">'+esc(r.name)+' · '+r.results+' results · '+esc(r.plan_id.slice(0,7))+'</option>').join('')}
        </select></label>`:'<p>No saved experiments. Build a test below or import a plan.</p>'}
        <button type="button" class="load-plan">Import plan</button><input type="file" accept=".json" hidden>
        <button type="button" class="refresh-tests">Refresh</button></div>
        <p class="shelf-note" role="status">${issues?issues+' unreadable items skipped.':''}</p><div class="experiment-detail"></div>`;
      const input=q('input[type=file]');
      q('.load-plan').onclick=()=>input.click();
      input.onchange=async()=>{
        const file=input.files[0];
        if(!file)return;
        try{
          if(file.size>900000)throw new Error('Choose a Stint plan under 900 KB.');
          const frozen=JSON.parse(await file.text());
          await save(frozen,frozen.name||file.name.replace(/\.json$/i,''));
        }catch(e){q('.shelf-note').textContent=e.message;}
      };
      q('.refresh-tests').onclick=()=>refresh();
      if(items.length){
        const select=q('.saved-plans');
        select.value=items.some(r=>r.plan_id===key)?key:items[0].plan_id;
        select.onchange=()=>show(select.value);
        await show(select.value,preferred);
      }
    }catch(e){if(id===revision){shelf.textContent=e.message;loaded=false;}}
  }
  async function save(frozen,name){
    const saved=await post('/api/experiments/save',{frozen:{plan:frozen.plan,plan_id:frozen.plan_id},name});
    loaded=true;
    root.open=true;
    await refresh(saved.plan_id);
    root.scrollIntoView({block:'center'});
  }
  root.ontoggle=()=>{if(root.open&&!loaded)refresh();};
  return {save,refresh};
})();
