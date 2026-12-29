"""Development-only longitudinal replay. Fit one recording, score different recordings."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
from statistics import median

import numpy as np

from analysis import analyze
from calibration import session_group
from circuit_reference import VERSION as REFERENCE_VERSION, WINDOW_M, grid_reference, read_sources
from experiment import fingerprint
from recordings import digest
from setup_evidence import source
from telemetry import IBT

RULES = dict(min_seconds=1., max_lateral_m_s2=1.8, throttle_min=.95, brake_min=.2,
             coast_max=.01, min_start_m_s=20., power_knee_rpm=5800.,
             max_drive_m_s2=11., gravity_m_s2=9.80665, sensitivity_fraction=.05)
CHANNELS = ('SessionTime', 'Gear', 'Speed', 'Throttle', 'Brake', 'RPM', 'LatAccel')
ROLL_GRID = (.06, .12, .18, .24)
DRAG_GRID = tuple(i/10000 for i in range(3, 12))
# Specific power at the wheels includes the unknown drivetrain efficiency.
# Parameters are effective coefficients, not measurements of individual parts.


def straight_windows(samples, lap, rate):
    """Return native [start, stop) windows. A phase change or invalid interval splits a window."""
    lo, hi = lap['sample_start'], lap['sample_stop']
    t, gear, speed, throttle, brake, _, lateral = (samples[k][lo:hi] for k in CHANNELS)
    ok = (np.isfinite(t) & np.isfinite(speed) & (speed >= 0) & (abs(lateral) <= RULES['max_lateral_m_s2'])
          & (gear >= 0) & (gear <= 12) & (throttle >= -1e-5) & (throttle <= 1.00001)
          & (brake >= -1e-5) & (brake <= 1.00001))
    mode = np.select([brake >= RULES['brake_min'], (throttle >= RULES['throttle_min']) & (brake <= .01),
                      (throttle <= RULES['coast_max']) & (brake <= RULES['coast_max'])], [1, 2, 3], 0)
    mode[~ok] = 0
    cuts = np.flatnonzero((mode[1:] != mode[:-1]) | (np.diff(t) <= 0) | (np.diff(t) > 1.5/rate)) + 1
    for start, stop in zip([0, *cuts], [*cuts, len(t)]):
        if (not mode[start] or t[stop-1]-t[start] < RULES['min_seconds']-1e-7
                or speed[start] < RULES['min_start_m_s']):
            continue
        kind = ('', 'brake', 'drive', 'coast')[mode[start]]
        yield {'id': lap['id'], 'lap': lap['number'], 'kind': kind,
               'start': int(start+lo), 'stop': int(stop+lo), 'fuel_l': lap['fuel_start_l']}


def load_samples(record, directory, *, required_channels=None):
    """Verify the original and inventory before applying study-specific window rules."""
    key = record['recording_sha256']
    if not re.fullmatch('[0-9a-f]{64}', key):
        raise ValueError('Invalid recording identity.')
    path = directory/(key+'.ibt')
    if digest(path) != key:
        raise ValueError('Recording checksum mismatch.')
    run = analyze(path, recording_sha=key)
    verified = source(run)
    if any(verified[k] != record[k] for k in ('laps', 'analysis', 'car_id', 'track_id', 'configuration',
                                              'build', 'setup', 'setup_label')):
        raise ValueError('Stale inventory. Repeat calibration with the original files.')
    log = IBT(path, False)
    if record['session_group'] != session_group(log.session.get('WeekendInfo') or {}):
        raise ValueError('Session grouping differs from the original.')
    for k, unit in [('Speed', 'm/s'), ('LatAccel', 'm/s^2'), ('RPM', 'revs/min'), ('SessionTime', 's')]:
        if log.headers.get(k, {}).get('unit') != unit:
            raise ValueError(f'Expected {k} in {unit}.')
    names = [*CHANNELS, *(k for k in ('BrakeABSactive','dcABS','dcBrakeBias','LapDistPct') if k in log.headers)]
    for name, unit in (required_channels or {}).items():
        header = log.headers.get(name, {})
        if header.get('unit') != unit or header.get('count') != 1:
            raise ValueError(f'Expected scalar {name} in {unit or "native units"}.')
        if name not in names:
            names.append(name)
    samples = log.read_samples(names)
    if digest(path) != key:
        raise ValueError('Recording changed during replay.')
    return samples, log.tick_rate


def load_record(record, directory, *, required_channels=None):
    samples, rate = load_samples(record, directory, required_channels=required_channels)
    windows = [w for lap in record['laps'] for w in straight_windows(samples, lap, rate)]
    if not windows:
        raise ValueError('No eligible straight maneuvers.')
    return samples, windows


def check_split(records):
    if len(records) < 2 or len({r['recording_sha256'] for r in records}) != len(records):
        raise ValueError('Choose distinct fit and evaluation recordings.')
    for field in ('build', 'car_id', 'track_id', 'configuration'):
        value = records[0][field]
        if field != 'configuration' and str(value or '').casefold() in ('', '0', '-1', 'unknown'):
            raise ValueError('Unknown car, track or build.')
        if any(r[field] != value for r in records[1:]):
            raise ValueError('Use the same car, track layout and build.')
    group = records[0]['session_group']
    if group and any(r['session_group'] == group for r in records[1:]):
        raise ValueError('Fit and evaluation files belong to the same known event.')
    return 'unknown' if any(not r['session_group'] for r in records) else 'separate known fit event'


class GradeProfile:
    """Closed 3D path. Locate once by lap fraction, then advance with simulated distance."""

    def __init__(self, grid, length):
        self.fraction = np.r_[grid['fraction'], 1.]
        self.station = np.r_[grid['distance_m'], length]
        slope = np.asarray(grid['grade'], dtype=float)
        if (len(slope) < 3 or len(self.fraction) != len(self.station) or len(slope)+1 != len(self.station)
                or not all(np.isfinite(x).all() for x in (self.station, self.fraction, slope))
                or any(x[0] != 0 or np.any(np.diff(x) <= 0) for x in (self.fraction, self.station))):
            raise ValueError('Invalid grade profile.')
        self.grade = np.r_[slope, slope[0]]

    def locate(self, fraction):
        if not np.isfinite(fraction).all() or np.any(fraction < 0) or np.any(fraction > 1):
            raise ValueError('Lap position outside grade profile.')
        return np.interp(fraction, self.fraction, self.station)

    def at(self, station):
        return np.interp(station % self.station[-1], self.station, self.grade)


def grade_reference(record, records, directory):
    """Build the profile from one disjoint original."""
    relation = check_split([record, *records])
    identity, _, traces, omitted = read_sources([record], directory)
    length = identity['track_length_m']
    if not length or not math.isfinite(length) or not 250 <= length <= 50000:
        raise ValueError('Missing or unsupported nominal track length.')
    check, grid, _ = grid_reference(traces, length, 2)
    profile = GradeProfile(grid, check['length_m'])
    return profile, {'recording': record['recording_sha256'], 'session_group': record['session_group'],
                     'session_relation': 'unknown' if relation == 'unknown' else 'separate known geometry event',
                     'reference_version': REFERENCE_VERSION, 'grid': check, 'tangent_half_window_m': WINDOW_M,
                     'lap_ids': [meta['id'] for _, _, _, meta in traces], 'omitted': omitted,
                     'profile_sha256': fingerprint({k: grid[k].tolist() for k in ('fraction','distance_m','grade')})}


def gravity_component(grade):
    return RULES['gravity_m_s2'] * grade / np.hypot(1., grade)


def fit(samples, windows, profile=None):
    """Bounded grid of resistance assumptions with a fitted power and braking gain for each."""
    gear = samples['Gear']
    speed = samples['Speed'].astype(float)
    rpm = samples['RPM']
    # Estimate kinematic ratios from loaded samples in the training recording alone.
    loaded = np.zeros(len(speed), bool)
    for w in windows:
        if w['kind'] == 'drive':
            loaded[w['start']:w['stop']] = True
    ratios = {}
    for g in np.unique(gear[loaded]):
        indices = loaded & (gear == g) & (speed > 10) & np.isfinite(rpm) & (rpm > 0)
        if g > 0 and indices.sum() >= 12:
            ratios[int(g)] = float(np.median(rpm[indices]/speed[indices]))
    design, response = [], []
    for w in windows:
        s, e = w['start'], w['stop']
        v, g = speed[s:e-1], gear[s:e-1]
        if w['kind'] == 'drive' and any(i and i not in ratios for i in np.unique(g)):
            raise ValueError('Insufficient loaded samples for a training gear.')
        dt = np.diff(samples['SessionTime'][s:e])
        throttle = np.clip(samples['Throttle'][s:e-1], 0., 1.)
        brake = np.clip(samples['Brake'][s:e-1], 0., 1.)
        ratio = np.array([ratios.get(int(i), 0.) for i in g])
        drive = np.where((brake > .01) | (throttle <= .01), 0.,
                         throttle*np.minimum(ratio/RULES['power_knee_rpm'], 1/np.maximum(v, .1)))
        # Fit mean change per second over each window, avoiding noisy derivatives.
        design.append([float(np.average(col, weights=dt)) for col in (drive, -brake, v*v)])
        observed = (speed[e-1]-speed[s])/dt.sum()
        if profile is not None:
            # Training can use measured positions to isolate the force to be fitted.
            position = profile.locate(samples['LapDistPct'][s:e-1])
            observed += np.average(gravity_component(profile.at(position)), weights=dt)
        response.append(observed)
    x = np.asarray(design)
    if not ratios or len(x) < 4 or np.linalg.matrix_rank(x[:, :2]) < 2:
        raise ValueError('Need multiple powered and braking maneuvers to fit both responses.')
    options = []
    for roll in ROLL_GRID:
        for drag in DRAG_GRID:
            y = np.asarray(response) + roll + drag*x[:, 2]
            power, braking = np.linalg.lstsq(x[:, :2], y, rcond=None)[0]
            if not (40 <= power <= 1000 and 2 <= braking <= 40):
                continue
            residual = x[:, 0]*power + x[:, 1]*braking - y
            options.append(dict(roll_m_s2=roll, drag_per_m=drag, power_w_kg=float(power),
                                brake_m_s2=float(braking), fit_rmse_m_s2=float(np.sqrt(np.mean(residual**2)))))
    if not options:
        raise ValueError('No coefficient set passed the training bounds.')
    options.sort(key=lambda p: p['fit_rmse_m_s2'])
    return {**options[0], 'rpm_per_m_s': ratios}, options


def brake_ceiling(speed, base_m_s2, extra_at_60_m_s2):
    """Effective braking acceleration limit. Accepts scalars or broadcast training arrays."""
    return base_m_s2 + extra_at_60_m_s2*(speed/60.)**2


def predict(model, initial_speed, time, gear, throttle, brake, grade=0., *, profile=None, start_m=0.):
    """Open-loop integration. No measured trajectory, RPM or future speed enters this function."""
    t = np.asarray(time, float)
    if (len(t) < 2 or any(len(x) != len(t) or not np.isfinite(x).all() for x in (t, gear, throttle, brake))
            or np.any(np.diff(t) <= 0) or not math.isfinite(initial_speed) or initial_speed < 0
            or not math.isfinite(grade) or not math.isfinite(start_m) or (profile is not None and grade != 0)):
        raise ValueError('Invalid initial state or controls.')
    velocity = np.zeros(len(t))
    distance = np.zeros(len(t))
    velocity[0] = initial_speed
    limit = model.get('brake_limit')
    if limit is not None:
        base, extra = limit['base_m_s2'], limit['extra_at_60_m_s2']
        if not math.isfinite(base) or not math.isfinite(extra) or base <= 0 or extra < 0:
            raise ValueError('Invalid brake ceiling.')
    slope = gravity_component(grade)
    for i, dt in enumerate(np.diff(t)):
        v = velocity[i]
        if profile is not None:
            slope = gravity_component(profile.at(start_m + distance[i]))
        pedal = min(1., max(0., float(brake[i])))
        demand = min(1., max(0., float(throttle[i])))
        wheel = 0.
        if gear[i] and demand > .01 and pedal <= .01:
            ratios = model['rpm_per_m_s']
            ratio = ratios.get(int(gear[i]), ratios.get(str(int(gear[i]))))
            if ratio is None:
                raise ValueError('Uncalibrated drive gear')
            wheel = min(RULES['max_drive_m_s2'], demand*model['power_w_kg']*
                        min(ratio/RULES['power_knee_rpm'], 1/max(v, .1)))
        braking = model['brake_m_s2']*pedal
        if limit is not None:
            braking = min(braking, brake_ceiling(v, base, extra))
        acceleration = wheel - braking - model['roll_m_s2'] - model['drag_per_m']*v*v - slope
        velocity[i+1] = max(0., v + dt*acceleration)
        moving = min(dt, v/-acceleration) if acceleration < 0 else dt
        distance[i+1] = distance[i] + (v + velocity[i+1])*.5*moving
    return velocity, distance


def crossing_distance(velocity, distance, target):
    """First downward crossing, with constant acceleration inside the sample interval."""
    below = np.flatnonzero(velocity <= target)
    if not below.size:
        return None
    i = int(below[0])
    if i == 0:
        return float(distance[0])
    # v² = v0² + 2 a ds. Linear speed interpolation in distance biases the crossing.
    fraction = (target**2-velocity[i-1]**2)/(velocity[i]**2-velocity[i-1]**2)
    return float(distance[i-1]+fraction*(distance[i]-distance[i-1]))


def score(samples, window, model, alternatives=(), profile=None):
    sl = slice(window['start'], window['stop'])
    t, gear, speed, throttle, brake = (samples[k][sl].astype(float) for k in CHANNELS[:5])
    start = float(profile.locate(samples['LapDistPct'][window['start']])) if profile is not None else 0.
    predicted, distance = predict(model, speed[0], t, gear, throttle, brake, profile=profile, start_m=start)
    endpoints = [float(predicted[-1])]
    for option in alternatives:
        scenario = {**option, 'rpm_per_m_s': model['rpm_per_m_s']}
        trial, _ = predict(scenario, speed[0], t, gear, throttle, brake, profile=profile, start_m=start)
        endpoints.append(float(trial[-1]))
    measured = np.r_[0., np.cumsum(.5*(speed[:-1]+speed[1:])*np.diff(t))]
    residual = predicted-speed
    result = {**window, 'duration_s': float(t[-1]-t[0]), 'initial_m_s': float(speed[0]),
              'gear_start': int(gear[0]), 'gear_end': int(gear[-1]),
              'shift_observed': bool(np.any(np.diff(gear))),
              'sensitivity_end_m_s': [min(endpoints), max(endpoints)],
              'end_speed_error_m_s': float(residual[-1]),
              'end_distance_error_m': float(distance[-1]-measured[-1]),
              'speed_rmse_m_s': float(np.sqrt(np.mean(residual**2))),
              'predicted_end_m_s': float(predicted[-1]), 'actual_end_m_s': float(speed[-1]),
              'predicted_distance_m': float(distance[-1]), 'observed_speed_integral_m': float(measured[-1])}
    if profile is not None:
        slopes = profile.at(start + distance)
        result.update(start_station_m=start, min_grade=float(slopes.min()), max_grade=float(slopes.max()),
                      mean_gravity_m_s2=float(np.average(-gravity_component(slopes[:-1]), weights=np.diff(t))))
    if window['kind'] == 'brake':
        target = speed[0]-10.
        a = crossing_distance(predicted, distance, target)
        b = crossing_distance(speed, measured, target)
        result.update(predicted_10m_s_drop_m=a, actual_10m_s_drop_m=b,
                      drop_error_m=None if a is None or b is None else a-b)
        for name in ('dcABS', 'dcBrakeBias', 'BrakeABSactive'):
            signal = samples[name][sl] if name in samples else None
            valid = signal is not None and np.isfinite(signal).all()
            if name == 'BrakeABSactive':
                result['abs_active_fraction'] = float(np.mean(signal != 0)) if valid else None
            else:
                result[name] = float(signal[0]) if valid and np.all(signal == signal[0]) else None
    return result


def summarize(rows):
    result = {}
    for kind in ('drive','brake','coast'):
        group = [r for r in rows if r['kind'] == kind]
        if not group:
            continue
        def errors(metric):
            values = [r[metric] for r in group if r.get(metric) is not None]
            if not values:
                return None
            return {'count': len(values), 'median_signed': median(values),
                    'median_abs': median(map(abs, values)), 'p95_abs': float(np.percentile(np.abs(values), 95))}
        result[kind] = {'count': len(group), 'shift_windows': sum(r['shift_observed'] for r in group),
                        'end_speed_m_s': errors('end_speed_error_m_s'),
                        'end_distance_m': errors('end_distance_error_m'), 'drop_10m_s_m': errors('drop_error_m')}
    return result


def residual_groups(rows):
    """Each diagnostic slices the same predictions. Never re-fit on evaluation data."""
    def band(value, width):
        return str(width*math.floor(value/width)) if value is not None else 'unknown'
    result = {}
    for name, label in [('starting_gear', lambda r: str(r['gear_start'])),
                        ('starting_speed_m_s_lower_10', lambda r: band(r['initial_m_s'], 10)),
                        ('lap_fuel_l_lower_20', lambda r: band(r['fuel_l'], 20)),
                        ('gear_change', lambda r: 'yes' if r['shift_observed'] else 'no')]:
        groups = {}
        for row in rows:
            groups.setdefault(label(row), []).append(row)
        result[name] = {key: summarize(items) for key, items in groups.items()}
    return result


def paired_errors(flat, graded, *, names=('flat', 'grade'), include_trace=False):
    """Compare absolute errors on exactly the same windows and available crossings."""
    key = lambda row: (row['start'], row['stop'], row['kind'])
    base = {key(w): w for w in flat}
    common = [(base[key(w)], w) for w in graded if key(w) in base]
    result = {}
    for kind in ('drive', 'brake', 'coast'):
        group = [(a, b) for a, b in common if a['kind'] == kind]
        if not group:
            continue
        stats = {}
        fields = ('end_speed_error_m_s', 'end_distance_error_m', 'drop_error_m')
        if include_trace:
            fields += ('speed_rmse_m_s',)
        for field in fields:
            valid = [(abs(a[field]), abs(b[field])) for a, b in group
                     if a.get(field) is not None and b.get(field) is not None]
            if valid:
                differences = [b-a for a, b in valid]
                stats[field] = {'count': len(valid), 'improved': sum(v < 0 for v in differences),
                                'worsened': sum(v > 0 for v in differences),
                                names[0]+'_median_abs': median(a for a, _ in valid),
                                names[1]+'_median_abs': median(b for _, b in valid),
                                'median_change_abs_error': median(differences)}
        result[kind] = stats
    return {names[0]+'_count': len(flat), names[1]+'_count': len(graded),
            'common_count': len(common), 'by_kind': result}


def build_report(records, directory, grade_record=None):
    relation = check_split(records)
    profile, geometry = None, None
    if grade_record is not None:
        profile, geometry = grade_reference(grade_record, records, directory)
    training, training_windows = load_record(records[0], directory)
    if profile is not None and 'LapDistPct' not in training:
        raise ValueError('Grade replay requires LapDistPct.')
    flat = replay_case(records, directory, relation, training, training_windows)
    if profile is None:
        return flat
    graded = replay_case(records, directory, relation, training, training_windows, profile, flat['model'])
    graded['version'] = 'longitudinal-grade-1'
    graded['geometry'] = geometry
    graded['assumptions'][0] = ('Grade from a separate driven path, still air and constant effective mass. '
                                'Only initial position is observed during replay. The path is not surveyed.')
    for run, baseline in zip(graded['evaluation'], flat['evaluation']):
        run['paired_errors'] = paired_errors(baseline['windows'], run['windows'])
        frozen = run['fixed_coefficients']
        frozen['paired_errors'] = paired_errors(baseline['windows'], frozen['windows'])
    graded['flat_baseline'] = flat
    return graded


def evaluate_windows(data, windows, model, alternatives, profile):
    rows, rejected = [], []
    for window in windows:
        try:
            rows.append(score(data, window, model, alternatives, profile))
        except ValueError as exc:
            rejected.append({**window, 'reason': str(exc)})
    return {'windows': rows, 'rejected': rejected, 'summary': summarize(rows), 'residual_groups': residual_groups(rows)}


def replay_case(records, directory, relation, training, training_windows, profile=None, flat_model=None):
    model, options = fit(training, training_windows, profile)
    threshold = model['fit_rmse_m_s2'] * (1+RULES['sensitivity_fraction'])
    alternatives = [option for option in options[1:] if option['fit_rmse_m_s2'] <= threshold]
    runs = []
    for record in records[1:]:
        data, windows = load_record(record, directory)
        if profile is not None and 'LapDistPct' not in data:
            raise ValueError('Grade replay requires LapDistPct.')
        run = evaluate_windows(data, windows, model, alternatives, profile)
        if flat_model is not None:
            run['fixed_coefficients'] = evaluate_windows(data, windows, flat_model, (), profile)
            run['fixed_coefficients']['model_source'] = 'flat_baseline.model'
        runs.append({'recording': record['recording_sha256'], 'setup': record['setup_label'],
                     'session_group': record['session_group'], **run})
    return {'version': 'longitudinal-1', 'scope': 'development only', 'session_relation': relation,
            'limits': RULES, 'fit_recording': records[0]['recording_sha256'],
            'fit_session_group': records[0]['session_group'], 'fit_setup': records[0]['setup_label'],
            'fit_counts': dict(Counter(w['kind'] for w in training_windows)), 'fit_windows': training_windows,
            'model': model, 'resistance_grid': options, 'evaluation': runs,
            'sensitivity_models': 1 + len(alternatives),
            'identity': {k: records[0][k] for k in ('build','car_id','track_id','configuration','analysis')},
            'fit_at_grid_edge': (model['roll_m_s2'] in (min(ROLL_GRID), max(ROLL_GRID))
                                 or model['drag_per_m'] in (min(DRAG_GRID), max(DRAG_GRID))),
            'assumptions': ['Flat road, still air and constant effective mass within each maneuver.',
                            'Specific power includes drivetrain losses. Resistance components are not independently identified.',
                            'Recorded gear and pedal timing. Neutral interrupts drive. ABS and bias are observations only.',
                            'Observed distance is integrated measured speed. No independent position sensor.',
                            'Known maneuvers selected from recorded inputs and lateral acceleration. Not a blind test.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--fit', type=int, required=True, help='Training row in the inventory (R1 = 1)')
    parser.add_argument('--evaluate', type=int, nargs='+', required=True)
    parser.add_argument('--grade-from', type=int, help='Separate inventory row for grade. Also runs the flat baseline.')
    parser.add_argument('--recordings', type=Path, default=Path('data/recordings'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output path.')
    inventory = json.loads(args.inventory.read_text(encoding='utf8'))
    indices = [args.fit, *args.evaluate]
    selected = indices + ([] if args.grade_from is None else [args.grade_from])
    if inventory.get('schema') != 'calibration-2' or not all(1 <= i <= len(inventory['records']) for i in selected):
        parser.error('Use the latest inventory with valid one-based row numbers.')
    geometry = inventory['records'][args.grade_from-1] if args.grade_from is not None else None
    result = build_report([inventory['records'][i-1] for i in indices], args.recordings, geometry)
    payload = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(payload+'\n')
    print('Development replay. Session separation:', result['session_relation'])
    if geometry is not None:
        print('Grade reference separation:', result['geometry']['session_relation'])
    for run in result['evaluation']:
        print(run['setup'], len(run['windows']), 'scored,', len(run['rejected']), 'rejected')
        for kind, summary in run['summary'].items():
            print(f"  {kind}: {summary['count']} windows, median absolute endpoint error "
                  f"{3.6*summary['end_speed_m_s']['median_abs']:.2f} km/h, "
                  f"{summary['end_distance_m']['median_abs']:.2f} m")
            if geometry is not None:
                stats = run['paired_errors']['by_kind'].get(kind, {}).get('end_speed_error_m_s')
                if stats:
                    print(f"    Refit with grade reduced absolute speed error in {stats['improved']}/{stats['count']} shared windows.")


if __name__ == '__main__':
    main()
