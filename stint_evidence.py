"""Native sample context for paired laps. Stints and odometer resets are distinct events."""
from __future__ import annotations

import json
import math

import numpy as np

from corner_map import key_for, map_for
from lap_comparison import confirmed_corners, measurement, partition, read_lap, segment_path
from recordings import open_recording

import tire_history
import thermal_inputs
from thermal_events import CHANGE_C, HOLD_S, LONG_HOLD_S
from thermal_validation import pair_check
from experiment import recording_id
from setup_evidence import snapshot
from tire_service import attach, setup_relation
from tire_history import WHEELS

CONTROLS = ('dcBrakeBias', 'dcABS', 'dcTractionControl')
TRAFFIC = ('CarDistAhead', 'CarDistBehind')
LIMITS = {'odometer_m': 1000, 'traffic_m': 30, 'bias_points': 0.1}


def _number(value):
    return float(value) if np.isfinite(value) else None


def _traffic(signal):
    # A large placeholder in solo logs is not evidence of a clear track.
    valid = np.isfinite(signal) & (signal >= 0) & (signal < 500000)
    return {'minimum_m': float(signal[valid].min()) if valid.any() else None,
            'known_samples': int(valid.sum()),
            'near_samples': int((valid & (signal < LIMITS['traffic_m'])).sum())}


def _setting(signal):
    first = _number(signal[0])
    return {'start': first, 'complete': bool(np.isfinite(signal).all()),
            'changed': bool(first is not None and np.any(np.isfinite(signal) & (signal != first)))}


def native_context(log, laps, segments=()):
    meters = [wheel + 'odometer' for wheel in WHEELS] + list(TRAFFIC)
    channels = ['SessionTime', 'SessionNum', 'Lap', 'LapDistPct', 'OnPitRoad', 'PlayerCarInPitStall',
                'PlayerTireCompound', *CONTROLS, *meters, *thermal_inputs.UNITS, *tire_history.channels(log.headers)]
    data = log.read_samples([k for k in channels if k in log.headers and log.headers[k]['count'] == 1
                             and (k != 'LapDistPct' or log.headers[k]['unit'] == '%')
                             and (k not in thermal_inputs.UNITS or log.headers[k]['unit'] == thermal_inputs.UNITS[k])
                             and (k not in meters or log.headers[k]['unit'] == 'm')])
    return summarize(data, laps, log.tick_rate, segments)


def summarize(data, laps, rate, segments=()):
    times = data['SessionTime']
    session = data.get('SessionNum')
    pit = data.get('OnPitRoad')
    stall = data.get('PlayerCarInPitStall')
    split = (np.diff(times) < 0) | (np.diff(times) > max(0.5, 3 / rate))
    if session is not None:
        split |= session[1:] != session[:-1]
    # Count only observed running periods. A pit exit after the recording starts in
    # the pits begins period one. Missing coverage breaks continuity.
    starts = None
    if pit is not None and np.isin(pit, [0, 1]).all():
        starts = np.flatnonzero((pit == 0) & np.r_[True, (pit[:-1] == 1) | split])
    resets, wheels = [], {}
    for wheel in WHEELS:
        key = wheel + 'odometer'
        if key not in data:
            continue
        x = data[key].astype(float)
        valid = np.isfinite(x) & (x >= 0)
        wheels[wheel] = np.where(valid, x, np.nan)
        for i in np.flatnonzero(valid[1:] & valid[:-1] & ~split & (x[1:] < x[:-1])) + 1:
            resets.append({'sample': int(i), 'time_s': _number(times[i]), 'wheel': wheel,
                           'before_m': float(x[i-1]), 'after_m': float(x[i]),
                           'in_stall': bool(stall[i]) if stall is not None and stall[i] in (0, 1) else None})
    stops = tire_history.service_stops(data, rate)
    breaks = np.flatnonzero(split | ~np.isfinite(np.diff(times)))+1
    rows = {}
    for lap in laps:
        lo, hi = lap.get('sample_start'), lap.get('sample_stop')
        if not isinstance(lo, int) or not isinstance(hi, int) or not 0 <= lo < hi <= len(times):
            raise ValueError('Missing lap sample range. Reanalyze the original recording.')
        segment = slice(lo, hi)
        continuous = not split[lo:hi-1].any() and np.isfinite(times[segment]).all()
        stint = None
        if starts is not None and continuous and not pit[segment].any():
            stint = int(starts.searchsorted(lo, side='right'))
        distances = {}
        for wheel, x in wheels.items():
            section = x[segment]
            if continuous and np.isfinite(section).all() and np.all(section[1:] >= section[:-1]):
                distances[wheel] = float(section[0])
        index = breaks.searchsorted(lo, side='right')
        since = breaks[index-1] if index else 0
        rows[str(lap['id'])] = {
            'sample_start': lo,
            'stop_indices': [i for i, s in enumerate(stops) if since <= s['sample_start']
                             and s['sample_stop'] <= lo],
            'stint': stint, 'samples': hi-lo, 'continuous': bool(continuous),
            'odometer_m': distances,
            'tire_readings': tire_history.lap_readings(data, lo, hi, rate, continuous),
            'traffic': {k: _traffic(data[k][segment]) for k in TRAFFIC if k in data},
            'settings': {k: _setting(data[k][segment]) for k in (*CONTROLS, 'PlayerTireCompound') if k in data}}
    histories = tire_history.wheel_histories(data, wheels, (r['sample_start'] for r in rows.values()),
                                             stops, rate, segments)
    for row in rows.values():
        row['wheel_history'] = histories[row['sample_start']]
        row['tire_installation'] = tire_history.installation(row['wheel_history'])
    return {'laps': rows, 'service_stops': stops, 'resets': sorted(resets, key=lambda event: event['sample']),
            'running_periods': None if starts is None else [int(i) for i in starts]}


def screen(a, b):
    """Explain why a fixed pair cannot pass each optional check."""
    rows = (a, b)
    reasons = {}
    if not all(r['continuous'] for r in rows):
        return dict.fromkeys(('tires', 'controls', 'traffic'), 'Time or session discontinuity')
    if not all(len(r['odometer_m']) == 4 for r in rows):
        reasons['tires'] = 'Missing wheel distance or reset during lap'
    elif any(abs(a['odometer_m'][w] - b['odometer_m'][w]) > LIMITS['odometer_m'] for w in WHEELS):
        reasons['tires'] = 'Wheel distance outside tolerance'
    for k in ('PlayerTireCompound', *CONTROLS):
        group = 'tires' if k == 'PlayerTireCompound' else 'controls'
        values = [r['settings'].get(k) for r in rows]
        if not all(v and v['complete'] and v['start'] >= 0 for v in values):
            reasons.setdefault(group, f'{k} unavailable')
        elif any(v['changed'] for v in values):
            reasons.setdefault(group, f'{k} changed during lap')
        elif abs(values[0]['start'] - values[1]['start']) > (LIMITS['bias_points'] if k == 'dcBrakeBias' else 0):
            reasons.setdefault(group, f'{k} differs')
    if any(t['near_samples'] for r in rows for t in r['traffic'].values()):
        reasons['traffic'] = 'Nearby car recorded'
    elif not all(r['traffic'].get(k, {}).get('known_samples') == r['samples'] for r in rows for k in TRAFFIC):
        reasons['traffic'] = 'Incomplete traffic coverage'
    return reasons


def screened_pairs(pairs, current, baseline):
    checks = []
    for p in pairs:
        a, b = current['laps'][str(p['current'])], baseline['laps'][str(p['baseline'])]
        reasons = screen(a, b)
        issue = tire_history.installation_check(a, b, reasons.get('tires'))
        if issue:
            reasons['installation'] = issue
        checks.append(reasons)
    return checks


def matched_segments(data, current, baseline, pairs):
    """One fixed map for all pairs. Never mix automatic zones from different laps."""
    if key_for(current) != key_for(baseline):
        raise ValueError('Exact track configurations differ.')
    path = segment_path(data, current)
    if path.exists():
        saved = json.loads(path.read_text(encoding='utf8'))
        if (str(saved.get('track_id')), saved.get('configuration')) != key_for(current):
            raise ValueError('Saved comparison map belongs to a different configuration.')
        zones, revision, source = saved['corners'], saved['revision'], 'Saved comparison map'
    else:
        a, b = (map_for(data, run) for run in (current, baseline))
        if a['status'] != 'validated' or b['status'] != 'validated':
            raise ValueError('No common confirmed map. Save segments in Lap Comparison to compare corners.')
        if a['profile'] != b['profile']:
            raise ValueError('Corner profile changed. Reopen the comparison.')
        zones = confirmed_corners(a['profile'])
        revision, source = a['profile']['revision'], 'Confirmed profile'
    if not zones:
        raise ValueError('Save at least one corner in Lap Comparison.')
    segments = partition(zones)

    def measure_run(run, lap_id):
        lap = read_lap(data, run, lap_id)
        if not math.isclose(lap['duration'], lap['lap']['duration'], abs_tol=.000051):
            raise ValueError('Lap duration changed. Reanalyze the recording.')
        if not np.isfinite(lap['samples']['Speed']).all():
            raise ValueError('Missing speed samples.')
        return [measurement(lap, s['ranges']) for s in segments]

    results = []
    for pair in pairs:
        try:
            values = {'baseline': measure_run(baseline, pair['baseline']),
                      'current': measure_run(current, pair['current'])}
            delta = sum(x['elapsed_s'] - y['elapsed_s'] for x, y in zip(values['current'], values['baseline']))
            if not math.isclose(delta, pair['delta_s'], abs_tol=.000101):
                raise ValueError('Segment times do not reconcile with the matched lap times.')
            results.append(values)
        except ValueError as exc:
            results.append({'error': str(exc)})
    return {'source': source, 'revision': revision, 'segments': segments, 'pairs': results}


def inspect_pairs(data, current, baseline, report):
    if not report['pairs']:
        raise ValueError('No matched laps to inspect.')
    result = {'limits': LIMITS, 'sustained_rule': {'change_c': CHANGE_C, 'sustained': HOLD_S,
                                                       'extended': LONG_HOLD_S}}
    try:
        result['corners'] = matched_segments(data, current, baseline, report['pairs'])
    except (ValueError, OSError, KeyError, TypeError) as exc:
        result['corners'] = {'error': str(exc)}
    segments = result['corners'].get('segments', ())
    events = []
    for side, run in [('current', current), ('baseline', baseline)]:
        log = open_recording(data, run)
        event = str((log.session.get('WeekendInfo') or {}).get('SubSessionID') or '').strip()
        events.append(int(event) if event.isdecimal() and int(event) > 0 else None)
        ids = {p[side] for p in report['pairs']}
        result[side] = native_context(log, [l for l in report[side]['laps'] if l['id'] in ids], segments)
        sha = recording_id(run)
        try:
            attach(result[side], sha, data / 'tire-service')
        except (ValueError, OSError) as exc:
            result[side]['service_log'] = dict(error=str(exc))
    result['thermal_setup'] = setup_relation(snapshot(baseline), snapshot(current))
    relation = 'unknown' if None in events else 'same' if events[0] == events[1] else 'different'
    for field in ('build', 'car_id'):
        value = current['metadata'].get(field)
        if not value or value != baseline['metadata'].get(field):
            relation = 'incompatible'
    result['thermal_sessions'] = [
        pair_check(result['baseline']['laps'][str(p['baseline'])]['wheel_history'],
                   result['current']['laps'][str(p['current'])]['wheel_history'], relation)
        for p in report['pairs']]
    for p, check in zip(report['pairs'], result['thermal_sessions']):
        for row in check['rows']:
            states = [result[k]['laps'][str(p[k])].get('documented_tires', {}).get(row['wheel'], {}).get('state')
                      for k in ('baseline', 'current')]
            row['service'] = 'unknown' if None in states else states[0] if states[0] == states[1] else 'different'
    result['checks'] = screened_pairs(report['pairs'], result['current'], result['baseline'])
    return result
