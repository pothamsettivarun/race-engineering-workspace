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
const FUEL_STALE = 18000;

let snapshot = null;
let packetAt = 0;
let observedKey = '';
let fuel = null;
let stream = null;
let captureEpoch = 0;
let reading = false;
let sharing = false;
let lastRequest = 0;
let crop = null;
let mark = null;
let start = null;
let lapRowsKey = '';
let hudMoving = false;
let lastHudAmount = null;
let active = false;

try {
  const saved = localStorage.getItem('stint.spotter.targetLap');
  if (saved) el('target-lap').value = saved;
} catch { /* Local storage is optional. */ }

function trackedCar() {
  if (!snapshot?.session) return null;
  const { camera_car_idx: camera, player_car_idx: player } = snapshot.session;
  return snapshot.cars.find(car => car.car_idx === camera) ||
    snapshot.cars.find(car => car.car_idx === player) || null;
}

function timingLive() {
  return snapshot?.status === 'connected' && Date.now() - packetAt < 2500 && !snapshot.session.spotter_replay;
}

function canReadHud() {
  const car = trackedCar();
  return timingLive() && car && car.car_idx === snapshot.session.player_car_idx;
}

function freshFuel() {
  if (!fuel || !timingLive() || fuel.key !== observedKey) return false;
  if (fuel.source === 'HUD' && (!stream || !hudMoving)) return false;
  return Date.now() - fuel.at <= (fuel.source === 'Manual' ? 120000 : FUEL_STALE);
}

function renderTiming() {
  const car = trackedCar();
  const session = snapshot?.session;
  const live = timingLive();
  put('timing-status', live ? 'Live timing' : session?.spotter_replay ? 'Replay' : session?.id ? 'Timing stale' : 'Waiting for iRacing');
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
  const capacity = fuel?.capacity_litres ?? snapshot?.session?.fuel_capacity_litres;
  const burn = fuel?.session_litres_per_lap ?? fuel?.last_litres_per_lap;
  const valid = freshFuel();
  const meter = el('tank-meter');
  put('remaining', format(fuel?.remaining_litres, 1));
  put('capacity', capacity ? `/ ${format(capacity, 1, ' L')}` : 'L');
  put('burn-last', format(fuel?.last_litres_per_lap, 2, ' L/lap'));
  put('burn-avg', format(fuel?.session_litres_per_lap, 2, ' L/lap'));
  put('range', fuel && positive(burn) ? format(fuel.remaining_litres / burn, 1) : null);
  const age = fuel ? Math.max(0, Math.floor((Date.now() - fuel.at) / 1000)) : null;
  const pending = fuel?.source === 'HUD' && stream && !hudMoving;
  put('fuel-source', fuel ? `${fuel.source}, ${age}s ago${pending ? ' (checking)' : valid ? '' : ' (stale)'}` : 'Waiting for a reading');
  el('fuel-source').dataset.low = String(!!fuel && !valid);
  meter.hidden = !fuel || !positive(capacity);
  if (!meter.hidden) { meter.max = capacity; meter.value = fuel.remaining_litres; }
  el('refresh-fuel').disabled = !stream || !crop || reading || !canReadHud();
  renderProjection(burn, valid);
}

function renderProjection(burn, valid) {
  const pitLap = readNumber('target-lap');
  const reserve = readNumber('reserve');
  const car = trackedCar();
  const usable = valid && positive(burn) && reserve !== null && reserve >= 0 &&
    Number.isFinite(fuel?.progress) && Number.isFinite(car?.progress);
  const latest = usable ? Math.floor(fuel.progress + fuel.remaining_litres / burn - reserve) : null;
  const hasStop = usable && Number.isInteger(pitLap) && pitLap > car.progress && pitLap > fuel.progress;
  const distance = hasStop ? pitLap - fuel.progress : null;
  const arrival = hasStop ? fuel.remaining_litres - distance * burn : null;
  put('latest-pit', latest !== null && latest > car.progress ? latest : null);
  put('pit-fuel', format(arrival, 1, ' L'));
  put('burn-target', hasStop ? format(fuel.remaining_litres / (distance + reserve), 2, ' L/lap') : null);
  el('pit-fuel').dataset.low = String(arrival !== null && arrival < reserve * burn);
  put('projection-status', !valid ? 'A fresh fuel reading and live timing are needed for projections.' :
    !positive(burn) ? 'Include the usage rows in the crop or enter the average burn manually.' :
    hasStop ? 'Projected from the fuel reading and the selected reserve.' :
    'Enter a future pit lap to see projected arrival fuel and the burn target.');
}

function receive(data) {
  snapshot = data;
  packetAt = Date.now();
  const car = trackedCar();
  const key = car ? `${snapshot.session.id}/${car.car_idx}` : '';
  if (key !== observedKey) {
    observedKey = key;
    fuel = null;
    hudMoving = false;
    lastHudAmount = null;
  }
}

function acceptFuel(value, source, at, progress) {
  if (source === 'HUD' && fuel?.source === 'HUD' && fuel.remaining_litres === value.remaining_litres &&
      fuel.session_litres_per_lap === value.session_litres_per_lap &&
      fuel.last_litres_per_lap === value.last_litres_per_lap) return;
  fuel = { ...value, key: observedKey, progress, at, source };
  renderFuel();
}

async function refreshFuel() {
  if (reading || !stream || !crop || !canReadHud()) return;
  lastRequest = Date.now();
  reading = true;
  renderFuel();
  const epoch = captureEpoch;
  const key = observedKey;
  const progress = trackedCar()?.progress;
  try {
    const track = stream.getVideoTracks()[0];
    if (track.muted || !video.videoWidth || video.readyState < 2) throw new Error('Window frames are unavailable. Keep iRacing open and refresh.');
    const width = crop.w * video.videoWidth;
    const height = crop.h * video.videoHeight;
    const scale = Math.min(960 / width, 480 / height);
    cropCanvas.width = Math.round(width * scale);
    cropCanvas.height = Math.round(height * scale);
    cropPaint.drawImage(video, crop.x * video.videoWidth, crop.y * video.videoHeight, width, height,
      0, 0, cropCanvas.width, cropCanvas.height);
    const image = cropCanvas.toDataURL('image/png').split(',')[1];
    const response = await fetch('/api/spotter/fuel', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ image })
    });
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || 'Fuel recognition failed.');
    if (epoch !== captureEpoch || key !== observedKey || !canReadHud()) return;
    const capacity = snapshot.session.fuel_capacity_litres;
    if (positive(capacity) && Math.abs(value.capacity_litres - capacity) > Math.max(1.5, capacity * 0.05)) {
      throw new Error('The tank size differs from the tracked car. Check the selected widget.');
    }
    if (lastHudAmount !== null && lastHudAmount !== value.remaining_litres) hudMoving = true;
    lastHudAmount = value.remaining_litres;
    acceptFuel(value, 'HUD', lastRequest, progress);
    put('capture-status', freshFuel() ? 'Reading fuel from the selected widget.' : hudMoving ?
      'The fuel reading is unchanged. Keep the iRacing window visible.' :
      'Waiting for the fuel number to change to confirm the window is live.');
  } catch (error) {
    if (epoch === captureEpoch) put('capture-status', error.message);
  } finally {
    reading = false;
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

function stopSharing(message = 'Fuel capture stopped.') {
  captureEpoch++;
  const tracks = stream?.getTracks() || [];
  stream = null;
  hudMoving = false;
  lastHudAmount = null;
  tracks.forEach(track => track.stop());
  video.srcObject = null;
  crop = null;
  mark = null;
  start = null;
  el('capture-settings').hidden = true;
  put('share', 'Share iRacing window');
  put('capture-status', message);
  renderFuel();
}

el('share').onclick = async () => {
  if (stream) { stopSharing(); return; }
  if (sharing) return;
  if (!navigator.mediaDevices?.getDisplayMedia) {
    put('capture-status', 'Window capture requires a browser with screen sharing on this localhost page.');
    return;
  }
  sharing = true;
  el('share').disabled = true;
  try {
    stream = await navigator.mediaDevices.getDisplayMedia({
      video: { displaySurface: 'window', frameRate: { ideal: 5, max: 10 } },
      audio: false, selfBrowserSurface: 'exclude', surfaceSwitching: 'exclude', monitorTypeSurfaces: 'exclude'
    });
    const track = stream.getVideoTracks()[0];
    const surface = track.getSettings().displaySurface;
    if (surface && surface !== 'window') { stopSharing('Choose the iRacing simulator from the Window tab.'); return; }
    track.addEventListener('ended', () => stopSharing('Window sharing ended. Share iRacing to resume.'), { once: true });
    video.srcObject = stream;
    await video.play();
    mark = null;
    el('use-crop').disabled = true;
    el('capture-settings').hidden = false;
    el('capture-settings').open = true;
    drawPreview();
    put('share', 'Stop sharing');
    put('capture-status', 'Select the Fuel widget in the preview.');
  } catch (error) {
    stopSharing(error.name === 'NotAllowedError' ? 'Window sharing was cancelled.' : 'Could not capture the window. Keep iRacing open and try again.');
  } finally {
    sharing = false;
    el('share').disabled = false;
  }
};

function pointer(event) {
  const bounds = preview.getBoundingClientRect();
  const clamp = n => Math.max(0, Math.min(1, n));
  return { x: clamp((event.clientX - bounds.left) / bounds.width), y: clamp((event.clientY - bounds.top) / bounds.height) };
}
preview.onpointerdown = event => {
  if (!stream || event.button !== 0) return;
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
el('use-crop').onclick = () => {
  captureEpoch++;
  hudMoving = false;
  lastHudAmount = null;
  crop = mark;
  el('capture-settings').open = false;
  put('capture-status', canReadHud() ? 'Reading selected fuel widget.' : 'Follow your team’s car in iRacing to read its fuel.');
  renderFuel();
  void refreshFuel();
};
el('refresh-fuel').onclick = refreshFuel;

el('manual-form').onsubmit = event => {
  event.preventDefault();
  const car = trackedCar();
  const remaining_litres = readNumber('manual-fuel');
  const session_litres_per_lap = readNumber('manual-burn');
  const capacity_litres = car?.car_idx === snapshot?.session.player_car_idx ? snapshot.session.fuel_capacity_litres : null;
  if (!timingLive() || !Number.isFinite(car?.progress)) { put('manual-status', 'Wait for live lap position.'); return; }
  if (capacity_litres && remaining_litres > capacity_litres) { put('manual-status', 'Fuel exceeds the tank capacity.'); return; }
  acceptFuel({ remaining_litres, session_litres_per_lap, capacity_litres }, 'Manual', Date.now(), car.progress);
  put('manual-status', 'Fuel reading updated.');
};
el('target-lap').oninput = () => {
  try { localStorage.setItem('stint.spotter.targetLap', el('target-lap').value); } catch { /* Optional preference. */ }
  renderFuel();
};
el('reserve').oninput = renderFuel;

addEventListener('live-snapshot', event => receive(event.detail));
addEventListener('live-stream-error', () => { packetAt = 0; });
addEventListener('pagehide', () => stopSharing());
window.Spotter = {
  activate(value) {
    active = value;
    if (active) { renderTiming(); renderFuel(); }
  }
};
const initialSnapshot = window.LivePitwall?.getSnapshot();
if (initialSnapshot) receive(initialSnapshot);
window.Spotter.activate(typeof worksheet !== 'undefined' && worksheet === 'spotter');
setInterval(() => {
  if (active) { renderTiming(); renderFuel(); }
  if (el('auto-refresh').checked && Date.now() - lastRequest >= FUEL_INTERVAL) void refreshFuel();
}, 400);
})();
