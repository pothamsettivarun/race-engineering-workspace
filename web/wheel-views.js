'use strict';
// Exports use the inspector arrays before drawing or number formatting.
const WheelViews=(()=>{
  function evidence(settings,series,visible,impact){
    const laps=series.map((r,s)=>{
      const source=settings.sources[s];
      const ids=r.sample.map((_,i)=>i).filter(i=>visible(s,i));
      const spans=[];
      for(const i of ids){
        const last=spans.at(-1);
        if(!last||last[1]+1!==r.sample[i]||r.cut.has(i)) spans.push([r.sample[i],r.sample[i]]);
        else last[1]=r.sample[i];
      }
      const keys=new Set(settings.order);
      for(const key of settings.order) for(const input of r.channels[key].inputs||[]) keys.add(input);
      const channels={};
      for(const key of keys){
        const {values,status,display,recorded,factor,formula,inputs}=r.channels[key];
        const entry={status,display,recorded,factor,formula,inputs};
        if(values){
          let low=null,high=null;
          entry.values=ids.map(i=>{
            const y=values[i];
            if(Number.isFinite(y)){
              if(low==null||y<low.value) low={sample:r.sample[i],value:y};
              if(high==null||y>high.value) high={sample:r.sample[i],value:y};
            }
            return y;
          });
          const tick=r.sample.indexOf(source.cursor);
          const cursor=!source.gap&&tick>=0&&visible(s,tick)&&Number.isFinite(values[tick])?values[tick]:null;
          Object.assign(entry,{low,high,cursor});
        }
        channels[key]=entry;
      }
      const lap={source,number:r.number,rate_hz:r.rate,spans_inclusive:spans,
        sample:ids.map(i=>r.sample[i]),distance_pct:ids.map(i=>r.distance[i]),
        elapsed_s:ids.map(i=>r.elapsed[i]),channels};
      if(settings.mode==='dampers'){
        const origin=r.elapsed[r.sample.indexOf(source.zero)];
        const time=settings.timed?[origin-settings.span,origin+settings.span]:null;
        lap.dampers={};
        for(const key of settings.order){
          const h=Damper.distribution(r,key,settings.width,settings.bounds,time);
          const v=r.channels[key].values;
          h.bins.forEach((b,n)=>{
            b.label=Damper.label(n,settings.width);
            b.share_pct=h.included?100*b.seconds/h.included:null;
            b.intervals=b.intervals.map(({i,lo,hi})=>({
              samples:[r.sample[i-1],r.sample[i]],fractions:[lo,hi],
              elapsed_s:[r.elapsed[i-1],r.elapsed[i]],velocity_mm_s:[v[i-1],v[i]]
            }));
          });
          lap.dampers[key]=h;
        }
      }
      return lap;
    });
    const difference={};
    if(laps.length===2){
      for(const key of settings.order){
        if(settings.mode==='dampers'){
          difference[key]=laps[0].dampers[key].bins.map((b,i)=>{
            const other=laps[1].dampers[key].bins[i];
            return b.share_pct==null||other.share_pct==null?null:b.share_pct-other.share_pct;
          });
        }else{
          const [a,b]=laps.map(l=>l.channels[key].cursor);
          difference[key]=laps.every(l=>!l.source.gap)&&Number.isFinite(a)&&Number.isFinite(b)?a-b:null;
        }
      }
    }
    let histogram=null;
    if(settings.mode==='dampers'){
      const shares=laps.flatMap(l=>Object.values(l.dampers).flatMap(h=>h.bins.map(b=>b.share_pct||0)));
      histogram={scale_pct:[0,Math.max(5,Math.ceil(Math.max(...shares)/5)*5)],
        edges_mm_s:Array.from({length:21},(_,i)=>(i-10)*settings.width),
        rule:'Mean endpoint speed, lower inclusive, upper exclusive. Interval fractions inside both axes.'};
    }
    return {format:'stint-wheel-evidence-v1',settings,laps,impact,histogram,
      comparison:{metric:settings.mode==='dampers'?'bin_share_pp':'cursor_display_units',
        selected_minus_reference:difference}};
  }

  function download(report){
    const file=new Blob([JSON.stringify(report)+'\n'],{type:'application/json'});
    const link=document.createElement('a');
    link.href=URL.createObjectURL(file);
    link.download='stint-'+report.settings.mode+'-lap-'+report.laps[0].number+'.json';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }

  function attach({snapshot,activate,reorder,lock,labels,matches}){
    const panel=$('view-library'),picker=$('view-revision'),name=$('view-name');
    const message=$('view-message'),channels=$('view-channel');
    let revisions=[],generation=0;
    function populate(){
      const v=snapshot();
      const axis=v.timed?'±'+v.span+' s':v.bounds.map(n=>n.toFixed(2)).join('–')+'%';
      $('view-context').textContent='Current · '+v.mode[0].toUpperCase()+v.mode.slice(1)+' · '+v.order.length+' channels · '+axis;
      $('view-lock').checked=v.lock;
      $('view-lock').disabled=v.mode==='dampers';
      const names=labels();
      channels.replaceChildren(...v.order.map((key,i)=>new Option((i+1)+'  '+(names[key]||key),key)));
      $('view-order').hidden=v.mode==='dampers';
    }
    function showLibrary(){
      picker.replaceChildren(...revisions.map((r,i)=>new Option(r.name+' · r'+r.revision+' · '+r.settings.mode,i)));
      picker.disabled=$('view-apply').disabled=!revisions.length;
      if(!revisions.length) picker.add(new Option('No saved views yet'));
      describe();
    }
    function describe(){
      const r=revisions[picker.selectedIndex];
      const matched=r&&matches(r.settings);
      $('view-source').textContent=!r?'Save the current inspector to start a revision history.':
        r.created.slice(0,10)+' · '+(matched?'Matching recording · restore saved laps':'Different sources · use current laps and remap by distance');
      name.value=r?.name||'';
    }
    picker.onchange=()=>{describe();message.textContent='';};
    $('view-open').onclick=async()=>{
      const id=++generation;
      panel.showModal();populate();
      revisions=[];showLibrary();
      message.textContent='Reading revisions…';
      $('view-save').disabled=true;
      try{
        const data=await post('/api/wheel-views',{});
        if(id!==generation) return;
        revisions=data.views;showLibrary();
        $('view-save').disabled=!!data.unreadable;
        message.textContent=data.unreadable?data.unreadable+' unreadable revisions. Restore a verified backup.':'';
      }catch(e){if(id===generation) message.textContent=e.message;}
    };
    panel.onclose=()=>generation++;
    $('view-close').onclick=()=>panel.close();
    $('view-save').onclick=async()=>{
      const id=generation;
      $('view-save').disabled=true;
      try{
        const row=await post('/api/wheel-views/save',{name:name.value,settings:snapshot()});
        if(id!==generation) return;
        revisions.unshift(row);showLibrary();
        message.textContent='Saved '+row.name+' · revision '+row.revision;
      }catch(e){if(id===generation) message.textContent=e.message;}
      finally{if(id===generation) $('view-save').disabled=false;}
    };
    $('view-apply').onclick=()=>{
      const row=revisions[picker.selectedIndex];
      if(row){panel.close();activate(row);}
    };
    $('view-lock').onchange=e=>lock(e.target.checked);
    for(const d of [-1,1]) $(d<0?'view-up':'view-down').onclick=()=>{
      const key=channels.value;
      reorder(key,d);populate();channels.value=key;
    };
  }
  return {attach,evidence,download};
})();
if(typeof module!=='undefined') module.exports=WheelViews;
