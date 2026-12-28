'use strict';

(() => {
const el = id => document.getElementById('spotter-' + id);
const put = (id, value) => { el(id).textContent = value ?? '—'; };
const positive = value => Number.isFinite(value) && value > 0;
const format = (value, digits, unit = '') => Number.isFinite(value) ? `${value.toFixed(digits)}${unit}` : '—';
const time = (value, precision = 0) => {
  if (!Number.isFinite(value) || value < 0) return '—';
  const ticks = precision ? Math.round(value * 1000) : Math.ceil(value);
  const divisor = precision ? 1000 : 1;
  const seconds = Math.floor(ticks / divisor);
  const mins = Math.floor(seconds / 60);
  const suffix = String(seconds % 60).padStart(2, '0') +
    (precision ? '.' + String(ticks % divisor).padStart(3, '0') : '');
  return mins >= 60 && !precision ? `${Math.floor(mins / 60)}:${String(mins % 60).padStart(2, '0')}:${suffix}` : `${mins}:${suffix}`;
};
const readNumber = id => el(id).value === '' ? null : Number(el(id).value);
const video = el('capture-video');
const preview = el('capture-preview');
const paint = preview.getContext('2d');
const cropCanvas = document.createElement('canvas');
const cropPaint = cropCanvas.getContext('2d');
const FUEL_INTERVAL = 5000;
const fuel = new SpotterFuel();
let snapshot = null;
let stream = null;
let captureEpoch = 0;
let reading = null;
let sharing = false;
let lastRequest = null;
let lastImage = '';
let crop = null;
let mark = null;
let start = null;
let lapRowsKey = '';
let active = false;
let planKey = '';

function trackedCar() {
  return fuel.car || snapshot?.cars?.find(car=>car.car_idx===snapshot.session.player_car_idx) || null;
}

function timingLive() {
  return fuel.timing(Date.now());
}

function canReadHud() {
  return active && !document.hidden && fuel.mode==='HUD' && !fuel.block(Date.now());
}

function renderMode() {
  const manual=fuel.mode==='Manual';
  el('mode-manual').checked=manual;
  el('mode-hud').checked=!manual;
  put('average-label',manual?'Entered burn':'Session average');
  el('manual-panel').hidden=!manual;
  el('hud-panel').hidden=manual;
}

function selectMode(mode) {
  if(fuel.mode===mode)return;
  stopSharing();
  fuel.select(mode);
  put('capture-status','Check the moving race clock in iRacing. Only the selected crop goes to local Windows OCR. Leaving Spotter stops capture.');
  put('manual-status','Manual readings stay separate from HUD capture.');
  renderMode();
  renderFuel();
}
el('mode-manual').onchange=()=>selectMode('Manual');
el('mode-hud').onchange=()=>selectMode('HUD');

function setPlanScope() {
  if(planKey===fuel.key)return;
  planKey=fuel.key;
  el('target-lap').value='';
  el('manual-form').reset();
  put('manual-status','Manual readings stay separate from HUD capture.');
  if(!planKey)return;
  try{
    const saved=JSON.parse(sessionStorage.getItem('stint.spotter.plan'));
    if(saved?.key===planKey)el('target-lap').value=saved.target;
    else sessionStorage.removeItem('stint.spotter.plan');
  }catch{ /* Storage is optional. */ }
}

function renderTiming() {
  const car = trackedCar();
  const session = snapshot?.session;
  const live = timingLive();
  put('timing-status',live?(fuel.car?'Live timing':'Player timing · camera unknown'):
    session?.spotter_replay?'Replay':session?.id?'Timing stale':'Waiting for iRacing');
  el('timing-status').className = live ? 'connected' : 'stale';
  document.getElementById('session-caption').textContent = session?.track ? `${session.track} · Spotter` : 'Spotter';
  document.getElementById('workspace-status').textContent = live ? 'Live iRacing timing' : snapshot?.message || 'Waiting for iRacing';
  if (!car) {
    put('driver', 'Waiting for a car');
    put('venue', session?.track || 'Spotter');
    put('car', '');
    for (const id of ['clock', 'position', 'lap', 'gap', 'last-lap', 'best-lap', 'track-status']) put(id, null);
    for (const id of ['incidents', 'leader-pace', 'pit-visits']) put(id, '');
    renderLaps(null);
    return;
  }
  const leader = snapshot.cars.find(entry => entry.position === 1);
  put('venue', [session.track, session.configuration, session.session_type].filter(Boolean).join(' / '));
  put('driver', `#${car.number} ${car.driver}`);
  put('car', [car.car_name || (car.car_idx === session.player_car_idx ? session.car : ''), car.class_name].filter(Boolean).join(' / '));
  put('clock', time(session.time_remaining_seconds));
  put('position', car.class_position ? `P${car.class_position}` : null);
  put('lap', car.lap_completed >= 0 && car.lap_completed !== null ? car.lap_completed + 1 : null);
  put('gap', car.position === 1 ? 'Leader' : car.gap_laps > 0 ? `+${car.gap_laps} lap${car.gap_laps === 1 ? '' : 's'}` : format(car.sdk_gap_seconds, 2, ' s'));
  put('last-lap', time(car.last_lap_seconds, 3));
  put('best-lap', time(car.best_lap_seconds, 3));
  put('track-status', car.on_pit_road ? 'Pit road' : session.finished ? 'Finished' : car.track_surface === 3 ? 'On track' : '—');
  const incidents = snapshot.player.PlayerCarTeamIncidentCount ?? snapshot.player.PlayerCarMyIncidentCount;
  put('incidents', car.car_idx === session.player_car_idx && Number.isFinite(incidents) ? `${incidents}x incidents` : '');
  put('leader-pace', positive(leader?.last_lap_seconds) ? `Leader #${leader.number} last lap ${time(leader.last_lap_seconds, 3)}` : '');
  const visit = snapshot.pits.filter(pit => pit.car_idx === car.car_idx && !pit.partial).at(-1);
  put('pit-visits', visit ? `Last pit-road visit ${format(visit.duration, 1, ' s')}` : '');
  renderLaps(car);
}

function renderLaps(car) {
  const history = car?.lap_history?.slice(-10).reverse() || [];
  if (car?.lap_completed > 0 && positive(car.last_lap_seconds)) {
    if (history[0]?.lap === car.lap_completed) history[0] = { lap: car.lap_completed, time: car.last_lap_seconds };
    else history.unshift({ lap: car.lap_completed, time: car.last_lap_seconds });
  }
  const key = JSON.stringify(history);
  if (key === lapRowsKey) return;
  lapRowsKey = key;
  const rows = history.map(lap => {
    const row = document.createElement('tr');
    row.insertCell().textContent = lap.lap;
    row.insertCell().textContent = time(lap.time, 3);
    return row;
  });
  if (!rows.length) {
    const row = document.createElement('tr');
    const cell = row.insertCell();
    cell.colSpan = 2;
    cell.textContent = 'Waiting for lap timing';
    rows.push(row);
  }
  el('recent-laps').replaceChildren(...rows);
}

function renderFuel() {
  const now=Date.now(), sample=fuel.sample;
  const state=fuel.view(now,readNumber('target-lap'),readNumber('reserve'));
  const capacity=sample?.capacity_litres ?? fuel.capacity;
  const meter=el('tank-meter');
  const hud=fuel.mode==='HUD';
  const phase=state.valid?'ready':!sample?'waiting':!fuel.confirmed&&state.age<18000?'checking':'stale';
  put('target',fuel.car?`#${fuel.car.number} · ${fuel.team?'Team car':'Camera car'} · ${fuel.car.driver}`:'Camera unconfirmed');
  put('remaining',format(sample?.remaining_litres,1));
  put('capacity',positive(capacity)?`/ ${format(capacity,1,' L')}`:'L');
  put('reading-label',sample?`${state.valid?'Read':'Last read'} at ${sample.progress.toFixed(2)} laps`:'Reading');
  put('burn-last',format(sample?.last_litres_per_lap,2,' L/lap'));
  put('burn-avg',format(sample?.session_litres_per_lap,2,' L/lap'));
  put('range',format(state.range,1));
  const age=ms=>`${Math.max(0,Math.floor(ms/1000))}s ago`;
  const stamp=sample?` · ${age(state.age)}`:'';
  put('fuel-source',`${fuel.mode} · ${phase}${stamp}`);
  el('fuel-source').dataset.low=String(phase==='stale');
  put('fuel-check',state.problem||(hud?'Fuel decreased with live lap progress. Check the reading against the HUD.':'Manual reading active. HUD capture is off.'));
  el('fuel-check').dataset.state=phase;
  el('remaining').dataset.stale=String(!state.valid);
  meter.hidden=!state.valid||!positive(capacity);
  if(!meter.hidden){meter.max=capacity;meter.value=sample.remaining_litres;}
  el('refresh-fuel').disabled=!stream||!crop||!!reading||!canReadHud();
  el('share').disabled=sharing||(!stream&&!canReadHud());
  el('submit-manual').disabled=hud||!!fuel.block(now);
  put('latest-pit',state.latest);
  put('pit-fuel',state.arrival<0?`${format(-state.arrival,1,' L')} short`:format(state.arrival,1,' L'));
  put('burn-target',format(state.targetBurn,2,' L/lap'));
  el('pit-fuel').dataset.low=String(!!state.low);
  put('projection-status',state.hint||'Projections paused until fuel and timing are confirmed.');
  put('capture-age',lastRequest==null?'':`Last attempt ${age(now-lastRequest)}${reading?' · reading…':''}`);
}

function receive(data) {
  const reset=fuel.receive(data,Date.now());
  snapshot=fuel.frame;
  if(reset){
    if(stream||sharing)stopSharing('Timing or target changed. Check the camera before sharing again.');
    el('manual-form').reset();
    put('manual-status','');
  }
  setPlanScope();
  if(active&&reset){renderTiming();renderFuel();}
}

async function refreshFuel() {
  if(reading||!stream||!crop||!canReadHud())return;
  lastRequest=Date.now();
  const ticket=fuel.ticket(lastRequest),epoch=captureEpoch;
  const controller=new AbortController();
  reading=controller;
  const timer=setTimeout(()=>controller.abort(),8500);
  renderFuel();
  try{
    const track=stream.getVideoTracks()[0];
    if(track.readyState!=='live'||track.muted||!video.videoWidth||video.readyState<2)
      throw new Error('Window frames are unavailable. Keep iRacing visible.');
    if(video.videoWidth!==crop.width||video.videoHeight!==crop.height){
      stopSharing('Window dimensions changed. Share the simulator again and select a new crop.');
      return;
    }
    const w=crop.w*video.videoWidth,h=crop.h*video.videoHeight;
    const scale=Math.min(960/w,480/h);
    cropCanvas.width=Math.round(w*scale);cropCanvas.height=Math.round(h*scale);
    cropPaint.drawImage(video,crop.x*video.videoWidth,crop.y*video.videoHeight,w,h,
                        0,0,cropCanvas.width,cropCanvas.height);
    const image=cropCanvas.toDataURL('image/png').split(',')[1];
    if(image===lastImage){
      put('capture-status','Identical crop. Reading age keeps increasing. Check the race clock.');
      return;
    }
    const response=await fetch('/api/spotter/fuel',{method:'POST',signal:controller.signal,
      headers:{'Content-Type':'application/json'},body:JSON.stringify({image})});
    const value=await response.json();
    if(epoch!==captureEpoch||!canReadHud()||!fuel.current(ticket,Date.now()))return;
    if(!response.ok)throw new Error(value.error||'Fuel recognition failed.');
    const accepted=fuel.hud(value,ticket,Date.now());
    lastImage=fuel.issue?'':image;
    put('capture-status',fuel.issue?'Check the crop or switch to Manual.':
      !accepted?'Fuel unchanged. A repeat reading does not reset the timer.':
      fuel.confirmed?'Reading the selected Fuel widget.':'Checking for a change in fuel and lap position.');
  }catch(error){
    if(epoch===captureEpoch&&fuel.current(ticket,Date.now())){
      lastImage='';
      fuel.reject(error.name==='AbortError'?'Fuel recognition timed out.':error.message);
      put('capture-status','Refresh the widget, adjust the crop or switch to Manual.');
    }
  }finally{
    clearTimeout(timer);
    if(reading===controller)reading=null;
    renderFuel();
  }
}

function drawPreview() {
  if (!video.videoWidth) return;
  preview.width = Math.min(video.videoWidth, 1120);
  preview.height = Math.round(preview.width * video.videoHeight / video.videoWidth);
  paint.drawImage(video, 0, 0, preview.width, preview.height);
  if (!mark) return;
  paint.lineWidth = 2;
  paint.strokeStyle = '#88d9e4';
  paint.strokeRect(mark.x * preview.width, mark.y * preview.height, mark.w * preview.width, mark.h * preview.height);
}

function clearCrop(){
  captureEpoch++;
  reading?.abort();
  reading=null;
  lastRequest=null;
  crop=null;
  lastImage='';
  cropCanvas.width=0;
  if(fuel.mode==='HUD')fuel.reset(fuel.issue);
}

function stopSharing(message='Fuel capture stopped.') {
  clearCrop();
  const tracks=stream?.getTracks()||[];
  stream=null;
  tracks.forEach(track=>track.stop());
  video.srcObject=null;
  preview.width=0;
  mark=null;
  start=null;
  el('capture-settings').hidden=true;
  put('share','Share iRacing window');
  put('capture-status',message);
  renderFuel();
}

el('share').onclick=async()=>{
  if(stream){stopSharing();return;}
  if(sharing||!canReadHud())return;
  if(!navigator.mediaDevices?.getDisplayMedia){
    put('capture-status','Window capture requires screen sharing on this localhost page.');
    return;
  }
  const epoch=++captureEpoch;
  sharing=true;
  renderFuel();
  try{
    const selected=await navigator.mediaDevices.getDisplayMedia({
      video:{displaySurface:'window',frameRate:{ideal:5,max:10}},
      audio:false,selfBrowserSurface:'exclude',surfaceSwitching:'exclude',monitorTypeSurfaces:'exclude'
    });
    if(epoch!==captureEpoch||!canReadHud()){
      selected.getTracks().forEach(track=>track.stop());
      return;
    }
    stream=selected;
    const track=stream.getVideoTracks()[0];
    if(track.getSettings().displaySurface!=='window'){
      stopSharing('Choose the iRacing simulator from the Window tab.');
      return;
    }
    const end=()=>{if(stream===selected)stopSharing('Sharing ended or frames unavailable. Share iRacing to resume.');};
    track.addEventListener('ended',end,{once:true});
    track.addEventListener('mute',end,{once:true});
    video.srcObject=stream;
    await video.play();
    if(epoch!==captureEpoch)return;
    mark=null;
    el('use-crop').disabled=true;
    el('capture-settings').hidden=false;
    el('capture-settings').open=true;
    drawPreview();
    put('share','Stop sharing');
    put('capture-status','Select the Fuel widget. Check that the simulator clock is advancing.');
  }catch(error){
    if(epoch===captureEpoch)stopSharing(error.name==='NotAllowedError'?'Window sharing was cancelled.':'Could not capture the window. Keep iRacing open and try again.');
  }finally{
    sharing=false;
    renderFuel();
  }
};

function pointer(event) {
  const bounds = preview.getBoundingClientRect();
  const clamp = n => Math.max(0, Math.min(1, n));
  return { x: clamp((event.clientX - bounds.left) / bounds.width), y: clamp((event.clientY - bounds.top) / bounds.height) };
}
preview.onpointerdown = event => {
  if (!stream || event.button !== 0) return;
  clearCrop();
  fuel.reset();
  renderFuel();
  start = pointer(event);
  mark = null;
  el('use-crop').disabled = true;
  preview.setPointerCapture(event.pointerId);
};
preview.onpointermove = event => {
  if (!start) return;
  const point = pointer(event);
  mark = { x: Math.min(start.x, point.x), y: Math.min(start.y, point.y),
    w: Math.abs(point.x - start.x), h: Math.abs(point.y - start.y) };
  drawPreview();
};
preview.onpointerup = preview.onpointercancel = () => {
  start = null;
  el('use-crop').disabled = !mark || mark.w * video.videoWidth < 40 || mark.h * video.videoHeight < 20;
};
el('preview-refresh').onclick = drawPreview;
el('use-crop').onclick=()=>{
  if(!mark||!stream||!canReadHud())return;
  clearCrop();
  fuel.reset();
  crop={...mark,width:video.videoWidth,height:video.videoHeight};
  el('capture-settings').open=false;
  put('capture-status','Reading selected fuel widget.');
  void refreshFuel();
};
el('refresh-fuel').onclick=refreshFuel;
el('manual-form').onsubmit=event=>{
  event.preventDefault();
  if(!active||document.hidden||fuel.mode!=='Manual')return;
  try{
    fuel.manual(readNumber('manual-fuel'),readNumber('manual-burn'),Date.now());
    put('manual-status','Reading active for this stint. Update within two minutes.');
  }catch(error){put('manual-status',error.message);}
  renderFuel();
};
el('target-lap').oninput=()=>{
  if(planKey)try{sessionStorage.setItem('stint.spotter.plan',JSON.stringify({key:planKey,target:el('target-lap').value}));}catch{}
  renderFuel();
};
el('reserve').oninput=renderFuel;

function interrupt(reason) {
  fuel.packetAt=-Infinity;
  fuel.reset(reason);
  if(stream||sharing)stopSharing(reason);
  if(active){renderTiming();renderFuel();}
}
addEventListener('live-snapshot',event=>receive(event.detail));
addEventListener('live-stream-error',()=>interrupt('Connection lost. Take a new reading when timing returns.'));
addEventListener('pagehide',()=>stopSharing());
document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&(stream||sharing))stopSharing('Capture stopped while the page was hidden.');
});
window.Spotter={
  activate(value){
    active=value;
    if(!active&&(stream||sharing))stopSharing('Capture stopped when you left Spotter.');
    if(active){renderMode();renderTiming();renderFuel();}
  }
};
const initialSnapshot=window.LivePitwall?.getSnapshot();
if(initialSnapshot)receive(initialSnapshot);
window.Spotter.activate(typeof worksheet!=='undefined'&&worksheet==='spotter');
setInterval(()=>{
  if(!active||document.hidden)return;
  if((stream||sharing)&&!canReadHud())stopSharing('Capture stopped. Confirm timing and camera before sharing again.');
  if(fuel.sample&&!timingLive())fuel.reset('Timing interrupted. Take a new reading.');
  renderTiming();
  renderFuel();
  if(el('auto-refresh').checked&&Date.now()-lastRequest>=FUEL_INTERVAL)void refreshFuel();
},400);

})();
