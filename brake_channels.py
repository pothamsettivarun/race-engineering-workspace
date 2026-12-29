"""Measured brake channel diagnostics. No measured output is a virtual driver control."""
from statistics import median

import numpy as np

from maneuver_replay import gravity_component, paired_errors

WHEELS = ('LF', 'RF', 'LR', 'RR')
REQUIRED = {**{p+'brakeLinePress': 'bar' for p in WHEELS}, **{p+'speed': 'm/s' for p in WHEELS},
            'BrakeRaw': '%', 'ThrottleRaw': '%', 'BrakeABScutPct': '%', 'BrakeABSactive': '',
            'LapDistPct': '%', 'Speed': 'm/s', 'Brake': '%', 'Throttle': '%'}
PRESSURE_SCALE_BAR = 200.
RELEASE_DROP = .05
RELEASE_HOLD_S = .1
ZONE_WIDTH_PCT = 2.


def rolling_coverage(data, laps, sample_interval_s):
    """Identify potential reference windows, never infer free rolling from steady speed."""
    if not np.isfinite(sample_interval_s) or sample_interval_s <= 0:
        raise ValueError('Invalid sampling interval.')
    result = {'min_speed_m_s': 30., 'max_lateral_m_s2': 1.8, 'pedal_threshold': .01,
              'min_duration_s': .5, 'sample_interval_s': sample_interval_s}
    groups = {'coast': [], 'powered': []}
    for lap in laps:
        start, stop = lap['sample_start'], lap['sample_stop']
        s = slice(start, stop)
        t, gear = data['SessionTime'][s], data['Gear'][s]
        speed = data['Speed'][s]
        ok = (np.isfinite(t) & np.isfinite(speed) & (speed >= result['min_speed_m_s'])
              & (abs(data['LatAccel'][s]) <= result['max_lateral_m_s2'])
              & (gear > 0) & (gear <= 12) & (data['BrakeABSactive'][s] == 0))
        for wheel in WHEELS:
            values = data[wheel+'speed'][s]
            ok &= np.isfinite(values) & (values > 0)
        for name in ('Throttle', 'ThrottleRaw', 'Brake', 'BrakeRaw'):
            values = data[name][s]
            ok &= (values >= -1e-5) & (values <= 1.00001)
        for name in ('Brake', 'BrakeRaw'):
            ok &= data[name][s] <= result['pedal_threshold']
        throttle, raw = data['Throttle'][s], data['ThrottleRaw'][s]
        masks = {'coast': (throttle <= result['pedal_threshold']) & (raw <= result['pedal_threshold']),
                 'powered': (throttle >= .95) & (raw >= .95)}
        for key, mask in masks.items():
            indices = np.flatnonzero(ok & mask)
            dt = np.diff(t[indices])
            cuts = np.flatnonzero((np.diff(indices) != 1) | (np.diff(gear[indices]) != 0) |
                                  (dt <= 0) | (dt > 1.5*sample_interval_s)) + 1
            for block in np.split(indices, cuts):
                if len(block) < 2:
                    continue
                duration = float(t[block[-1]]-t[block[0]])
                if duration < result['min_duration_s']-1e-7:
                    continue
                v = speed[block]
                deficits = {p: float(np.median(1-data[p+'speed'][s][block]/v)) for p in WHEELS}
                groups[key].append({'lap_id': lap['id'], 'gear': int(gear[block[0]]),
                                    'start': int(start+block[0]), 'stop': int(start+block[-1]+1),
                                    'duration_s': duration, 'speed_range_m_s': [float(v.min()), float(v.max())],
                                    'median_wheel_speed_deficit_fraction': deficits})
    for name, windows in groups.items():
        result[name] = {'windows': windows, 'count': len(windows),
                        'at_least_one_second': sum(w['duration_s'] >= 1.-1e-7 for w in windows)}
    return result


def release_index(t, pedal):
    """First sustained drop from peak. Used after replay only, never as a predictive input."""
    peak = int(np.argmax(pedal))
    threshold = pedal[peak] - RELEASE_DROP
    for i in range(peak+1, len(t)):
        if pedal[i] > threshold:
            continue
        j = np.searchsorted(t, t[i]+RELEASE_HOLD_S-1e-8)
        if j < len(t) and np.all(pedal[i:j+1] <= threshold):
            return i
    return None


def inspect(row):
    w, t = row['window'], row['t']
    a = {k: row['samples'][k][w['start']:w['stop']].astype(float) for k in REQUIRED}
    if any(len(v) != len(t) or not np.isfinite(v).all() for v in a.values()):
        raise ValueError('Missing or nonfinite channel samples.')
    for key in ('BrakeRaw', 'ThrottleRaw', 'Brake', 'Throttle', 'BrakeABScutPct', 'LapDistPct'):
        if np.any((a[key] < -1e-5) | (a[key] > 1.00001)):
            raise ValueError(f'{key} outside [0,1] in braking window.')
    if not np.isin(a['BrakeABSactive'], [0, 1]).all() or np.any(a['Speed'] <= 0):
        raise ValueError('Unsupported ABS flag or nonpositive speed.')
    pressures = np.array([a[k+'brakeLinePress'] for k in WHEELS])
    if np.any((pressures < 0) | (pressures > PRESSURE_SCALE_BAR)):
        raise ValueError('Line pressure outside supported range.')
    pressure = pressures.mean(axis=0) / PRESSURE_SCALE_BAR
    # This is a hypothesis about the logged factor, not a reconstructed ABS controller.
    factor = np.clip(a['BrakeABScutPct'], 0., 1.)
    pedal = np.clip(a['Brake'], 0., 1.)
    gear = row['samples']['Gear'][w['start']:w['stop']]
    throttle, raw = a['Throttle'] > .01, a['ThrottleRaw'] > .01
    release = release_index(t, pedal)
    active = a['BrakeABSactive'] == 1
    wheel = {p: float(np.median(1-a[p+'speed']/a['Speed'])) for p in WHEELS}
    info = {'start_pct': float(a['LapDistPct'][0]*100), 'samples': len(t),
            'release_s': float(t[release]) if release is not None else None,
            'raw_overlap_samples': int(raw.sum()), 'reported_overlap_samples': int(throttle.sum()),
            'reported_only_samples': int((throttle & ~raw).sum()),
            'raw_in_gear_samples': int((raw & (gear > 0)).sum()),
            'reported_only_in_gear_samples': int((throttle & ~raw & (gear > 0)).sum()),
            'max_pedal_difference': float(np.max(abs(a['BrakeRaw']-pedal))),
            'max_side_difference_bar': float(np.max(abs(pressures[::2]-pressures[1::2]))),
            'median_wheel_speed_deficit_fraction': wheel,
            'abs_samples': int(active.sum()), 'factor_while_active': float(np.median(factor[active])) if active.any() else None,
            'factor_while_inactive': float(np.median(factor[~active])) if (~active).any() else None}
    return {'info': info, 'release': release, 'inputs': {
        'pedal': pedal[:-1], 'line': pressure[:-1],
        'pedal_factor': (pedal*factor)[:-1], 'line_factor': (pressure*factor)[:-1]}}


def prepare_channels(rows, rejected):
    accepted = []
    for row in rows:
        try:
            evidence = inspect(row)
        except ValueError as error:
            rejected.append({**row['window'], 'reason': str(error)})
        else:
            accepted.append({**row, 'channels': evidence})
    return accepted


def lagged_pedal(row, lag):
    h = row['offset'] - lag
    if h < 0:
        raise ValueError('Insufficient history to align pressure.')
    return np.clip(row['pedal'][h:h+len(row['t'])], 0., 1.)


def measured_lines(row):
    w = row['window']
    return np.stack([row['samples'][p+'brakeLinePress'][w['start']:w['stop']] for p in WHEELS], axis=1)


def fit_alignment(rows):
    """Select one shared sample delay against pressure alone, never against evaluation speed."""
    if len(rows) < 3:
        raise ValueError('At least three complete channel windows are required.')
    candidates = []
    y = np.concatenate([measured_lines(row) for row in rows]).astype(float)
    weights = np.concatenate([np.full(len(row['t']), 1/len(row['t'])) for row in rows])
    for lag in range(4):
        x = np.concatenate([lagged_pedal(row, lag) for row in rows]).astype(float)
        norm = (weights*x) @ x
        if norm <= 0:
            continue
        gains = ((weights*x) @ y)/norm
        residual = y - x[:, None]*gains
        rmse = np.sqrt(np.average(residual**2, axis=0, weights=weights))
        candidates.append({'lag_ticks': lag, 'bar_per_unit': dict(zip(WHEELS, gains.tolist())),
                           'rmse_bar': dict(zip(WHEELS, rmse.tolist())),
                           'combined_rmse_bar': float(np.sqrt(np.mean(rmse**2)))})
    if not candidates:
        raise ValueError('No pressure alignment possible.')
    best = min(candidates, key=lambda c: c['combined_rmse_bar'])
    return {'selected': best, 'grid': candidates,
            'sample_interval_s': float(median(float(np.median(np.diff(r['clock']))) for r in rows))}


def apply_alignment(rows, alignment):
    model = alignment['selected']
    gains = np.array([model['bar_per_unit'][p] for p in WHEELS])
    for row in rows:
        if not np.isclose(np.median(np.diff(row['clock'])), alignment['sample_interval_s'], rtol=.01):
            raise ValueError('Pressure alignment requires matching sample rates.')
        signal = lagged_pedal(row, model['lag_ticks'])
        row['channels']['inputs']['aligned_pedal'] = signal[:-1]
        # Recorded pressures only score the frozen alignment, never correct its input.
        err = signal[:, None]*gains - measured_lines(row)
        row['channels']['info']['alignment_rmse_bar'] = dict(zip(WHEELS, np.sqrt(np.mean(err**2, axis=0)).tolist()))


def fit_channels(rows, vehicle, profile):
    """One gain per hypothesis. Weight each maneuver equally, time-weight within it."""
    if len(rows) < 3:
        raise ValueError('At least three complete channel windows are required.')
    targets, terms = [], {key: [] for key in rows[0]['channels']['inputs']}
    for row in rows:
        dt = np.diff(row['t'])
        weight = np.sqrt(dt/dt.sum())
        v, w = row['speed'], row['window']
        resistance = vehicle['roll_m_s2'] + vehicle['drag_per_m']*v[:-1]**2
        if profile is not None:
            pos = profile.locate(row['samples']['LapDistPct'][w['start']:w['stop']-1])
            resistance += gravity_component(profile.at(pos))
        targets.append(weight*(v[0]-v[1:]-np.cumsum(resistance*dt)))
        for key, signal in row['channels']['inputs'].items():
            terms[key].append(weight*np.cumsum(signal*dt))
    y = np.concatenate(targets)
    models = {}
    for key, parts in terms.items():
        x = np.concatenate(parts)
        if x @ x <= 0 or x @ y <= 0:
            raise ValueError(f'No positive fit for {key}.')
        gain = float((x @ y)/(x @ x))
        models[key] = {'channel_input': key, 'brake_m_s2': gain,
                       'measured_output_required': key not in ('pedal', 'aligned_pedal'),
                       'fit_rmse_m_s': float(np.linalg.norm(gain*x-y)/np.sqrt(len(rows)))}
    return models


def report_windows(rows):
    return [{**r['window'], **r['channels']['info']} for r in rows]


def training_zones(rows):
    """Group start positions by a bounded span. Fit boundaries on training windows only."""
    groups = []
    for pos in sorted(row['channels']['info']['start_pct'] for row in rows):
        if not groups or pos - groups[-1][0] > ZONE_WIDTH_PCT:
            groups.append([])
        groups[-1].append(pos)
    return [median(g) for g in groups]


def overlap_support(rows, centers):
    """Check for both raw overlap states within a zone before interpreting grouped errors."""
    support = {}
    for row in rows:
        info = row['channels']['info']
        pos = info['start_pct']
        delta, index = min((abs(pos-c), i) for i, c in enumerate(centers))
        zone = f'zone_{index+1}' if delta <= ZONE_WIDTH_PCT else 'unassigned'
        info['zone'] = zone
        group = support.setdefault(zone, {'raw_in_gear': 0, 'no_raw_in_gear': 0})
        group['raw_in_gear' if info['raw_in_gear_samples'] else 'no_raw_in_gear'] += 1
    for zone, group in support.items():
        group['minority_count'] = None if zone == 'unassigned' else min(group.values())
    return support


def compare_channels(cases, rows):
    for key, case in cases.items():
        windows = case['windows']
        if key != 'pedal':
            case['vs_pedal'] = paired_errors(cases['pedal']['windows'], windows,
                                              names=('pedal', 'candidate'), include_trace=True)
        if key in ('line', 'line_factor'):
            case['vs_aligned_pedal'] = paired_errors(cases['aligned_pedal']['windows'], windows,
                                                      names=('aligned_pedal', 'candidate'), include_trace=True)
        if key == 'line_factor':
            case['vs_line'] = paired_errors(cases['line']['windows'], windows,
                                             names=('line', 'candidate'), include_trace=True)
        groups = {}
        for row, window in zip(rows, windows, strict=True):
            info = row['channels']['info']
            for name in ('all', 'raw_in_gear' if info['raw_in_gear_samples'] else 'no_raw_in_gear',
                         info['zone']):
                groups.setdefault(name, []).append(window)
        case['release_groups'] = {}
        for name, group in groups.items():
            valid = [w for w in group if w['release_error_m_s'] is not None]
            def metric(field):
                return median(abs(w[field]) for w in valid) if valid else None
            case['release_groups'][name] = {
                'count': len(group), 'sustained_release': len(valid),
                'median_abs_at_release_m_s': metric('release_error_m_s'),
                'median_abs_drift_after_release_m_s': metric('release_drift_m_s'),
                'median_abs_end_m_s': metric('end_speed_error_m_s')}
