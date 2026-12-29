"""Offline test of effective brake-response dynamics on straight-line maneuvers."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import median

import numpy as np

import brake_channels

from maneuver_replay import (RULES, brake_ceiling, check_split, crossing_distance, fit, grade_reference, gravity_component,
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


def fit_limits(rows, vehicle, profile, response):
    """Compare the same demand model with no ceiling, a constant ceiling and a speed-squared ceiling."""
    if len(rows) < 3:
        raise ValueError('At least three braking windows are required.')
    gains = np.arange(12., 32.01, .5)
    bases = np.arange(8., 20.01, .5)
    additions = np.arange(0., 12.01, 1.)
    g, b, k = (v.ravel() for v in np.meshgrid(gains, bases, additions, indexing='ij'))
    # Put the simplest cases first so exact ties cannot imply a speed effect.
    gain = np.r_[gains, g]
    base = np.r_[np.full_like(gains, np.inf), b]
    extra = np.r_[np.zeros_like(gains), k]
    loss_by_lap = {}
    for row in rows:
        t, speed, w = row['t'], row['speed'], row['window']
        dt = np.diff(t)
        resistance = vehicle['roll_m_s2'] + vehicle['drag_per_m']*speed[:-1]**2
        if profile is not None:
            positions = profile.locate(row['samples']['LapDistPct'][w['start']:w['stop']-1])
            resistance += gravity_component(profile.at(positions))
        observed = speed[0]-speed[1:]-np.cumsum(resistance*dt)
        u = demand(row, response)
        loss, count = loss_by_lap.setdefault(w['id'], (np.zeros_like(gain), 0))
        # Bound working memory even for long or high-frequency traces.
        for start in range(0, len(gain), 256):
            sl = slice(start, start+256)
            ceiling = brake_ceiling(speed[:-1], base[sl, None], extra[sl, None])
            braking = np.minimum(gain[sl, None]*u, ceiling)
            residual = np.cumsum(braking*dt, axis=1)-observed
            loss[sl] += np.sum(residual**2*dt, axis=1)/dt.sum()
        loss_by_lap[w['id']] = loss, count+1
    total = sum(x for x, _ in loss_by_lap.values())
    masks = {'full_gain': np.isinf(base), 'constant_limit': extra == 0, 'speed_limit': np.ones_like(base, bool)}

    def choose(loss, count, mask):
        # First find the best error. Prefer the smaller speed term in a numerical tie.
        best = np.min(loss[mask])
        candidates = np.flatnonzero(mask & (loss <= best+1e-10))
        i = min(candidates, key=lambda j: (extra[j], np.isfinite(base[j]), gain[j], -base[j]))
        limits = None if np.isinf(base[i]) else {'base_m_s2': float(base[i]), 'extra_at_60_m_s2': float(extra[i])}
        boundary = gain[i] in (gains[0], gains[-1]) or base[i] in (bases[0], bases[-1]) or extra[i] == additions[-1]
        return {'brake_m_s2': float(gain[i]), 'brake_limit': limits, 'tau_ms': response['tau_ms'],
                'delay_ticks': response['delay_ticks'], 'fit_rmse_m_s': float(np.sqrt(max(0., loss[i])/count)),
                'at_grid_edge': bool(boundary)}

    models = {key: choose(total, len(rows), mask) for key, mask in masks.items()}
    omit = [{'lap_id': lap_id, 'model': choose(total-loss, len(rows)-count, masks['speed_limit'])}
            for lap_id, (loss, count) in sorted(loss_by_lap.items()) if len(rows)-count >= 3]
    return models, {'gain_m_s2': gains.tolist(), 'base_m_s2': bases.tolist(), 'extra_at_60_m_s2': additions.tolist(),
                    'leave_one_lap_out': omit, 'training_laps': len(loss_by_lap),
                    'training_speed_range_m_s': [float(min(r['speed'].min() for r in rows)),
                                                 float(max(r['speed'].max() for r in rows))],
                    'loss': 'Mean of time-weighted squared integrated brake impulse errors per window. '
                            'Only ceiling and gain are refitted when omitting a training lap.'}


def replay(row, vehicle, profile, model):
    t, speed = row['t'], row['speed']
    zeros = np.zeros_like(t)
    pedal = (row['channels']['inputs'][model['channel_input']] if 'channel_input' in model
             else demand(row, model))
    limit = model.get('brake_limit')
    predicted, distance = predict({**vehicle, 'brake_m_s2': model['brake_m_s2'], 'brake_limit': limit},
                                  speed[0], t, zeros, zeros, np.r_[pedal, 0.],
                                  profile=profile, start_m=row['start_m'])
    measured = np.r_[0., np.cumsum(.5*(speed[:-1]+speed[1:])*np.diff(t))]
    a = crossing_distance(predicted, distance, speed[0]-10.)
    b = crossing_distance(speed, measured, speed[0]-10.)
    err = predicted-speed
    active = row['active']
    valid = active is not None and np.isin(active, [0, 1]).all()
    intervention = np.flatnonzero(active) if valid else []
    w = row['window']
    diagnostics = {}
    if 'channels' in row:
        index = row['channels']['release']
        diagnostics.update(release_error_m_s=float(err[index]) if index is not None else None,
                           release_drift_m_s=float(err[-1]-err[index]) if index is not None else None)
    if 'brake_limit' in model:
        cap = brake_ceiling(predicted[:-1], **limit) if limit is not None else np.inf
        limited = pedal*model['brake_m_s2'] > cap
        diagnostics = {'limited_s': float(np.diff(t)[limited].sum()),
                       'release_from_peak': float(pedal.max()-pedal[-1]),
                       'min_predicted_m_s': float(predicted.min()), 'max_predicted_m_s': float(predicted.max())}
    return {**w, **diagnostics, 'history_start': row['history_start'], 'start_station_m': row['start_m'],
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


def range_comparison(rows, constant, speed, low, high):
    groups = {'inside': ([], []), 'outside': ([], [])}
    for row, a, b in zip(rows, constant, speed, strict=True):
        v = row['speed']
        left, right = groups['inside' if low <= v.min() and v.max() <= high else 'outside']
        left.append(a)
        right.append(b)
    return {key: paired_errors(a, b, names=('constant_limit', 'speed_limit'), include_trace=True)
            for key, (a, b) in groups.items()}


def build_report(records, directory, grade_record=None, *, speed_study=False, channel_study=False):
    if speed_study and channel_study:
        raise ValueError('Choose one study at a time.')
    required = brake_channels.REQUIRED if channel_study else None
    relation = check_split(records)
    profile, geometry = None, None
    if grade_record is not None:
        profile, geometry = grade_reference(grade_record, records, directory)
    data, windows = load_record(records[0], directory, required_channels=required)
    vehicle, _ = fit(data, windows, profile)
    rows, rejected = prepare(data, windows, records[0]['laps'], profile)
    if channel_study:
        rows = brake_channels.prepare_channels(rows, rejected)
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
    if speed_study:
        extra, settings = fit_limits(rows, vehicle, profile, best)
        models.update(extra)
        report.update(version='brake-limits-1', speed_study=settings)
        report['assumptions'].append('Effective brake ceiling, not measured grip or ABS. Ground speed approximates air speed.')
    if channel_study:
        alignment = brake_channels.fit_alignment(rows)
        brake_channels.apply_alignment(rows, alignment)
        centers = brake_channels.training_zones(rows)
        support = brake_channels.overlap_support(rows, centers)
        models.update(brake_channels.fit_channels(rows, vehicle, profile))
        report.update(version='brake-channels-1', channel_study={
            'alignment': alignment, 'required': required, 'release_drop': brake_channels.RELEASE_DROP,
            'zone_centers_pct': centers, 'zone_width_pct': brake_channels.ZONE_WIDTH_PCT,
            'overlap_support': support,
            'rolling_coverage': brake_channels.rolling_coverage(data, records[0]['laps'], alignment['sample_interval_s']),
            'hold_s': brake_channels.RELEASE_HOLD_S, 'pressure_scale_bar': brake_channels.PRESSURE_SCALE_BAR,
            'training': brake_channels.report_windows(rows)})
        report['assumptions'].extend([
            'Five additional cases refit full-window gain. Aligned pedal uses a training-only sample lag.',
            'Line uses mean recorded pressure. Factor multiplies demand by the logged BrakeABScutPct.',
            'Pressure and ABS are diagnostic inputs. Their errors are not forward prediction accuracy.',
            'Wheel-speed differences are descriptive. No effective radius or contact-patch slip estimate.'])
    for record in records[1:]:
        data, windows = load_record(record, directory, required_channels=required)
        rows, rejected = prepare(data, windows, record['laps'], profile)
        if channel_study:
            rows = brake_channels.prepare_channels(rows, rejected)
            brake_channels.apply_alignment(rows, alignment)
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
            if 'brake_limit' in model:
                low, high = settings['training_speed_range_m_s']
                variants[key]['limited_windows'] = sum(r['limited_s'] > 0 for r in result)
                variants[key]['outside_fit_speed'] = sum(r['min_predicted_m_s'] < low or r['max_predicted_m_s'] > high
                                                         for r in result)
                for control in ('full_gain', 'constant_limit'):
                    if key == control:
                        break
                    variants[key]['vs_'+control] = paired_errors(variants[control]['windows'], result,
                                                                names=(control, 'candidate'), include_trace=True)
                if key == 'speed_limit':
                    # Score on common, measured speed bands only after all predictions are complete.
                    variants[key]['by_measured_range'] = range_comparison(
                        rows, variants['constant_limit']['windows'], result, low, high)
            if key != 'original':
                variants[key]['vs_original'] = paired_errors(variants['original']['windows'], result,
                                                             names=('original', 'candidate'))
        result = {'recording': record['recording_sha256'], 'setup': record['setup_label'],
                  'session_group': record['session_group'], 'rejected': rejected, 'cases': variants}
        if channel_study:
            result['overlap_support'] = brake_channels.overlap_support(rows, centers)
            result['rolling_coverage'] = brake_channels.rolling_coverage(
                data, record['laps'], alignment['sample_interval_s'])
            brake_channels.compare_channels(variants, rows)
            result['channel_windows'] = brake_channels.report_windows(rows)
        report['evaluation'].append(result)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--fit', type=int, required=True)
    parser.add_argument('--evaluate', type=int, nargs='+', required=True)
    parser.add_argument('--grade-from', type=int)
    studies = parser.add_mutually_exclusive_group()
    studies.add_argument('--channel-study', action='store_true', help='Diagnose pressure, ABS, overlap and release.')
    studies.add_argument('--speed-study', action='store_true', help='Compare full-window gain and braking ceilings.')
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
    report = build_report([records[i-1] for i in selected], args.recordings, geometry,
                          speed_study=args.speed_study, channel_study=args.channel_study)
    payload = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as out:
        out.write(payload+'\n')
    print('Development only. Session separation:', report['session_relation'])
    print('Training windows:', len(report['fit_windows']), 'Response:', report['models']['response'])
    for run in report['evaluation']:
        print(run['setup'], len(run['cases']['original']['windows']), 'scored,', len(run['rejected']), 'rejected')
        for key, case in run['cases'].items():
            if case['summary']:
                suffix = ' (recorded outputs required)' if report['models'][key].get('measured_output_required') else ''
                print(f"  {key}: median speed RMSE {case['median_speed_rmse_m_s']*3.6:.3f} km/h{suffix}")


if __name__ == '__main__':
    main()
