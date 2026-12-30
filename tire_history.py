"""Native, per-wheel lap readings. Never interpolate wear or carcass snapshots."""
import numpy as np

from thermal_events import HOLD_S, LONG_HOLD_S, Sustained
from thermal_windows import Windows
from thermal_inputs import Associations, PassIndex

WHEELS = ('LF', 'RF', 'LR', 'RR')
UNITS = {'pressure': 'kPa', 'tempL': 'C', 'tempM': 'C', 'tempR': 'C'}
HISTORY_S = 30.


def channels(headers):
    wanted = {w+k: unit for w in WHEELS for k, unit in UNITS.items()}
    wanted['PitSvFlags'] = 'irsdk_PitSvFlags'
    wanted.update({'dp'+w+'TireChange': '' for w in WHEELS})
    return [k for k, unit in wanted.items()
            if headers.get(k, {}).get('unit') == unit and headers[k]['count'] == 1]


def _tread(data, wheel, span):
    keys = [wheel+'temp'+side for side in 'LMR']
    if any(k not in data for k in keys):
        return None
    tread = np.array([data[k][span] for k in keys], dtype=float)
    if not np.isfinite(tread).all() or (tread <= -273.15).any() or (np.ptp(tread, axis=1) == 0).any():
        return None
    return tread


def _surface(data, wheel, span):
    tread = _tread(data, wheel, span)
    return None if tread is None else tread.mean(axis=0)


def _profile(tread, times, rate):
    """Average over elapsed time from first to last in-lap reading only."""
    dt = np.diff(times.astype(float))
    if not np.all((dt >= 0) & (dt <= 2.5/rate)) or dt.sum() <= 0:
        return {}
    def mean(signal):
        return float(np.sum(.5*(signal[1:]+signal[:-1])*dt)/dt.sum())
    left, middle, right = map(mean, tread)
    return dict(tread_c=[left, middle, right], edge_delta_c=left-right,
                center_delta_c=middle-.5*(left+right), spread_c=mean(np.ptp(tread, axis=0)))


def _selection(data, wheel, start):
    # The change requests can clear before the wheel odometers reset.
    sources = []
    if 'PitSvFlags' in data:
        flags = data['PitSvFlags'][start]
        if np.isfinite(flags) and 0 <= flags <= 0xffffffff and int(flags) == flags:
            sources.append(bool(int(flags) & (1 << WHEELS.index(wheel))))
    key = 'dp'+wheel+'TireChange'
    if key in data and data[key][start] in (0, 1):
        sources.append(bool(data[key][start]))
    if not sources:
        return 'Unknown'
    if len(set(sources)) > 1:
        return 'Conflict'
    return 'Yes' if sources[0] else 'No'


def _post_stop(data, end, rate):
    """Trace from stall departure to pit road exit and the next minute of running."""
    t = data['SessionTime']
    pit = data['OnPitRoad']
    session = data['SessionNum']
    stall = data['PlayerCarInPitStall']
    points = []
    exit_time = None
    for i in range(end, len(t)):
        if (not 0 <= t[i]-t[i-1] <= 2.5/rate or session[i] != session[end]
                or stall[i] != 0 or pit[i] not in (0, 1)):
            break
        if pit[i] == 1:
            if exit_time is not None:
                break
            continue
        if exit_time is None:
            exit_time = t[i]
        offset = 30*len(points)
        if t[i]-exit_time < offset-1e-7:
            continue
        surface = {}
        span = slice(end-1, i+1)
        for w in WHEELS:
            if w+'odometer' not in data:
                continue
            odo = data[w+'odometer'][span]
            if not np.isfinite(odo).all() or (odo < 0).any() or (odo[1:] < odo[:-1]).any():
                continue
            values = _surface(data, w, span)
            if values is not None:
                surface[w] = float(values[-1])
        points.append(dict(sample=i, offset_s=offset, elapsed_s=float(t[i]-exit_time), surface_c=surface))
        if len(points) == 3:
            break
    return points


def _service_wheel(data, wheel, start, end, rate):
    # Include the last approach sample so a reset on stall entry is observable.
    span = slice(start-1, end)
    surface = _surface(data, wheel, span)
    pressure = data.get(wheel+'pressure')
    if pressure is not None:
        pressure = pressure[span]
        if not np.isfinite(pressure).all() or (pressure <= 0).any() or np.ptp(pressure) == 0:
            pressure = None
    row = {'evidence': 'Unknown', 'requested': _selection(data, wheel, start)}
    for key, signal in [('surface_c', surface), ('pressure_kpa', pressure)]:
        if signal is not None:
            row[key] = [float(signal[0]), float(signal[-1])]
    odo = data.get(wheel+'odometer')
    if odo is None:
        return row
    odo = odo[span]
    if not np.isfinite(odo).all() or (odo < 0).any() or not odo[0]:
        return row
    drops = np.flatnonzero(odo[1:] < odo[:-1])+1
    if not len(drops):
        row['evidence'] = 'No reset'
    elif len(drops) == 1:
        i = int(drops[0])
        row.update(evidence='Distance drop', sample=start-1+i)
        if odo[i] == 0:
            row['evidence'] = 'Reset only'
            # The pressure channel may update one sample after the odometer.
            j = min(i+1, len(odo)-1) if rate >= 4 else i
            if (pressure is not None and surface is not None and
                    pressure[i-1]-pressure[j] >= 5 and surface[i-1]-surface[j] >= 5):
                row['evidence'] = 'Likely change'
    return row


def service_stops(data, rate):
    """Complete observed stall visits, with sample_stop the first sample outside."""
    if not all(k in data for k in ('PlayerCarInPitStall', 'OnPitRoad', 'SessionNum')):
        return []
    stall = data['PlayerCarInPitStall']
    times = data['SessionTime']
    edges = np.flatnonzero(np.diff(np.r_[False, stall == 1, False]))
    stops = []
    for start, end in edges.reshape(-1, 2).tolist():
        if start == 0 or end == len(stall) or stall[start-1] != 0 or stall[end] != 0:
            continue
        span = slice(start-1, end+1)
        dt = np.diff(times[span])
        session = data['SessionNum'][span]
        duration = float(times[end]-times[start])
        if (not np.all(data['OnPitRoad'][span] == 1) or not np.isfinite(session).all()
                or np.any(session != session[0]) or duration <= 0
                or not np.all((dt >= 0) & (dt <= 2.5/rate))):
            continue
        stops.append(dict(sample_start=start, sample_stop=end, duration_s=duration,
                          after_exit=_post_stop(data, end, rate),
                          wheels={w: _service_wheel(data, w, start, end, rate) for w in WHEELS}))
    return stops


class _ThermalTrace:
    """Accumulate an ordered off-pit surface history without retaining full traces."""

    def __init__(self):
        self.peak = -np.inf
        self.peak_at = None
        self.previous = None
        self.area = self.seconds = self.drop = 0.
        self.drop_from = self.trough_at = self.reheat_at = None
        self.trough = self.reheated = None

    def extend(self, times, indices, surface):
        # Only adjacent source samples contribute to the time integral. A pit
        # visit may separate two observations but never contributes a bridge.
        dt = np.diff(times[indices].astype(float))
        dt[np.diff(indices) != 1] = 0.
        self.area += float((.5*(surface[1:]+surface[:-1])*dt).sum())
        self.seconds += float(dt.sum())
        if self.previous is not None and self.previous[0]+1 == indices[0]:
            dt0 = float(times[indices[0]]-times[self.previous[0]])
            self.area += .5*(self.previous[1]+surface[0])*dt0
            self.seconds += dt0
        self.previous = int(indices[-1]), float(surface[-1])

        # Maximum drawdown needs a peak BEFORE the trough. Retain the earliest
        # equal maximum and trough so chunk boundaries cannot move the event.
        drops = np.maximum(self.peak, np.maximum.accumulate(surface))-surface
        bottom = int(np.argmax(drops))
        start = 0
        if drops[bottom] > self.drop:
            top = int(np.argmax(surface[:bottom+1]))
            self.drop_from = int(indices[top]) if surface[top] > self.peak else self.peak_at
            self.drop = float(drops[bottom])
            self.trough_at, self.trough = int(indices[bottom]), float(surface[bottom])
            self.reheated = self.reheat_at = None
            start = bottom+1
        if self.trough_at is not None and start < len(surface):
            j = start+int(np.argmax(surface[start:]))
            if self.reheated is None or surface[j] > self.reheated:
                self.reheated, self.reheat_at = float(surface[j]), int(indices[j])
        top = int(np.argmax(surface))
        if surface[top] > self.peak:
            self.peak, self.peak_at = float(surface[top]), int(indices[top])

    def snapshot(self, times, lo):
        return dict(mean_c=float(self.area/self.seconds) if self.seconds > 0 else None,
                    observed_s=self.seconds, peak_c=self.peak, peak_sample=self.peak_at,
                    peak_age_s=float(times[lo]-times[self.peak_at]), drop_c=self.drop,
                    drop_start=self.drop_from, drop_end=self.trough_at, trough_c=self.trough,
                    reheat_c=None if self.reheated is None else self.reheated-self.trough,
                    reheat_sample=self.reheat_at)


def _history_peaks(data, wheel, histories, rate, passes):
    """Scan prior off-pit samples once per wheel. Ignore the selected lap itself."""
    keys = [wheel+'temp'+side for side in 'LMR']
    if not all(k in data for k in keys):
        return
    times = data['SessionTime']
    origin = None
    for lo in sorted(histories):
        row = histories[lo].get(wheel)
        if not row:
            continue
        if row['sample'] != origin:
            origin = cursor = row['sample']
            low, high = np.full(3, np.inf), np.full(3, -np.inf)
            trace = _ThermalTrace()
            exposure = ThermalExposure(data, origin, rate)
            short, long = (TrackCounts(data, keys, passes, origin, hold) for hold in (HOLD_S, LONG_HOLD_S))
            events = Sustained(rate, on_transition=short.transition)
            extended = Sustained(rate, hold_s=LONG_HOLD_S, on_transition=long.transition)
        indices = np.flatnonzero(data['OnPitRoad'][cursor:lo] == 0)+cursor
        cursor = lo
        if indices.size:
            tread = np.array([data[k][indices] for k in keys], dtype=float)
            low = np.minimum(low, tread.min(axis=1))
            high = np.maximum(high, tread.max(axis=1))
            if np.all((low > -273.15) & np.isfinite(high)):
                surface = tread.mean(axis=0)
                exposure.extend(indices)
                trace.extend(times, indices, surface)
                events.extend(times, indices, surface)
                extended.extend(times, indices, surface)
        if np.all((low > -273.15) & np.isfinite(high) & (high > low)):
            row['peak_c'] = trace.peak
            row['thermal'] = trace.snapshot(times, lo)
            for key, detector, counts in (('sustained', events, short), ('extended', extended, long)):
                report = detector.snapshot()
                if report and report['latest']:
                    counts.locate(report['latest'])
                    report['timing'] = counts.timing(detector.low is None or bool(data['OnPitRoad'][lo-1]))
                    report['driver'] = {phase: group.summary() for phase, group in counts.associations.items()}
                    if windows := counts.windows.summary():
                        report['windows'] = windows
                    report['by_position'] = {k: v.copy() for k, v in counts.bins.items()}
                if report:
                    report['exposure'] = exposure.snapshot(counts.bins)
                row[key] = report


class ThermalExposure:
    """Elapsed off-pit observation time in the same bands as confirmation samples."""

    def __init__(self, data, origin, rate):
        self.data = data
        self.origin = origin
        self.max_gap = 1.5/rate
        self.seconds = np.zeros(11)

    def extend(self, indices):
        # Right endpoints are exactly the new off-pit samples before lap start.
        # The previous endpoint may belong to a preceding chunk.
        end = indices[indices > self.origin]
        time = self.data['SessionTime']
        dt = time[end]-time[end-1]
        keep = (self.data['OnPitRoad'][end-1] == 0) & (dt > 0) & (dt <= self.max_gap)
        end = end[keep]
        bins = np.full(len(end), 10)
        if 'Lap' in self.data and 'LapDistPct' in self.data:
            lap = self.data['Lap'][end]
            f = self.data['LapDistPct'][end].astype(float)
            valid = (lap > 0) & np.isfinite(lap) & (np.floor(lap) == lap) & (f >= 0) & (f <= 1)
            bins[valid] = ((100*f[valid] % 100)//10).astype(int)
        np.add.at(self.seconds, bins, dt[keep])

    def snapshot(self, bins):
        seconds = self.seconds.tolist()
        total = sum(seconds)
        result = dict(seconds=total, by_position_s=seconds)
        for phase, counts in bins.items():
            result[phase+'_per_min'] = 60*sum(counts)/total if total else None
            result[phase+'_by_position_per_min'] = [
                60*n/t if t else None for n, t in zip(counts, seconds)]
        return result


class TrackCounts:
    """Count confirmation samples once, even with multiple events between snapshots."""

    # Retrospective departure marker. It never triggers an event by itself.
    departure_c = 2.

    def __init__(self, data, keys, passes, origin, hold):
        self.windows = Windows(passes, keys, origin, hold)
        self.associations = {phase: Associations(passes, keys, origin) for phase in ('drops', 'rises')}
        self.times = data['SessionTime']
        self.temperatures = [data[k] for k in keys]
        self.latest = {}
        self.onsets = {'drops': [0]*11, 'rises': [0]*11}
        self.series = dict(drop_delay_s=[], reheat_delay_s=[], confirmation_gap_s=[], restored_pct=[])
        self.laps = data.get('Lap')
        self.fraction = data.get('LapDistPct')
        # Ten equal lap-distance bins followed by unlocated events.
        self.bins = {'drops': [0]*11, 'rises': [0]*11}

    def point(self, i):
        if self.laps is None or self.fraction is None:
            return None
        lap, f = float(self.laps[i]), float(self.fraction[i])
        if lap.is_integer() and lap > 0 and 0 <= f <= 1:
            return dict(lap=int(lap), pct=100*f)
        return None

    def band(self, sample):
        point = self.point(sample)
        return int((point['pct'] % 100)//10) if point else 10

    def transition(self, phase, source, target):
        """Backtrack only within the sequence that produced this confirmation."""
        direction = -1 if phase == 'drops' else 1
        reference, _, start = source
        _, threshold, confirmed = target
        # Start at the last sample still short of the departure margin.
        # The source endpoint is guaranteed to be on the original side.
        tread = np.array([t[start:threshold] for t in self.temperatures], dtype=float)
        prior = np.flatnonzero(direction*(tread.mean(axis=0)-reference) < self.departure_c)
        onset = start+int(prior[-1])+1
        self.associations[phase].observe(onset, confirmed)
        self.windows.observe(phase, onset, confirmed)
        self.bins[phase][self.band(confirmed)] += 1
        self.onsets[phase][self.band(onset)] += 1
        delay = float(self.times[confirmed]-self.times[onset])
        if phase == 'drops':
            self.latest = {}
            self.high_c = reference
            self.series['drop_delay_s'].append(delay)
        else:
            self.series['reheat_delay_s'].append(delay)
            self.series['confirmation_gap_s'].append(float(self.times[confirmed]-self.times[self.latest['drops']['confirmed']]))
            self.series['restored_pct'].append(100*(target[0]-reference)/(self.high_c-reference))
        self.latest[phase] = dict(onset=onset, threshold=threshold, confirmed=confirmed,
                                  onset_position=self.point(onset), threshold_position=self.point(threshold),
                                  confirmed_position=self.point(confirmed),
                                  onset_to_threshold_s=float(self.times[threshold]-self.times[onset]),
                                  onset_to_confirm_s=delay)

    def timing(self, interrupted):
        drop, rise = self.latest['drops'], self.latest.get('rises')
        return dict(departure_c=self.departure_c, drop=drop, reheat=rise,
                    status='reheated' if rise else 'interrupted' if interrupted else 'open',
                    confirmation_gap_s=self.series['confirmation_gap_s'][-1] if rise else None,
                    restored_pct=self.series['restored_pct'][-1] if rise else None,
                    medians={key: float(np.median(values)) if values else None for key, values in self.series.items()},
                    onset_by_position={k: v.copy() for k, v in self.onsets.items()})

    def locate(self, event):
        positions = {'confirmed': self.point(event['confirmed_at'])}
        for phase in ('high', 'low', 'rise'):
            span = event[phase+'_samples']
            if span:
                positions[phase] = [self.point(i) for i in span]
        event['track'] = positions


def wheel_histories(data, wheels, starts, stops, rate, segments=()):
    """Evidence available at lap start, without claiming a tire's identity or total age."""
    histories = {lo: {} for lo in starts}
    if not histories or not wheels or 'SessionNum' not in data or 'OnPitRoad' not in data:
        return histories
    t, session, pit = (data[k] for k in ('SessionTime', 'SessionNum', 'OnPitRoad'))
    valid = np.isfinite(t) & np.isfinite(session) & np.isin(pit, [0, 1])
    dt = np.diff(t)
    linked = (valid[:-1] & valid[1:] & (session[1:] == session[:-1])
              & (dt >= 0) & (dt <= 2.5/rate))
    outside = linked & (pit[:-1] == 0) & (pit[1:] == 0)
    clock = np.r_[0., np.cumsum(np.where(outside, dt, 0.))]
    passes = PassIndex(data, rate, segments)
    for wheel, odo in wheels.items():
        good = valid & np.isfinite(odo) & (odo >= 0)
        continuous = linked & good[:-1] & good[1:]
        breaks = np.r_[0, np.flatnonzero(~continuous | (odo[1:] < odo[:-1]))+1]
        changes = {s['wheels'][wheel]['sample']: (i+1, s['sample_stop'])
                   for i, s in enumerate(stops) if s['wheels'][wheel]['evidence'] == 'Likely change'}
        for lo in histories:
            if not good[lo]:
                continue
            first = int(breaks[breaks.searchsorted(lo, side='right')-1])
            origin = 'Log start'
            if first:
                if not continuous[first-1]:
                    origin = 'After break'
                elif first in changes and changes[first][1] <= lo:
                    origin = f'Stop {changes[first][0]}'
                else:
                    origin = 'Reset' if odo[first] == 0 else 'Distance drop'
            histories[lo][wheel] = dict(origin=origin, sample=first,
                                         distance_m=float(odo[lo]-odo[first]),
                                         outside_pit_s=float(clock[lo]-clock[first]))
        _history_peaks(data, wheel, histories, rate, passes)
    return histories


def installation(history):
    """Group the current wheels by their last observed service in this recording.

    Groups retain their local stop numbers in chronological order. Wheels
    present at recording start have no known fitting event.
    """
    origins = [history.get(w, {}).get('origin', 'Unknown') for w in WHEELS]
    unknown = [w for w, origin in zip(WHEELS, origins)
               if origin != 'Log start' and not origin.startswith('Stop ')]
    stops = sorted({int(o[5:]) for o in origins if o.startswith('Stop ')})
    groups = []
    for n in stops:
        groups.append(dict(stop=n, wheels=[w for w, o in zip(WHEELS, origins) if o == f'Stop {n}']))
    initial = [w for w, o in zip(WHEELS, origins) if o == 'Log start']
    if unknown:
        status = 'Unresolved'
    elif not groups:
        status = 'Log start only'
    elif initial:
        status = 'Partial change'
    elif len(groups) == 1:
        status = 'Four together'
    else:
        status = 'Split changes'
    return dict(status=status, groups=groups, initial=initial, unresolved=unknown)


def installation_check(a, b, tire_issue):
    """Compare service patterns across runs without equating local stop numbers."""
    sets = a['tire_installation'], b['tire_installation']
    if any(s['unresolved'] for s in sets):
        return 'Missing or interrupted wheel history'
    if not any(s['groups'] for s in sets):
        return 'No tire change observed in either run'
    if not all(s['groups'] for s in sets):
        return 'Tire change observed in only one run'
    def pattern(s):
        return [g['wheels'] for g in s['groups']]
    if pattern(sets[0]) != pattern(sets[1]):
        return 'Different wheels or change order'
    if tire_issue:
        return 'Compound or wheel distance check failed'
    return None


def _prior(data, wheel, lo, rate):
    """Time-weight the half-open history, clipping its first interval to the exact horizon."""
    if not all(k in data for k in ('OnPitRoad', 'SessionNum', wheel+'odometer')):
        return None
    t = data['SessionTime']
    boundary = t[lo]-HISTORY_S
    start = lo
    while start > 0 and t[start] > boundary:
        dt = t[start]-t[start-1]
        if not 0 < dt <= 1.5/rate:
            return None
        start -= 1
    if t[start] > boundary or start == lo:
        return None
    span = slice(start, lo+1)
    if np.any(data['OnPitRoad'][span] != 0) or np.any(data['SessionNum'][span] != data['SessionNum'][lo]):
        return None
    odo = data[wheel+'odometer'][span]
    if not np.isfinite(odo).all() or (odo < 0).any() or (np.diff(odo) < 0).any():
        return None
    temps = _surface(data, wheel, slice(start, lo))
    if temps is None:
        return None
    dt = np.diff(t[span]).astype(float)
    dt[0] = t[start+1]-boundary
    return float(temps @ dt/HISTORY_S)


def lap_readings(data, lo, hi, rate, continuous):
    if not continuous:
        return {}
    readings = {}
    for w in WHEELS:
        pressure = data.get(w+'pressure')
        row = {}
        if pressure is not None:
            p = pressure[lo:hi]
            if np.isfinite(p).all() and (p > 0).all() and np.ptp(p) > 0:
                row['pressure_kpa'] = [float(p[0]), float(p[-1])]
        tread = _tread(data, w, slice(lo, hi))
        if tread is not None:
            surface = tread.mean(axis=0)
            row.update(_profile(tread, data['SessionTime'][lo:hi], rate))
            row['surface_c'] = [float(surface[0]), float(surface[-1])]
            row['peak_c'] = float(surface.max())
            row['prior_c'] = _prior(data, w, lo, rate)
        if row:
            readings[w] = row
    return readings
