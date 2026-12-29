"""Offline test of effective brake-response dynamics on straight-line maneuvers."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import median

import numpy as np

from maneuver_replay import (RULES, check_split, crossing_distance, fit, grade_reference, gravity_component,
                             load_record, paired_errors, predict, summarize)

HISTORY_S = .5
CHECKPOINTS = (.1, .25, .5, .75, 1.)
TAU_MS = tuple(range(0, 81, 5))


def pressure(time, pedal, tau_ms, delay_ticks=0):
    """Mean effective demand per interval, with pedal held at its left sample."""
    dt = np.diff(time)
    pedal = np.asarray(pedal, float)
    if (len(pedal) != len(time) or not len(dt) or not np.isfinite(dt).all() or np.any(dt <= 0)
            or not np.isfinite(pedal).all() or np.any((pedal < -1e-5) | (pedal > 1.00001))
            or not math.isfinite(tau_ms) or tau_ms < 0 or delay_ticks not in (0, 1)):
        raise ValueError('Invalid pressure input.')
    demand = np.clip(pedal, 0., 1.)
    if delay_ticks:
        demand = np.r_[demand[0], demand[:-1]]
    if not tau_ms:
        return demand[:-1]
    # Integrate dp/dt = (u-p)/tau exactly within each native interval.
    tau = tau_ms/1000
    fraction = -np.expm1(-dt/tau)
    state = demand[0]
    out = np.empty(len(dt))
    for i, duration in enumerate(dt):
        change = (demand[i]-state)*fraction[i]
        out[i] = demand[i]-change*tau/duration
        state += change
    return out


def prepare(samples, windows, laps, profile):
    if profile is not None and 'LapDistPct' not in samples:
        raise ValueError('Grade replay requires LapDistPct.')
    starts = {l['id']: l['sample_start'] for l in laps}
    rows, rejected = [], []
    for w in windows:
        if w['kind'] != 'brake':
            continue
        a, b = w['start'], w['stop']
        t = samples['SessionTime']
        step = float(np.median(np.diff(t[a:b])))
        h = a
        while h > starts[w['id']] and t[a]-t[h] < HISTORY_S-1e-7:
            h -= 1
        clock, pedal = t[h:b], samples['Brake'][h:b]
        try:
            if (not np.isfinite(clock).all() or t[a]-t[h] < HISTORY_S-1e-7
                    or np.any(np.diff(clock) > 1.5*step) or np.any(np.diff(clock) <= 0)):
                raise ValueError('Insufficient continuous pedal history')
            pressure(clock, pedal, 0)
            overlap = samples['Throttle'][a:b] > .01
            neutral = samples['Gear'][a:b] == 0
            start_m = float(profile.locate(samples['LapDistPct'][a])) if profile is not None else 0.
            active = samples.get('BrakeABSactive')
            rows.append(dict(window=w, history_start=h, clock=clock, pedal=pedal, offset=a-h,
                             t=t[a:b]-t[a], speed=samples['Speed'][a:b].astype(float),
                             start_m=start_m, samples=samples, active=None if active is None else active[a:b],
                             in_gear_samples=int((overlap & ~neutral).sum()),
                             neutral_samples=int((overlap & neutral).sum())))
        except ValueError as exc:
            rejected.append({**w, 'reason': str(exc)})
    return rows, rejected


def demand(row, model):
    return pressure(row['clock'], row['pedal'], model['tau_ms'], model['delay_ticks'])[row['offset']:]


def fit_response(rows, vehicle, profile):
    """Fit integrated speed loss at fixed times. Give every maneuver equal weight."""
    if len(rows) < 3:
        raise ValueError('At least three braking windows with continuous pedal history are required.')
    targets = []
    for row in rows:
        t, speed = row['t'], row['speed']
        resistance = vehicle['roll_m_s2'] + vehicle['drag_per_m']*speed[:-1]**2
        if profile is not None:
            w = row['window']
            pos = profile.locate(row['samples']['LapDistPct'][w['start']:w['stop']-1])
            resistance += gravity_component(profile.at(pos))
        observed = speed[0]-speed-np.r_[0., np.cumsum(resistance*np.diff(t))]
        targets.append(np.interp(CHECKPOINTS, t, observed))
    y = np.concatenate(targets)
    candidates = []
    experiments = [(tau, 0) for tau in TAU_MS] + [(0, 1)]
    for tau, delay in experiments:
        trial = dict(tau_ms=tau, delay_ticks=delay)
        inputs = []
        for row in rows:
            impulse = np.r_[0., np.cumsum(demand(row, trial)*np.diff(row['t']))]
            inputs.append(np.interp(CHECKPOINTS, row['t'], impulse))
        x = np.concatenate(inputs)
        if x @ x <= 0:
            raise ValueError('No brake demand.')
        gain = float((x @ y)/(x @ x))
        if not 2 <= gain <= 40:
            raise ValueError('Brake response outside the supported gain range.')
        candidates.append({**trial, 'brake_m_s2': gain, 'fit_rmse_m_s': float(np.sqrt(np.mean((gain*x-y)**2)))})
    return candidates


def replay(row, vehicle, profile, model):
    t, speed = row['t'], row['speed']
    zeros = np.zeros_like(t)
    predicted, distance = predict({**vehicle, 'brake_m_s2': model['brake_m_s2']},
                                  speed[0], t, zeros, zeros, np.r_[demand(row, model), 0.],
                                  profile=profile, start_m=row['start_m'])
    measured = np.r_[0., np.cumsum(.5*(speed[:-1]+speed[1:])*np.diff(t))]
    a = crossing_distance(predicted, distance, speed[0]-10.)
    b = crossing_distance(speed, measured, speed[0]-10.)
    err = predicted-speed
    active = row['active']
    valid = active is not None and np.isin(active, [0, 1]).all()
    intervention = np.flatnonzero(active) if valid else []
    w = row['window']
    return {**w, 'history_start': row['history_start'], 'start_station_m': row['start_m'],
            'in_gear_throttle_samples': row['in_gear_samples'], 'neutral_throttle_samples': row['neutral_samples'],
            'initial_speed_m_s': float(speed[0]), 'initial_pedal': float(row['pedal'][row['offset']]),
            'abs_known': bool(valid), 'abs_first_s': float(t[intervention[0]]) if len(intervention) else None,
            'shift_observed': bool(np.any(np.diff(row['samples']['Gear'][w['start']:w['stop']]))),
            'checkpoint_speed_errors_m_s': np.interp(CHECKPOINTS, t, err).tolist(),
            'speed_rmse_m_s': float(np.sqrt(np.mean(err**2))),
            'predicted_end_m_s': float(predicted[-1]), 'end_speed_error_m_s': float(err[-1]),
            'predicted_distance_m': float(distance[-1]), 'end_distance_error_m': float(distance[-1]-measured[-1]),
            'predicted_10m_s_drop_m': a, 'actual_10m_s_drop_m': b,
            'drop_error_m': None if a is None or b is None else a-b}


def phase_summary(results):
    phases = []
    for i, seconds in enumerate(CHECKPOINTS):
        values = [r['checkpoint_speed_errors_m_s'][i] for r in results]
        before = [v for r, v in zip(results, values) if r['abs_known'] and
                  (r['abs_first_s'] is None or r['abs_first_s'] > seconds+1e-7)]
        phases.append({'time_s': seconds, 'median_abs_m_s': median(map(abs, values)),
                       'median_signed_m_s': median(values), 'too_slow': sum(v < 0 for v in values),
                       'no_abs_yet': len(before), 'no_abs_yet_too_slow': sum(v < 0 for v in before),
                       'no_abs_yet_median_m_s': median(before) if before else None})
    return phases


def build_report(records, directory, grade_record=None):
    relation = check_split(records)
    profile, geometry = None, None
    if grade_record is not None:
        profile, geometry = grade_reference(grade_record, records, directory)
    data, windows = load_record(records[0], directory)
    vehicle, _ = fit(data, windows, profile)
    rows, rejected = prepare(data, windows, records[0]['laps'], profile)
    grid = fit_response(rows, vehicle, profile)
    best = min((g for g in grid if not g['delay_ticks']), key=lambda g: g['fit_rmse_m_s'])
    models = {'original': dict(tau_ms=0, delay_ticks=0, brake_m_s2=vehicle['brake_m_s2']),
              'instant_refit': grid[0], 'one_tick': grid[-1], 'response': best}
    report = {'version': 'brake-response-1', 'scope': 'development only', 'session_relation': relation,
              'identity': {k: records[0][k] for k in ('car_id','track_id','configuration','build','analysis')},
              'fit_recording': records[0]['recording_sha256'], 'fit_session_group': records[0]['session_group'],
              'geometry': geometry, 'vehicle': vehicle, 'models': models, 'grid': grid, 'rules': RULES,
              'history_s': HISTORY_S, 'checkpoint_s': CHECKPOINTS, 'fit_rejected': rejected,
              'fit_windows': [{**r['window'], 'history_start': r['history_start']} for r in rows],
              'tau_at_boundary': best['tau_ms'] in (min(TAU_MS), max(TAU_MS)),
              'assumptions': ['The clock starts with the selected braking window, not necessarily pedal onset.',
                              'Effective response includes timing and unmodeled dynamics. No hydraulic measurement.',
                              'Held pedal per interval. ABS is diagnostic only. Distance integrates measured speed.',
                              'As in the original replay, no drive under braking. In-gear and neutral throttle are counted separately.',
                              'All scenario choices use training data. Evaluation recordings are development evidence.'],
              'evaluation': []}
    for record in records[1:]:
        data, windows = load_record(record, directory)
        rows, rejected = prepare(data, windows, record['laps'], profile)
        variants = {}
        for key, model in models.items():
            result = [replay(row, vehicle, profile, model) for row in rows]
            variants[key] = {'windows': result, 'summary': summarize(result).get('brake'),
                             'checkpoints': phase_summary(result) if result else [],
                             'median_speed_rmse_m_s': median(r['speed_rmse_m_s'] for r in result) if result else None}
            variants[key]['by_throttle'] = {}
            for name, overlap in [('in_gear', True), ('no_in_gear', False)]:
                group = [r for r in result if bool(r['in_gear_throttle_samples']) == overlap]
                if group:
                    variants[key]['by_throttle'][name] = {'summary': summarize(group)['brake'],
                                                          'checkpoints': phase_summary(group)}
            if key != 'original':
                variants[key]['vs_original'] = paired_errors(variants['original']['windows'], result,
                                                             names=('original', 'candidate'))
        report['evaluation'].append({'recording': record['recording_sha256'], 'setup': record['setup_label'],
                                     'session_group': record['session_group'], 'rejected': rejected, 'cases': variants})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--fit', type=int, required=True)
    parser.add_argument('--evaluate', type=int, nargs='+', required=True)
    parser.add_argument('--grade-from', type=int)
    parser.add_argument('--recordings', type=Path, default=Path('data/recordings'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output path.')
    inventory = json.loads(args.inventory.read_text(encoding='utf8'))
    selected = [args.fit, *args.evaluate]
    indices = selected + ([] if args.grade_from is None else [args.grade_from])
    if inventory.get('schema') != 'calibration-2' or not all(1 <= i <= len(inventory['records']) for i in indices):
        parser.error('Use a current inventory and one-based recording numbers.')
    records = inventory['records']
    geometry = records[args.grade_from-1] if args.grade_from else None
    report = build_report([records[i-1] for i in selected], args.recordings, geometry)
    payload = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as out:
        out.write(payload+'\n')
    print('Development only. Session separation:', report['session_relation'])
    print('Training windows:', len(report['fit_windows']), 'Response:', report['models']['response'])
    for run in report['evaluation']:
        print(run['setup'], len(run['cases']['original']['windows']), 'scored,', len(run['rejected']), 'rejected')
        for key, case in run['cases'].items():
            if case['summary']:
                print(f"  {key}: median speed RMSE {case['median_speed_rmse_m_s']*3.6:.3f} km/h")


if __name__ == '__main__':
    main()
