"""Replay braking with predicted wheel states. Development data only, on a flat road."""
import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
from statistics import median

import numpy as np

from brake_balance import distribution, pressure_study
import brake_channels as channels
from brake_response import prepare, replay
from maneuver_replay import check_split, crossing_distance, fit, load_record, paired_errors
from wheel_dynamics import G, Parameters, simulate


def score(row, vehicle, model, params, controller, step):
    v, t = row['speed'], row['t']
    pedal = row['channels']['inputs']['aligned_pedal']
    output = simulate(t, pedal, v[0], model['brake_m_s2'], params=params, controller=controller,
                      drag_per_m=vehicle['drag_per_m'], roll_m_s2=vehicle['roll_m_s2'], max_step_s=step)
    speed, front, rear, distance, front_scale, rear_scale = output.pop('states').T
    # The observations below are used exclusively to measure residuals.
    w = row['window']
    sl = slice(w['start'], w['stop'])
    data = row['samples']
    observed_distance = np.r_[0., np.cumsum((v[:-1]+v[1:])*.5*np.diff(t))]
    actual = crossing_distance(v, observed_distance, v[0]-10.)
    predicted = crossing_distance(speed, distance, v[0]-10.)
    reduced = np.minimum(front_scale, rear_scale) < 1-1e-9
    observed = data['BrakeABSactive'][sl].astype(bool)
    def rms(x):
        return float(np.sqrt(np.mean(x**2)))
    def axle(prefixes, prediction):
        mean_speed = sum(data[p+'speed'][sl].astype(float) for p in prefixes)/2
        return rms(prediction-mean_speed)
    return {**w, **output, 'predicted_end_m_s': float(speed[-1]),
            'speed_rmse_m_s': rms(speed-v), 'end_speed_error_m_s': float(speed[-1]-v[-1]),
            'front_speed_rmse_m_s': axle(('LF','RF'), front), 'rear_speed_rmse_m_s': axle(('LR','RR'), rear),
            'end_distance_error_m': float(distance[-1]-observed_distance[-1]),
            'drop_error_m': None if predicted is None or actual is None else predicted-actual,
            'samples': len(t), 'reduced': int(reduced.sum()), 'abs_observed': int(observed.sum()),
            'both': int((reduced & observed).sum()),
            'front_reduced': int((front_scale < 1-1e-9).sum()),
            'rear_reduced': int((rear_scale < 1-1e-9).sum()),
            'flag_without_reduction': int((observed & ~reduced).sum()),
            'reduction_without_flag': int((reduced & ~observed).sum())}


def summary(windows):
    if not windows:
        return None
    counts = ('samples', 'abs_observed', 'reduced', 'both', 'front_reduced', 'rear_reduced',
              'flag_without_reduction', 'reduction_without_flag')
    totals = {k: sum(w[k] for w in windows) for k in counts}
    return {**totals, 'count': len(windows),
            'median_speed_rmse_m_s': median(w['speed_rmse_m_s'] for w in windows),
            'median_abs_end_m_s': median(abs(w['end_speed_error_m_s']) for w in windows),
            'median_front_rmse_m_s': median(w['front_speed_rmse_m_s'] for w in windows),
            'median_rear_rmse_m_s': median(w['rear_speed_rmse_m_s'] for w in windows),
            'locked_windows': sum(w['front_lock_s']+w['rear_lock_s'] > 0 for w in windows),
            'max_abs_energy_residual_j_kg': max(abs(w['energy_residual_j_kg']) for w in windows)}


def evaluate(rows, vehicle, model, params, rejected, scenarios=None):
    # Isolate load distribution and total vertical force without tuning to evaluation errors.
    aero = replace(params, downforce_at_60_g=.30)
    variants = {'uncontrolled': (params, False, .00025), 'controlled': (params, True, .00025),
                'finer': (params, True, .000125),
                'no_transfer': (replace(params, height_over_wheelbase=0.), True, .00025),
                'aero': (aero, True, .00025),
                'aero_no_transfer': (replace(aero, height_over_wheelbase=0.), True, .00025),
                'lower_mu': (replace(params, peak_mu=.9*params.peak_mu), True, .00025),
                'higher_mu': (replace(params, peak_mu=1.1*params.peak_mu), True, .00025)}
    for name, scenario in (scenarios or {}).items():
        for prefix, base in [('', params), ('aero_', aero)]:
            variants[prefix+name] = (replace(base, front_brake=scenario['front_brake']), True, .00025)
    baseline = []
    cases = {key: {'parameters': asdict(p), 'controller': active, 'step_s': step, 'windows': []}
             for key, (p, active, step) in variants.items()}
    for row in rows:
        try:
            values = {k: score(row, vehicle, model, *options) for k, options in variants.items()}
        except ValueError as exc:
            rejected.append({**row['window'], 'reason': str(exc)})
            continue
        baseline.append(replay(row, vehicle, None, model))
        for key, value in values.items():
            cases[key]['windows'].append(value)
    for key, case in cases.items():
        windows = case['windows']
        case['summary'] = summary(windows)
        case['vs_aligned_pedal'] = paired_errors(baseline, windows, names=('aligned_pedal', key), include_trace=True)
        if scenarios and 'gain_' in key:
            p = variants[key][0]
            case['static_at_60_m_s_1g'] = distribution(p, 60., G)
            if key.startswith('aero_'):
                case['vs_aero'] = paired_errors(cases['aero']['windows'], windows,
                                               names=('aero', key), include_trace=True)
        if key != 'controlled':
            case['vs_controlled'] = paired_errors(cases['controlled']['windows'], windows,
                                                  names=('controlled', key), include_trace=True)
    differences = [abs(a['predicted_end_m_s']-b['predicted_end_m_s'])
                   for a,b in zip(cases['controlled']['windows'], cases['finer']['windows'], strict=True)]
    return {'aligned_pedal': baseline, 'cases': cases,
            'max_step_change_end_m_s': max(differences, default=None), 'rejected': rejected}


def build_report(records, directory, params=Parameters(), *, balance_study=False):
    relation = check_split(records)
    def load(record):
        data, windows = load_record(record, directory, required_channels=channels.REQUIRED)
        rows, rejected = prepare(data, windows, record['laps'], None)
        return data, windows, channels.prepare_channels(rows, rejected), rejected

    data, windows, rows, rejected = load(records[0])
    vehicle, _ = fit(data, windows)
    alignment = channels.fit_alignment(rows)
    channels.apply_alignment(rows, alignment)
    model = channels.fit_channels(rows, vehicle, None)['aligned_pedal']
    report = {'version': 'wheel-study-1', 'scope': 'uncalibrated development experiment',
              'session_relation': relation, 'fit_recording': records[0]['recording_sha256'],
              'identity': {k: records[0][k] for k in ('car_id','track_id','configuration','build','analysis')},
              'fit_windows': [r['window'] for r in rows], 'fit_rejected': rejected, 'alignment': alignment,
              'vehicle': vehicle, 'model': model, 'evaluation': [],
              'assumptions': ['Axles start rolling freely at the initial recorded speed, even mid-braking.',
                              'Flat road. No drive torque, lateral force or individual wheel differences. Only aero variants add downforce.',
                              'Fitted pedal gain is a brake demand proxy. Load transfer and tire parameters assumed.',
                              'Model reduction and recorded ABS flags may have different thresholds.',
                              'No logged wheel speed, ABS state or pressure enters forward integration.']}
    scenarios = None
    if balance_study:
        study = pressure_study(np.concatenate([channels.measured_lines(r) for r in rows]),
                               alignment['selected']['bar_per_unit'])
        report['balance_study'] = study
        scenarios = study['scenarios']
        report['assumptions'].extend([
            'Only training pressures determine the line ratio. Relative axle force gains are illustrative.',
            'Total pedal gain stays fixed. Static diagnostics ignore wheel inertia, modulation and resistance.'])
    for record in records[1:]:
        _, _, rows, rejected = load(record)
        channels.apply_alignment(rows, alignment)
        report['evaluation'].append({'recording': record['recording_sha256'], 'setup': record['setup_label'],
                                     **evaluate(rows, vehicle, model, params, rejected, scenarios)})
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('inventory', type=Path)
    cli.add_argument('--fit', required=True, type=int)
    cli.add_argument('--evaluate', required=True, nargs='+', type=int)
    cli.add_argument('--recordings', type=Path, default=Path('data/recordings'))
    cli.add_argument('--output', type=Path, required=True)
    cli.add_argument('--balance-study', action='store_true',
                     help='Check pressure independence and replay fixed axle force gain ratios.')
    args = cli.parse_args()
    data = json.loads(args.inventory.read_text(encoding='utf8'))
    indices = [args.fit, *args.evaluate]
    if data.get('schema') != 'calibration-2' or not all(1 <= i <= len(data['records']) for i in indices):
        cli.error('Use an up-to-date calibration inventory and one-based recording numbers.')
    if args.output.exists():
        cli.error('Choose a new output path.')
    report = build_report([data['records'][i-1] for i in indices], args.recordings,
                          balance_study=args.balance_study)
    payload = json.dumps(report, indent=2, allow_nan=False, sort_keys=True)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(payload+'\n')
    print(report['scope'], 'Session separation:', report['session_relation'])
    if args.balance_study:
        print('Training pressure singular ratio:', report['balance_study']['normalized_singular_ratio'])
    for run in report['evaluation']:
        print(run['setup'], len(run['aligned_pedal']), 'scored,', len(run['rejected']), 'rejected')
        for key, case in run['cases'].items():
            if case['summary']:
                result = case['summary']
                print(key, round(3.6*result['median_speed_rmse_m_s'], 3), 'km/h median speed RMSE,',
                      result['both'], 'of', result['abs_observed'], 'flagged samples with modeled reduction')


if __name__ == '__main__':
    main()
