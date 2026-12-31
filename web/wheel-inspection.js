'use strict';
(() => {
  const dialog=$('wheel-inspector'), deck=$('wheel-deck'), status=$('wheel-status');
  const pins=[...$('wheel-pins').querySelectorAll('input')];
  const pickers=[$('wheel-lap'),$('wheel-ref')];
  const wheels=['LF','RF','LR','RR'];
  const lanes=[
    ...wheels.map(w=>[w+'shockVel',w+' velocity','mm/s','velocity']),
    ...wheels.map(w=>[w+'rideHeight',w+' height','mm','height']),
    ['Brake','Brake','%','inputs'],['Throttle','Throttle','%','inputs'],
    ['SteeringWheelAngle','Steering','°','inputs']
  ];
  let dampers=false, bin=Damper.wings+1, width=10;
  let platform=false, formula='PlatformMean';
  const reasons={unavailable:'No inputs',missing:'Missing',invalid:'No valid data',array:'Array',text:'Text',units:'Check units',
    summary:'Summary only. Attach the original recording in Telemetry.',unverified:'Original recording unavailable.',
    invalid_clock:'Invalid recording clock.',missing_bounds:'Missing lap bounds.',empty:'No readings in range.',
    too_large:'Over 50,000 ticks. Select a shorter distance range.'};
  const colors=['#29a5ff','#f1f4f8'];
  const pref='stint.wheelInspection.v1';
  const cache=new Map();
  let slots=[], series=[], bounds, initial, token=0, anchor=[], picks=[], owner=0, timed=false;
  let zones=[], path=[], rows=[], domain=[], center=0;
  const fmt=(n,d=1)=>Number.isFinite(n)?n.toFixed(d):'—';
  const span=()=>Number($('wheel-span').value);
  // The extra sample outside each distance edge is only for interval clipping.
  const at=(s,i)=>{
    const d=series[s].distance[i];
    return d<bounds[0]||d>bounds[1]?NaN:timed?series[s].elapsed[i]-anchor[s]:d;
  };
  const xPos=x=>(x-domain[0])/(domain[1]-domain[0]);
  const inView=x=>x>=domain[0]&&x<=domain[1];
  function nearest(s,x){
    let index=-1,delta=Infinity;
    for(let i=0;i<series[s].sample.length;i++){
      const v=at(s,i), d=Math.abs(v-x);
      if(inView(v)&&d<delta){ delta=d; index=i; }
    }
    return index;
  }

  function telemetry(pin=false){
    if(!state.run) return;
    open({run:state.run,lap:state.lap},{run:state.run,lap:state.reference},state.zoom,pin);
  }
  function open(selected,reference,range,pin=false){
    slots=[selected,reference].map(slot=>({...slot}));
    initial=[...range]; bounds=[...initial]; timed=false;
    dampers=false; bin=Damper.wings+1;
    $('damper-view').setAttribute('aria-pressed','false');
    platform=false; formula='PlatformMean';
    $('wheel-view').setAttribute('aria-pressed','true');
    $('platform-view').setAttribute('aria-pressed','false');
    let settings;
    try { settings=JSON.parse(localStorage.getItem(pref)); } catch {}
    for(const p of pins) p.checked=pin||!Array.isArray(settings?.pins)||settings.pins.includes(p.value);
    if(!pins.some(p=>p.checked)) pins.forEach(p=>p.checked=true);
    $('wheel-span').value=['1','2','5'].includes(settings?.span)?settings.span:'2';
    pickers.forEach((el,s)=>{
      const slot=slots[s];
      el.replaceChildren();
      if(s) el.add(new Option('None',''));
      for(const lap of slot.run.laps){
        const flag=lap.eligible&&!slot.run.notes?.excluded_laps?.includes(lap.id)?'':' · flagged';
        el.add(new Option('L'+lap.number+' · '+lapTime(lap.duration)+flag,lap.id));
      }
      el.value=slot.lap??'';
      el.title=slot.run.filename||slot.run.metadata.track;
    });
    const run=selected.run, map=run.corner_map;
    zones=(run.zones||[]).filter(z=>z.end>z.start);
    const chooser=$('wheel-zone');
    chooser.replaceChildren(new Option('Current range','initial'),new Option('Full lap','full'));
    zones.forEach((z,i)=>chooser.add(new Option(z.label,i)));
    const points=map?.outline?.points||map?.profile?.geometry||[];
    path=points.length>1?points.map(trackMapProjection(points)):[];
    $('wheel-map').innerHTML=path.length?
      `<svg viewBox="0 0 560 320" role="img" aria-label="Recorded track position">
      <polyline fill="none" stroke="#687a8b" stroke-width="9" points="${path.map(p=>p.x+','+p.y).join(' ')}"/>
      <circle id="wheel-marker" r="13" fill="#29a5ff" stroke="white" stroke-width="4"/></svg>`:'No recorded path';
    dialog.showModal();
    load();
  }

  async function read(slot,id){
    const body={run_id:slot.run.id,lap_ids:[slot.lap],distance_range:[...bounds],include_platform:true,include_edges:true};
    const sha=slot.run.recording?.sha256;
    const key=JSON.stringify([sha,body]);
    if(sha&&cache.has(key)) return cache.get(key);
    const r=await post('/api/wheel-inspection',body);
    if(r.status==='ready'){
      if(r.recording_sha256!==sha) throw new Error('Recording changed. Reopen the run.');
      r.cut=new Set(r.breaks);
      if(dialog.open&&id===token){
        if(cache.size>=4) cache.delete(cache.keys().next().value);
        cache.set(key,r);
      }
    }
    return r;
  }

  async function load(){
    const id=++token;
    rows=[]; series=[]; deck.replaceChildren(); $('wheel-evidence').replaceChildren();
    $('wheel-work').hidden=true;
    $('damper-tools').hidden=true;
    $('platform-inspect').hidden=true;
    status.textContent='Reading original samples…';
    timed=false; owner=0;
    $('wheel-position').textContent='';
    $('wheel-distance').setAttribute('aria-pressed','true');
    $('wheel-time').setAttribute('aria-pressed','false');
    for(const key of ['wheel-prev','wheel-next','wheel-time','wheel-span']) $(key).disabled=true;
    if(slots[0].lap==null){status.textContent='Select a lap.';return;}
    try {
      const results=await Promise.all(slots.filter(slot=>slot.lap!=null).map(slot=>read(slot,id)));
      if(!dialog.open||id!==token) return;
      if(results[0].status!=='ready'){status.textContent=reasons[results[0].status];return;}
      series=results.filter(r=>r.status==='ready');
      status.textContent=results[1]&&results[1].status!=='ready'?'Reference · '+reasons[results[1].status]:'';
      $('wheel-work').hidden=false;
      domain=bounds;
      picks=series.map((_,s)=>nearest(s,(bounds[0]+bounds[1])/2));
      center=at(0,picks[0]);
      picks=series.map((_,s)=>nearest(s,center));
      render();
    } catch(e){ if(id===token) status.textContent=e.message; }
  }

  function setMode(next){
    if(!series.length||next===timed) return;
    if(next){
      // Zero each lap at its own measured tick nearest the active distance.
      anchor=series.map((r,s)=>r.elapsed[picks[s]]);
      timed=true;
      center=0;
    } else {
      timed=false;
      domain=bounds;
      center=at(owner,picks[owner]);
      picks=series.map((_,s)=>s===owner?picks[s]:nearest(s,center));
    }
    render();
  }
  function seek(s,i){
    if(!series[s]||i<0||i>=series[s].sample.length||!inView(at(s,i))) return;
    owner=s; center=at(s,i);
    picks=series.map((_,side)=>side===s?i:nearest(side,center));
    cursor();
  }
  function step(d){if(series.length) seek(owner,picks[owner]+d);}
  function explain(missing){
    const c=series[0].channels[formula];
    $('platform-label').textContent=c.label+' · mm';
    $('platform-equation').textContent=c.formula;
    for(const b of deck.querySelectorAll('[data-formula]')) b.setAttribute('aria-pressed',b.dataset.formula===formula);
    $('platform-values').innerHTML=series.map((r,s)=>{
      const i=picks[s], current=r.channels[formula];
      const inputs=current.inputs.map(key=>{
        const input=r.channels[key];
        const value=missing[s]?'Gap':input.values?fmt(input.values[i],2):reasons[input.status];
        return `<span data-input="${key.slice(0,2)}">${key.slice(0,2)} <b>${esc(value)}</b></span>`;
      });
      const valid=!missing[s]&&Number.isFinite(current.values?.[i]);
      const result=valid?fmt(current.values[i],2)+' mm':missing[s]?'Gap':'Unavailable';
      return `<div data-side="${s}"><strong>${s?'Ref':'Lap'} ${r.number}</strong>${inputs.join('')}
        <output class="${valid?'':'absent'}">${result}</output></div>`;
    }).join('');
  }
  function cursor(){
    const position=series[owner].distance[picks[owner]];
    // Never hold the previous value through a gap in the other lap.
    const missing=series.map((r,s)=>{
      const i=picks[s];
      if(s===owner||at(s,i)===center) return false;
      if(timed) return Math.abs(at(s,i)-center)>0.75/r.rate;
      const j=at(s,i)<center?i+1:i;
      return r.cut.has(j);
    });
    const zone=zones.find(z=>position>=z.start&&position<=z.end);
    $('wheel-position').textContent=(zone?.label||'Lap')+' · '+fmt(position,3)+'%'+(timed?' · '+fmt(center,3)+' s':'');
    if(path.length){
      const p=path.reduce((a,b)=>Math.abs(a.distance-position)<=Math.abs(b.distance-position)?a:b);
      $('wheel-marker').setAttribute('cx',p.x);
      $('wheel-marker').setAttribute('cy',p.y);
    }
    $('wheel-evidence').innerHTML=series.map((r,s)=>{
      const i=picks[s];
      return `<div data-side="${s}" data-sample="${r.sample[i]}" class="${owner===s?'active':''}">
        <b>${s?'Reference':'Selected'} · L${r.number}</b>
        <span>${missing[s]?'Gap · nearest ':''}#${r.sample[i]} · ${fmt(r.elapsed[i],3)} s</span>
        <span>${fmt(r.distance[i],3)}% · ${r.rate} Hz</span>
      </div>`;
    }).join('');
    if(platform) explain(missing);
    deck.style.setProperty('--wheel-x',(100*xPos(center))+'%');
    for(const row of rows){
      row.values.forEach((cell,s)=>{
        const c=series[s].channels[row.key];
        cell.textContent=c.values?(missing[s]?'Gap':fmt(c.values[picks[s]])):reasons[c.status];
        cell.title=c.values?'Sample #'+series[s].sample[picks[s]]:c.status;
      });
    }
    for(const [id,d] of [['wheel-prev',-1],['wheel-next',1]]){
      $(id).disabled=!inView(at(owner,picks[owner]+d));
    }
  }

  function extrema(s,key){
    const c=series[s].channels[key];
    let lo=-1,hi=-1;
    if(c.values) c.values.forEach((v,i)=>{
      if(v==null||!inView(at(s,i))) return;
      if(lo<0||v<c.values[lo]) lo=i;
      if(hi<0||v>c.values[hi]) hi=i;
    });
    return [lo,hi];
  }

  function draw(row){
    const canvas=row.canvas;
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w||!h) return;
    const ratio=window.devicePixelRatio||1;
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
    const g=canvas.getContext('2d');
    g.scale(ratio,ratio);
    const [low,high]=row.scale;
    const y=v=>h-4-(h-8)*(v-low)/(high-low);
    g.strokeStyle='#1c2934'; g.lineWidth=1; g.beginPath();
    for(let i=1;i<6;i++){g.moveTo(i*w/6,0);g.lineTo(i*w/6,h);}
    g.stroke();
    if(low<=0&&high>=0){
      g.strokeStyle='#425361'; g.beginPath(); g.moveTo(0,y(0));g.lineTo(w,y(0));g.stroke();
    }
    series.forEach((r,s)=>{
      const values=r.channels[row.key].values;
      if(!values) return;
      g.strokeStyle=colors[s];g.lineWidth=s?1.15:1.45;
      g.setLineDash(s?[4,3]:[]); g.lineCap='round';g.beginPath();
      let start=true;
      values.forEach((v,i)=>{
        const axis=at(s,i);
        if(v==null||!inView(axis)){start=true;return;}
        const px=xPos(axis)*w;
        if(start||r.cut.has(i)) g.moveTo(px,y(v));
        g.lineTo(px,y(v)); start=false;
      });
      g.stroke();
    });
  }
  function render(){
    if(!series.length||!dialog.open) return;
    domain=timed?[-span(),span()]:bounds;
    $('wheel-distance').setAttribute('aria-pressed',!timed);
    $('wheel-time').setAttribute('aria-pressed',timed);
    $('wheel-time').disabled=false;
    $('wheel-span').disabled=!timed;
    $('damper-tools').hidden=!dampers;
    $('damper-help').hidden=!dampers;
    $('wheel-help').hidden=dampers;
    $('wheel-pins').hidden=platform||dampers;
    $('platform-pins').hidden=!platform;
    $('platform-inspect').hidden=!platform;
    deck.classList.toggle('damper-grid',dampers);
    if(dampers){renderDampers();cursor();return;}
    const axis=Array.from({length:7},(_,i)=>`<span>${fmt(domain[0]+i*(domain[1]-domain[0])/6,2)}${timed?'s':'%'}</span>`).join('');
    deck.innerHTML=`<div class="wheel-axis"><b>${timed?'From event':'Lap distance'}</b><div>${axis}</div>
      <div class="wheel-stats"><b>Nearest</b><span>Min</span><span>Max</span></div></div>`;
    deck.querySelectorAll('.wheel-axis>div:first-of-type span').forEach((tick,i)=>{
      tick.style.left=(i*100/6)+'%';
    });
    const scales={};
    rows=[];
    const visible=new Set(pins.filter(p=>p.checked).map(p=>p.value));
    const selectedLanes=platform?platformLanes():lanes;
    for(const [key,label,unit,group] of selectedLanes){
      if(!platform&&!visible.has(group)) continue;
      const host=document.createElement('div');
      host.className='wheel-row'; host.dataset.channel=key;
      const scaleKey=group==='inputs'?key:group;
      const scale=scales[scaleKey]??=[Infinity,-Infinity];
      host.innerHTML=`<div class="wheel-name" title="${key}"><b>${label}</b><span>${unit}</span></div>
        <div class="wheel-plot"><canvas aria-label="${label} ${unit}"></canvas></div>
        <div class="wheel-numbers"></div>`;
      if(platform&&series[0].channels[key].formula){
        const button=document.createElement('button');
        button.type='button';
        button.dataset.formula=key;
        button.textContent=label;
        button.title=series[0].channels[key].formula;
        button.onclick=()=>{formula=key;cursor();};
        host.querySelector('.wheel-name b').replaceWith(button);
      }
      const canvas=host.querySelector('canvas');
      const values=[];
      series.forEach((r,s)=>{
        const indices=extrema(s,key), c=r.channels[key];
        const strip=document.createElement('div');
        strip.className='wheel-stats';
        strip.dataset.side=s;
        const cell=document.createElement('b');
        values.push(cell); strip.append(cell);
        indices.forEach((i,n)=>{
          const b=document.createElement('button');
          b.type='button';
          b.className=n?'wheel-max':'wheel-min';
          b.disabled=i<0;
          b.textContent=i<0?'—':fmt(c.values[i]);
          if(i>=0){
            const v=c.values[i];
            scale[0]=Math.min(scale[0],v); scale[1]=Math.max(scale[1],v);
            b.dataset.sample=r.sample[i];
            b.title=`${s?'Reference':'Selected'} ${label} ${n?'maximum':'minimum'} · ${fmt(v,3)} ${unit} · #${r.sample[i]}`;
            b.setAttribute('aria-label',b.title);
            b.onclick=()=>{
              if(platform&&c.formula) formula=key;
              seek(s,i);
            };
          }
          strip.append(b);
        });
        host.querySelector('.wheel-numbers').append(strip);
      });
      function point(e){
        const box=canvas.getBoundingClientRect();
        const x=domain[0]+Math.max(0,Math.min(1,(e.clientX-box.left)/box.width))*(domain[1]-domain[0]);
        seek(owner,nearest(owner,x));
      }
      canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);point(e);deck.focus({preventScroll:true});};
      canvas.onpointermove=e=>{if(canvas.hasPointerCapture(e.pointerId)) point(e);};
      deck.append(host);
      rows.push({key,scale,canvas,values});
    }
    for(const [name,scale] of Object.entries(scales)){
      if(!Number.isFinite(scale[0])){scale[0]=0;scale[1]=1;}
      if(name==='Brake'||name==='Throttle'){
        scale[0]=Math.min(0,scale[0]); scale[1]=Math.max(100,scale[1]);
      } else if(['velocity','SteeringWheelAngle','difference','angles'].includes(name)){
        scale[1]=Math.max(1,Math.abs(scale[0]),Math.abs(scale[1])); scale[0]=-scale[1];
      }
      if(scale[0]===scale[1]){scale[0]--;scale[1]++;}
    }
    for(const row of rows){
      row.canvas.title=fmt(row.scale[0])+' to '+fmt(row.scale[1]);
      draw(row);
    }
    cursor();
  }

  function changeWidth(value){
    if(!Number.isInteger(value)||value<1||value>1000){
      $('damper-width').value=width;return;
    }
    width=value; $('damper-width').value=value;
    $('damper-preset').value=[5,10,25].includes(value)?String(value):'';
    render();
  }
  $('damper-width').onchange=e=>changeWidth(e.target.valueAsNumber);
  $('damper-preset').onchange=e=>{
    if(e.target.value) changeWidth(Number(e.target.value));
    else $('damper-width').select();
  };

  function renderDampers(){
    rows=[];deck.replaceChildren();
    let maxShare=0;
    const groups=wheels.map(w=>series.map((r,s)=>{
      const time=timed?[anchor[s]-span(),anchor[s]+span()]:null;
      const h=Damper.distribution(r,w+'shockVel',width,bounds,time);
      for(const b of h.bins){
        b.share=h.included?100*b.seconds/h.included:null;
        maxShare=Math.max(maxShare,b.share||0);
      }
      return h;
    }));
    const ceiling=Math.max(5,Math.ceil(maxShare/5)*5);
    $('damper-scale').textContent='Time share · 0–'+ceiling+'%';
    const panels=groups.map((group,n)=>{
      const panel=document.createElement('section'), wheel=wheels[n];
      panel.className='damper-panel';panel.dataset.wheel=wheel;
      panel.innerHTML=`<div class="damper-title"><b>${wheel}</b><span>Signed shaft speed · mm/s</span><output></output></div>
        <div class="damper-bars" role="group" aria-label="${wheel} speed bins"></div>
        <div class="damper-axis"><span>&lt; −${width*10}</span><span>−${width*5}</span><b>0</b><span>+${width*5}</span><span>≥ ${width*10}</span></div>
        <div class="damper-readings"></div>`;
      const chart=panel.querySelector('.damper-bars');
      const bars=group[0].bins.map((_,i)=>{
        const button=document.createElement('button');
        button.type='button';button.dataset.bin=i;
        const labels=group.map((h,s)=>{
          const {share,seconds}=h.bins[i], bar=document.createElement('i');
          bar.style.height=(100*(share||0)/ceiling)+'%';
          bar.dataset.side=s;button.append(bar);
          return 'L'+series[s].number+' '+(share==null?'unavailable':fmt(share,2)+'% · '+fmt(seconds,3)+' s');
        });
        button.title=wheel+' '+Damper.label(i,width)+' mm/s · '+labels.join(' · ');
        button.setAttribute('aria-label',button.title);
        button.onclick=()=>{bin=i;selectBin();};
        chart.append(button);
        return button;
      });
      const lines=group.map((h,s)=>{
        const r=series[s], line=document.createElement('div');
        line.dataset.side=s;
        const coverage=h.coverage==null?'—':fmt(100*h.coverage,1)+'%';
        const c=r.channels[wheel+'shockVel'];
        const note=c.values?(h.included?'':'No valid intervals'):reasons[c.status];
        line.innerHTML=`<div><b>L${r.number}</b><strong></strong><span>${fmt(h.included,3)} s used · ${fmt(h.excluded,3)} s out · ${coverage}</span></div>
          <button type="button" class="damper-strip" aria-label="Next matching ${wheel} interval on lap ${r.number}"><svg preserveAspectRatio="none" viewBox="0 0 1000 10"></svg></button>`;
        line.title=fmt(h.gaps,4)+' s discontinuities · '+fmt(h.invalid,4)+' s invalid · '+h.clock+' nonpositive clock steps';
        if(h.clock) line.querySelector('span').textContent+=' · '+h.clock+' clock breaks';
        panel.querySelector('.damper-readings').append(line);
        const strip=line.querySelector('button');
        const axis=i=>timed?r.elapsed[i]-anchor[s]:r.distance[i];
        const position=({i},fraction)=>xPos(axis(i-1)+(axis(i)-axis(i-1))*fraction)*1000;
        return ()=>{
          const b=h.bins[bin],hits=b.intervals;
          line.querySelector('strong').textContent=note||fmt(b.share,2)+'% · '+fmt(b.seconds,3)+' s';
          strip.disabled=!hits.length;
          strip.title=hits.length+' matching intervals · '+line.title;
          const segments=hits.map(hit=>{
            const x=position(hit,hit.lo),end=position(hit,hit.hi);
            return 'M'+x.toFixed(3)+' 5H'+Math.max(x+.5,end).toFixed(3);
          });
          strip.firstChild.innerHTML='<path d="'+segments.join('')+'" stroke="currentColor" stroke-width="10"/>';
          strip.onclick=()=>{
            const target=({i})=>inView(at(s,i))?i:i-1;
            const match=hits.find(hit=>target(hit)>picks[s])||hits[0];
            if(match) seek(s,target(match));
          };
        };
      });
      const ruler=document.createElement('div');
      ruler.className='damper-ruler';
      const tick=x=>timed?x+' s':fmt(x,2)+'%';
      ruler.innerHTML=`<span>${tick(domain[0])}</span><span>Matches · ${timed?'event time':'lap distance'}</span><span>${tick(domain[1])}</span>`;
      panel.append(ruler);deck.append(panel);
      return ()=>{
        bars.forEach((b,i)=>{b.tabIndex=i===bin?0:-1;b.setAttribute('aria-pressed',i===bin);});
        const delta=group[0].bins[bin].share,ref=group[1]?.bins[bin].share;
        const difference=Math.round((delta-ref)*100)/100;
        panel.querySelector('output').textContent=delta==null||ref==null?'':(difference>0?'+':'')+fmt(difference,2)+' pp';
        panel.querySelector('output').title='Selected minus reference in percentage points';
        lines.forEach(update=>update());
      };
    });
    function selectBin(){
      $('damper-bin').textContent=Damper.label(bin,width)+' mm/s';
      panels.forEach(update=>update());
    }
    selectBin();
  }

  function platformLanes(){
    const channels=series[0].channels;
    const items=Object.entries(channels).filter(([,c])=>c.formula).map(([k,c])=>
      [k,c.label,'mm',k.endsWith('Mean')?'height':'difference']);
    if($('platform-angles').checked) items.push(['Pitch','Pitch','° recorded','angles'],['Roll','Roll','° recorded','angles']);
    if($('platform-driver').checked) items.push(...lanes.filter(l=>l[3]==='inputs'));
    return items;
  }
  function setView(active,histogram=false){
    dampers=histogram;
    $('damper-view').setAttribute('aria-pressed',dampers);
    platform=active;
    $('wheel-view').setAttribute('aria-pressed',!active&&!dampers);
    $('platform-view').setAttribute('aria-pressed',active);
    deck.scrollTop=0;
    render();
  }
  $('damper-view').onclick=()=>setView(false,true);
  $('wheel-view').onclick=()=>setView(false);
  $('platform-view').onclick=()=>setView(true);
  $('platform-angles').onchange=$('platform-driver').onchange=render;
  function save(){
    const settings={pins:pins.filter(p=>p.checked).map(p=>p.value),span:$('wheel-span').value};
    try{localStorage.setItem(pref,JSON.stringify(settings));}catch{}
  }
  pins.forEach(box=>box.onchange=()=>{
    if(!pins.some(p=>p.checked)) box.checked=true;
    save();render();
  });
  pickers.forEach((el,s)=>el.onchange=()=>{
    slots[s].lap=el.value===''?null:Number(el.value);
    load();
  });
  $('wheel-zone').onchange=e=>{
    const key=e.target.value,z=zones[key];
    bounds=key==='initial'?initial:key==='full'?[0,100]:[z.start,z.end];
    load();
  };
  $('wheel-span').onchange=()=>{
    if(!series.length) return;
    if(Math.abs(center)>span()){
      anchor=series.map((r,s)=>r.elapsed[picks[s]]);
      center=0;
    }
    save();render();
  };
  $('wheel-distance').onclick=()=>setMode(false);
  $('wheel-time').onclick=()=>setMode(true);
  $('wheel-prev').onclick=()=>step(-1);
  $('wheel-next').onclick=()=>step(1);
  $('wheel-open').onclick=()=>telemetry();
  $('wheel-close').onclick=()=>dialog.close();
  dialog.onkeydown=e=>{
    if(e.target.matches('select,input')||!['ArrowLeft','ArrowRight'].includes(e.key)) return;
    const d=e.key==='ArrowLeft'?-1:1;
    e.preventDefault();
    if(dampers&&e.target.matches('[data-bin]')){
      const next=e.target.parentNode.querySelector('[data-bin="'+(bin+d)+'"]');
      if(next){ next.click(); next.focus(); }
    } else step(d);
  };
  dialog.onclose=()=>{token++;series=[];rows=[];cache.clear();deck.replaceChildren();};
  new ResizeObserver(()=>{if(dialog.open) rows.forEach(draw);}).observe(deck);
  window.WheelInspection={open,telemetry};
})();
