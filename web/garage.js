'use strict';

// Sheets remain separate from the worksheet. Reopening never edits a run or a verdict.
(()=>{
  const dialog=$('garage-dialog'),status=$('garage-status'),file=$('garage-file'),
    current=$('garage-current'),base=$('garage-base'),filter=$('garage-filter'),
    search=$('garage-search'),description=$('garage-description'),values=$('garage-values');
  let items=[],selected=null,request=0;
  const groups={candidates:'Candidate settings',load:'Fuel load',readouts:'Garage and calculated readouts'};
  const name=item=>item.title+' · '+item.filename+' · '+item.id.slice(0,8);
  const mismatch=item=>item.filename.replace(/\.html?$/i,'').toLowerCase()!==item.title.toLowerCase();
  function draw(){
    if(!selected)return;
    const query=search.value.toLowerCase().trim();
    const rows=selected.rows.filter(row=>(filter.value==='all'||row.status===filter.value)
      &&(row.section+' '+row.label).toLowerCase().includes(query));
    const paired=Boolean(base.value);
    values.innerHTML=Object.entries(groups).map(([key,title])=>{
      const fields=rows.filter(r=>r.group===key);
      if(!fields.length)return '';
      return `<h3>${title} · ${fields.length}</h3><div class="garage-table ${paired?'paired':''}">
        <b>Section / field</b>${paired?'<b>Baseline</b>':''}<b>Current</b>
        ${fields.map(r=>`<span><small>${esc(r.section)}</small>${esc(r.label)}</span>
          ${paired?`<span>${esc(r.before??'—')}</span>`:''}<span class="${r.status==='different'?'changed':''}">${esc(paired?r.after??'—':r.value)}</span>`).join('')}</div>`;
    }).join('')||'<p class="quiet">No fields match this selection.</p>';
  }
  function baselines(preferred){
    base.replaceChildren(new Option('View current sheet only',''));
    if(state.run?.recording)base.add(new Option('Open recording · '+state.run.filename,'recording'));
    for(const item of items)if(item.id!==current.value)base.add(new Option(name(item),item.id));
    if([...base.options].some(o=>o.value===preferred))base.value=preferred;
  }
  async function show(){
    const stamp=++request;
    values.replaceChildren();description.replaceChildren();selected=null;
    search.value='';filter.replaceChildren();
    const query=new URLSearchParams({id:current.value});
    if(base.value==='recording')query.set('run',state.run.id);
    else if(base.value)query.set('baseline',base.value);
    const sources=items.filter(i=>i.id===current.value||i.id===base.value);
    const warnings=sources.filter(mismatch).map(i=>`<p class="revision-warning">File “${esc(i.filename)}” identifies itself as “${esc(i.title)}”.</p>`).join('');
    description.innerHTML=warnings;
    try{
      const sheet=await api('/api/garage/sheet?'+query);
      if(stamp!==request)return;
      selected=sheet;
      const count=k=>sheet.rows.filter(r=>r.status===k).length;
      if(base.value){
        for(const [k,label] of [['different','Different values'],['unmatched','Unmatched fields'],['same','Same values']])
          filter.add(new Option(label+' · '+count(k),k));
      }
      filter.add(new Option('All fields · '+sheet.rows.length,'all'));
      if(!count('different'))filter.value=count('unmatched')?'unmatched':'all';
      description.innerHTML=`<p>${esc(sheet.car)} · ${esc(sheet.track)} · ${esc(sheet.id.slice(0,12))}</p>${warnings}
        ${base.value?'<p class="quiet">Values as exported, including units. Unmatched fields lack a counterpart. A matching snapshot cannot establish which settings were used on a lap.</p>':''}`;
      draw();
    }catch(e){if(stamp===request)description.textContent=e.message;}
  }
  async function refresh(id,prior,message=''){
    const stamp=++request;
    const data=await api('/api/garage');
    if(stamp!==request)return;
    items=data.sheets;
    status.textContent=message+(data.damaged?' '+data.damaged+' unreadable sheets. Check your backup.':'');
    $('garage-pickers').hidden=!items.length;
    if(!items.length){
      status.textContent+=' Choose an exported setup sheet to inspect it or compare two revisions. Original files stay unchanged.';
      return;
    }
    current.replaceChildren(...items.map(item=>new Option(name(item),item.id)));
    if(items.some(i=>i.id===id))current.value=id;
    baselines(prior);
    await show();
  }
  document.querySelectorAll('[data-garage]').forEach(button=>button.onclick=()=>{
    dialog.showModal();
    $('garage-pickers').hidden=true;values.replaceChildren();status.textContent='Reading local sheets…';
    refresh(current.value,base.value).catch(e=>status.textContent=e.message);
  });
  $('garage-import').onclick=()=>file.click();
  file.onchange=async()=>{
    const sheet=file.files[0];
    if(!sheet)return;
    file.value='';
    if(sheet.size>512*1024){status.textContent='Choose a file up to 512 KiB.';return;}
    $('garage-import').disabled=true;
    try{
      const response=await api('/api/garage?name='+encodeURIComponent(sheet.name),
        {method:'POST',headers:{'Content-Type':'application/octet-stream'},body:sheet});
      const previous=items.find(i=>i.id===current.value);
      const latest=await api('/api/garage/sheet?id='+response.id);
      const compatible=previous&&previous.car===latest.car&&previous.track===latest.track;
      await refresh(response.id,compatible?previous.id:'',response.duplicate?'Already imported.':'Imported locally.');
    }catch(e){status.textContent=e.message;}
    finally{$('garage-import').disabled=false;}
  };
  current.onchange=()=>{baselines(base.value);show();};
  base.onchange=show;filter.onchange=draw;search.oninput=draw;
})();
