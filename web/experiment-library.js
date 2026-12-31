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
  function display(data,preferred){
    const {frozen:f,results}=data,p=f.plan,k=p.setting;
    const options=data.candidates;
    const target=q('.experiment-detail');
    const planLabel=k?esc(k)+' · '+esc(p.baseline[k])+' → '+esc(p.variant[k]):'A/A · Baseline repeat';
    target.innerHTML=`<h4>${planLabel}</h4>
      <p>${p.orders.join(' / ')} · ${p.minimum}+ pairs per session · ${esc(p.scope[2]||'Default layout')} · Build ${esc(p.scope[3])}</p>
      <button type="button" class="export-plan">Download plan</button>
      <details class="choose-test" ${results.length?'':'open'}><summary>Score four new recordings</summary>
      <p class="quiet">Select two runs from each of two new sessions. Stint checks order by recording time and rebuilds lap eligibility from the originals. Worksheet exclusions do not apply.</p>
      ${options.length?'<div class="test-files">'+options.map(r=>'<label><input type="checkbox" value="'+esc(r.id)+'"><span>'+esc(r.filename)+
        ' · '+esc(date(r.recorded_at))+'</span></label>').join('')+'</div>':''}
      ${options.length<4?'<p>Found '+options.length+' newer recordings for this car, layout and build. Import four qualifying runs and select Refresh.</p>':''}
      <button type="button" class="score-test" disabled>Score selected runs</button> <span class="chosen-count">0 / 4</span>
      <p role="status" class="score-status"></p></details>
      ${results.length?`<div class="result-actions"><label>Saved results<select class="test-history">
      ${results.map((r,i)=>'<option value="'+i+'">'+esc(date(r.saved_at))+' · '+r.evidence.result.events.map(e=>e.provisional.pairs.length).join(' / ')+' pairs</option>').join('')}
      </select></label><button type="button" class="export-result">Export result</button></div><div class="test-analysis"></div>`:'<p class="quiet">No scored sessions yet.</p>'}`;
    q('.export-plan').onclick=()=>download(data.download,'stint-plan-'+active.slice(0,10));
    const checks=[...target.querySelectorAll('.test-files input')],chosen=()=>checks.filter(x=>x.checked).map(x=>x.value);
    const score=q('.score-test'),status=q('.score-status');
    function change(){
      const n=chosen().length;
      checks.forEach(x=>x.disabled=!x.checked&&n>=4);
      score.disabled=n!==4;
      q('.chosen-count').textContent=n+' / 4';
    }
    checks.forEach(x=>x.onchange=change);
    score.onclick=async()=>{
      const id=revision;
      score.disabled=true;
      checks.forEach(x=>x.disabled=true);
      status.textContent='Checking original recordings and tire service evidence…';
      try{
        const res=await post('/api/experiments/score',{id:active,runs:chosen()});
        if(id===revision)await refresh(active,res.result_id);
      }catch(e){if(id===revision){status.textContent=e.message;change();}}
    };
    if(results.length){
      const select=q('.test-history');
      if(preferred)select.selectedIndex=Math.max(0,results.findIndex(r=>r.id===preferred));
      const current=()=>results[select.selectedIndex];
      select.onchange=()=>q('.test-analysis').innerHTML=resultView(current());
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
