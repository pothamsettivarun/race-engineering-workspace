// On-demand inspection is independent of the worksheet's saved display channels.
(() => {
  const dialog = $('channel-catalog'), list = $('catalog-list'), detail = $('catalog-detail');
  const search = $('catalog-search'), group = $('catalog-group'), count = $('catalog-count');
  const endpoint = '/api/channel-catalog';
  const messages = {
    summary:'Summary only. Attach the original recording from the Circuit pane to inspect its channels.',
    unverified:'The original recording is missing or failed verification. Restore the retained IBT to inspect samples.',
    missing:'This channel is missing from the recording.',
    array:'This channel stores an array at each tick. Individual elements cannot be plotted yet.',
    text:'Text channels have no numeric trace.',
    empty:'No samples in this distance range.',
    invalid:'No finite readings in this distance range.',
    missing_bounds:'Original sample bounds are unavailable for this lap.'
  };
  let channels, selected, context, visibleRows, request = 0;
  function searchText(c){
    const wheels = {LF:'left front',RF:'right front',LR:'left rear',RR:'right rear'};
    const signals = {shockVel:'shock velocity damper speed',shockDefl:'shock deflection damper travel',rideHeight:'ride height'};
    const corner = c.group==='Suspension' ? (wheels[c.name.slice(0,2)]||'')+' '+(signals[c.name.slice(2)]||'') : '';
    return [c.name,c.group,corner].join(' ').toLowerCase();
  }
  const num = n => n == null ? '—' : Number.isInteger(n) ? String(n) : Number(n.toPrecision(6)).toString();
  const current = () => ({
    run_id:state.run?.id, lap_ids:[state.lap,state.reference].filter(x=>x!=null), distance_range:[...state.zoom]
  });
  const active = token => token===request && dialog.open && JSON.stringify(context)===JSON.stringify(current());

  function filter(){
    const terms = search.value.trim().toLowerCase().split(/\s+/);
    const shown = channels.filter(c=>(!group.value || group.value===c.group)
      && terms.every(t=>searchText(c).includes(t)));
    count.textContent = shown.length+' of '+channels.length;
    let last;
    list.innerHTML = shown.map(c=>{
      const heading = last===c.group ? '' : '<h3>'+esc(c.group)+'</h3>';
      last = c.group;
      const unit = c.status==='scalar' ? c.display || '—' : c.status==='array' ? 'Array × '+c.count : 'Text';
      return heading+`<button type="button" data-name="${esc(c.name)}" aria-pressed="${c===selected}">
        <span>${esc(c.name)}</span><small>${esc(unit)}</small></button>`;
    }).join('') || '<p>No matching channel. Try a shorter name or another group.</p>';
    list.scrollTop = 0;
  }

  function preview(rows){
    const ready = rows.filter(r=>r.available);
    if(!ready.length) return '';
    const [lo,hi] = context.distance_range;
    const min = Math.min(...ready.map(r=>r.min)), max = Math.max(...ready.map(r=>r.max));
    const width = Math.max(200,detail.clientWidth-40), height = width<400 ? 116 : 180;
    const x = d=>4+(width-8)*(d-lo)/(hi-lo);
    const y = v=>min===max ? height/2 : 6+(height-12)*(max-v)/(max-min);
    const grid = [0,.25,.5,.75,1].map(t=>
      `<path stroke="#26323e" d="M${4+t*(width-8)} 0V${height} M0 ${6+t*(height-12)}H${width}"/>`).join('');
    const paths = rows.map((r,i)=>{
      if(!r.available) return '';
      const trace = r.trace, breaks = new Set(trace.breaks);
      let d = '', move = true;
      trace.y.forEach((v,j)=>{
        if(v==null){ move=true; return; }
        const start = move || breaks.has(j);
        d+=(start?'M':'L')+x(trace.x[j]).toFixed(2)+' '+y(v).toFixed(2)+(start?'h0':'');
        move=false;
      });
      return `<path d="${d}" stroke="${i?'#fff':'#2999ff'}" ${i?'stroke-dasharray="5 4"':''} stroke-width="1.8" stroke-linecap="round" fill="none"/>`;
    }).join('');
    return `<div class="catalog-axis"><span>${num(max)} ${esc(selected.display)}</span><span>${ready.some(r=>r.trace.kind==='envelope')?'Min/max envelope':'Native samples'}</span></div>
      <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(selected.name)} by lap distance">${grid}${paths}</svg>
      <div class="catalog-axis"><span>${num(min)} ${esc(selected.display)}</span></div>
      <div class="catalog-axis"><span>${num(lo)}%</span>Lap distance<span>${num(hi)}%</span></div>`;
  }

  function comparison(rows){
    const cells = (key,label) => `<tr><th scope="row">${label}</th>${rows.map(r=>{
      if(!r.available) return '<td>—</td>';
      const sample = r.trace[key]?.sample;
      return `<td>${num(r[key])}${sample==null?'':` <small>#${sample}</small>`}</td>`;
    }).join('')}</tr>`;
    return `<table><thead><tr><th>${esc(selected.display || 'Raw')}</th>${rows.map((r,i)=>
      `<th scope="col" class="catalog-lap">${i?'Reference':'Selected'} · L${r.number}</th>`).join('')}</tr></thead>
      <tbody><tr><th scope="row">Samples</th>${rows.map(r=>`<td>${r.available?
        r.valid_sample_count+' valid · '+r.invalid_sample_count+' invalid':esc(messages[r.status])}</td>`).join('')}</tr>
      ${cells('timing_breaks','Time gaps')}
      ${cells('min','Minimum')}${cells('max','Maximum')}${cells('mean','Mean')}</tbody></table>
      ${preview(rows)}`;
  }

  async function inspect(c){
    selected = c;
    visibleRows = null;
    const token = ++request;
    for(const b of list.querySelectorAll('button')) b.setAttribute('aria-pressed',b.dataset.name===c.name);
    const fields = [['Recorded',c.recorded||'Unspecified'],['Display',c.display||'Raw'],['Rate',c.rate+' Hz'],
      ['Type',c.type],['Count',c.count]];
    detail.innerHTML = `<h3>${esc(c.name)}</h3><dl>${fields.map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
      <p>${c.factor===1?'Raw values':`Recorded value × ${num(c.factor)}`} · ${esc(c.group)}</p>
      ${c.group==='Suspension'?'<button type="button" id="catalog-wheels">Pin four wheels</button>':''}
      <div id="catalog-values">Reading samples…</div>`;
    detail.scrollTop=0;
    const box = $('catalog-values');
    if(c.status!=='scalar'){
      box.textContent = messages[c.status]+' Applies to all laps in this recording.';
      return;
    }
    try {
      const data = await post(endpoint,{...context,channel:c.name,pixels:Math.min(4096,Math.max(40,detail.clientWidth))});
      if(!active(token)) return;
      if(data.status!=='ready') box.textContent=messages[data.status];
      else {
        visibleRows=data.rows;
        box.innerHTML=comparison(visibleRows);
      }
    } catch(e){ if(active(token)) box.textContent=e.message; }
  }

  async function open(){
    const token = ++request;
    context=current();
    channels=[]; selected=null; visibleRows=null; search.value=''; list.replaceChildren();
    group.innerHTML='<option value="">All groups</option>';
    search.disabled=group.disabled=true;
    count.textContent='';
    $('catalog-window').textContent=context.distance_range.map(num).join('–')+'% lap distance';
    detail.textContent='Reading channel headers…';
    dialog.showModal();
    if(!context.lap_ids.length){ detail.textContent='Select a lap in Telemetry first.'; return; }
    try {
      const data=await post(endpoint,context);
      if(!active(token)) return;
      if(data.status!=='ready'){ detail.textContent=messages[data.status]; return; }
      channels=data.channels;
      const groups=[...new Set(channels.map(c=>c.group))];
      for(const g of groups) group.add(new Option(g,g));
      search.disabled=group.disabled=false;
      filter();
      detail.innerHTML=`<h3>${channels.length} recorded channels</h3>
        <p>Select a channel to inspect original samples for the current lap distance range.</p>
        <div id="catalog-groups">${groups.map(g=>`<button type="button" data-group="${esc(g)}">${esc(g)} <small>${channels.filter(c=>c.group===g).length}</small></button>`).join('')}</div>`;
      search.focus();
    } catch(e){ if(active(token)) detail.textContent=e.message; }
  }
  list.onclick=e=>{
    const button=e.target.closest('button[data-name]');
    if(button) inspect(channels.find(c=>c.name===button.dataset.name));
  };
  detail.onclick=e=>{
    if(e.target.id==='catalog-wheels'){
      dialog.close();
      window.WheelInspection.telemetry(true);
      return;
    }
    const b=e.target.closest('button[data-group]');
    if(b){ group.value=b.dataset.group; search.value=''; filter(); search.focus(); }
  };
  search.oninput=group.onchange=filter;
  $('catalog-open').onclick=$('catalog-browser-open').onclick=open;
  $('catalog-close').onclick=()=>dialog.close();
  new ResizeObserver(()=>{
    if(!dialog.open) return;
    if(visibleRows) $('catalog-values').innerHTML=comparison(visibleRows);
    list.querySelector('button[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
  }).observe(detail);
  dialog.onclose=()=>{ request++; visibleRows=null; };
})();
