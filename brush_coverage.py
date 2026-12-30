"""Brush V12. Repeated synthetic calibrations and tire refits against frozen local errors."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import partial
import json
from pathlib import Path

import numpy as np

from brush_calibration import calibrate, study
from brush_dynamic import Bank
from brush_identification import NAMES, _predict, identify
from brush_nonlinear import Carcass
from brush_sensor import Channel
from brush_uncertainty import _aligned, propagate
from calibration_study import bench_demo
from identification_study import TRUTH
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from sensor_study import sensor_demo

INITIAL = Carcass(.10, 240000, 220000, .014)
SIGMA_N = 10.
MARKER_US, STEP = 2., .002
LIMITS = (15., .01)
AXES = ('fx', 'fy')


def bench(pair, rng=None, common=(0., 0.)):
    """Each bench capture shares one reference error, absent from the actual logged forces."""
    records = bench_demo()
    for axis, c in zip(AXES, pair):
        for key, rows in records[axis].items():
            for row in rows:
                t = row[0]
                z = 0. if rng is None else rng.normal()
                if key.startswith('clock'):
                    row[1] = t+c.delay_ms*.001+1e-6*(t*(c.drift_ppm+common[1])+common[0]+MARKER_US*z)
                else:
                    row[1] = -np.expm1(-t/c.filter_ms)+STEP*z
    return records


def freeze(bank, shared):
    train, held, starts, sensors = sensor_demo(bank, 0.)
    pair = sensors['drifting']
    records = bench(pair)
    result = study(bank, train, held, starts, calibrate(records, *LIMITS), INITIAL, SIGMA_N, 20.)
    budget = propagate(bank, train, held, starts, records, result, INITIAL, MARKER_US, STEP,
                       shared_us=shared[0], shared_ppm=shared[1])
    if budget['status'] != 'local_estimate':
        raise ValueError(budget['reason'])
    comp = result['comparison']
    rows = [*comp['training_rows'], comp['evaluation_rows']]
    truth = np.column_stack([held[k] for k in ('fx_n', 'fy_n')])[rows[-1]]
    blind = {k:v for k,v in held.items() if k not in ('fx_n', 'fy_n')}
    return (bank, train, blind, starts, pair, rows), truth, budget


def trial(seed, context, shared, *, diagnose=None, predict=None):
    bank, clean, held, starts, pair, rows = context
    rng = np.random.default_rng(seed)
    common = rng.normal(size=2)*shared
    records = bench(pair, rng, common)
    calibration = calibrate(records, *LIMITS)
    flags = [a+'_'+f for a in AXES for f in calibration[a]['flags']]
    if flags:
        return dict(blocked=','.join(flags))
    channels = tuple(Channel(**calibration[a]['channel']) for a in AXES)
    train = [dict(r, **{k:r[k]+rng.normal(0., SIGMA_N, len(r[k])) for k in ('fx_n','fy_n')}) for r in clean]
    try:
        *runs, evaluation = _aligned([*train, held], starts, channels, rows)
    except ValueError as exc:
        return dict(blocked=str(exc))
    trace = [] if diagnose else None
    fit = identify(bank, runs, INITIAL, pooled=True, trace=trace)
    if not fit['interior_solution']:
        if diagnose:
            return dict(blocked=fit['stop'], diagnostic=diagnose(bank, runs, fit, trace, common))
        return dict(blocked=fit['stop'])
    if predict is not None:
        return predict(bank, Carcass(**fit['parameters']), channels, evaluation)
    predicted = _predict(bank, Carcass(**fit['parameters']), evaluation)[0]
    return dict(parameters=[fit['parameters'][k] for k in NAMES], force=predicted)


def widths(budget, key):
    """Rebuild both bands from the same refits, retaining cross-axis cancellation."""
    term = 'parameter_shift' if key == 'parameter_sd' else 'prediction_shift_n'
    variance = np.square(budget[key]['force_noise'])
    for name, effect in budget['effects'].items():
        if not name.startswith('shared_'):
            variance += np.square(effect[term])
    return dict(independent=np.sqrt(variance), joint=np.asarray(budget[key]['combined']))


def coverage(errors, sd):
    """Average pointwise hits within trial before estimating between-trial sampling error."""
    if len(errors) < 2 or not np.isfinite(errors).all() or not np.isfinite(sd).all() or (sd < 0).any():
        raise ValueError('Need two finite trials and finite nonnegative widths.')
    out = {}
    for multiple in (1., 1.96):
        hit = abs(errors) <= multiple*sd
        rate = hit.reshape(len(errors), -1, errors.shape[-1]).mean(axis=1)
        out[str(multiple)] = dict(fraction=rate.mean(axis=0).tolist(),
                                  mc_se=(rate.std(axis=0, ddof=1)/np.sqrt(len(rate))).tolist())
    return out


def summarize(draws, truth, budget):
    kept = [x for x in draws if 'blocked' not in x]
    result = dict(attempted=len(draws), accepted=len(kept),
                  blocked=dict(Counter(x['blocked'] for x in draws if 'blocked' in x)))
    if len(kept) < 2:
        return dict(result, status='insufficient')
    for key, field, target in [('parameters','parameter_sd',[getattr(TRUTH,k) for k in NAMES]),
                               ('force','prediction_sd_n',truth)]:
        error = np.asarray([x[key] for x in kept])-target
        flat = error.reshape(-1, error.shape[-1])
        result[key] = dict(bias=flat.mean(axis=0).tolist(), rmse=np.sqrt(np.mean(flat**2, axis=0)).tolist(),
                           **{k:coverage(error, sd) for k,sd in widths(budget, field).items()})
    return dict(result, status='scored')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    cli.add_argument('--trials', type=int, required=True)
    cli.add_argument('--shared-clock-sd', type=float, nargs=2, required=True, metavar=('US','PPM'))
    cli.add_argument('--seed', type=int, default=12001)
    cli.add_argument('--workers', type=int, default=1)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    shared = args.shared_clock_sd
    if (args.trials < 2 or args.workers < 1 or args.seed < 0 or not all(0 <= v < np.inf for v in shared)
            or not any(shared)):
        cli.error('Need two or more trials, positive workers, nonnegative seed and a finite nonzero clock budget.')
    if args.output.exists():
        cli.error('Use a new output file.')
    bank = Bank.from_sweeps(read_archive(args.archive), 1)[0]
    context, truth, budget = freeze(bank, shared)
    report = dict(version='brush-v12-coverage-1', source=DOI, license=LICENSE, sha256=SHA256,
                  attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                  scope='Matched synthetic repeat 1. Fixed local widths. Pointwise coverage conditional on acceptance.',
                  truth=asdict(TRUTH), initial=asdict(INITIAL), parameter_order=list(NAMES), axes=list(AXES),
                  force_sigma_n=SIGMA_N, bench_sd=[MARKER_US, STEP], limits=list(LIMITS), shared_us_ppm=shared,
                  seed=args.seed, evaluation_rows=budget['evaluation_rows'], budget=budget)
    seeds = np.random.SeedSequence(args.seed).spawn(args.trials)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for label, clock in [('independent', (0.,0.)), ('shared', shared)]:
            draws = list(pool.map(partial(trial, context=context, shared=clock), seeds))
            report[label] = summarize(draws, truth, budget)
            print(label, report[label]['accepted'], 'of', args.trials, flush=True)
    encoded = json.dumps(report, indent=2, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')


if __name__ == '__main__':
    main()
