"""Brush V13. Blind solver diagnostics and independent synthetic checks of asymmetric bands."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path

import numpy as np

from brush_coverage import INITIAL, freeze, summarize, trial, widths
from brush_dynamic import Bank
from brush_identification import NAMES, PROBE, _observed, _predict, identify
from brush_nonlinear import Carcass
from identification_study import TRUTH
from kit_tydex import DOI, LICENSE, SHA256, read_archive


def diagnose(bank, runs, fit, trace, common):
    """Training only. Change one numerical choice at a time. Never replace the original fit."""
    model = Carcass(**fit['parameters'])
    grids = [2*np.maximum(_predict(bank, model, r)[1], _predict(bank, INITIAL, r)[1]) for r in runs]
    locked = [dict(r, fit_steps=g) for r,g in zip(runs, grids)]

    def score(m):
        # Check both points on the same finer integration grid.
        err = np.vstack([_predict(bank, m, r, 2*g)[0]-_observed(r) for r,g in zip(runs, grids)])
        return float(np.sqrt(np.mean(np.sum(err**2, axis=1))))

    original = score(model)
    retries = {}
    for label, data, probe in [('smaller_probe',runs,PROBE/10), ('fixed_grid',locked,PROBE),
                               ('both',locked,PROBE/10)]:
        try:
            alt = identify(bank, data, INITIAL, pooled=True, probe=probe)
            check = score(Carcass(**alt['parameters']))
            retries[label] = dict(stop=alt['stop'], interior=alt['interior_solution'], fine_rmse_n=check,
                                  delta_n=check-original, parameters=alt['parameters'])
        except ValueError as exc:
            retries[label] = dict(stop=str(exc), interior=False)
    return dict(shared_us_ppm=common.tolist(), original=fit, trace=trace, fine_rmse_n=original, retries=retries)


def bands(errors):
    """Central signed, finite-sample order statistics at each point, for exchangeable draws."""
    n = len(errors)
    k = (n+1)//40
    if k < 1 or not np.isfinite(errors).all():
        raise ValueError('Need at least 39 accepted finite calibration trials.')
    ordered = np.sort(errors, axis=0)
    return ordered[k-1], ordered[-k], k


def assess(errors, low, high):
    if (len(errors) < 2 or not np.isfinite(errors).all() or np.shape(low) != errors.shape[1:]
            or np.shape(high) != errors.shape[1:] or not np.isfinite([low, high]).all() or np.any(low > high)):
        raise ValueError('Need finite evaluation draws and ordered limits.')
    # Error is prediction minus truth. True response limits are prediction - high, prediction - low.
    within = (errors >= low) & (errors <= high)
    hits = within.reshape(len(errors), -1, errors.shape[-1]).mean(axis=1)
    width = (high-low).reshape(-1, errors.shape[-1])
    return dict(fraction=hits.mean(axis=0).tolist(), mc_se=(hits.std(axis=0, ddof=1)/np.sqrt(len(hits))).tolist(),
                mean_width=width.mean(axis=0).tolist(), error_low=low.tolist(), error_high=high.tolist())


def compare_bands(calibration, evaluation, truth, budget):
    valid = [[r for r in rows if 'blocked' not in r] for rows in (calibration,evaluation)]
    if len(valid[0]) < 39 or len(valid[1]) < 2:
        return dict(status='insufficient', accepted=list(map(len, valid)))
    out = dict(status='scored', accepted=list(map(len, valid)))
    for key, field, target in [('parameters','parameter_sd',[getattr(TRUTH,k) for k in NAMES]),
                               ('force','prediction_sd_n',truth)]:
        train, test = [np.array([r[key] for r in rows])-target for rows in valid]
        low, high, rank = bands(train)
        half = 1.96*widths(budget, field)['joint']
        out[key] = dict(rank=rank, nonlinear=assess(test, low, high), local=assess(test, -half, half))
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    cli.add_argument('--trials', type=int, default=96)
    cli.add_argument('--workers', type=int, default=1)
    cli.add_argument('--seed', type=int, default=12001)
    cli.add_argument('--shared-clock-sd', type=float, nargs=2, default=[50.,3.])
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if (args.trials < 39 or args.seed < 0 or args.workers < 1 or args.output.exists()
            or not all(0 <= v < np.inf for v in args.shared_clock_sd)):
        cli.error('Use a new output, at least 39 trials, positive workers, nonnegative seed and finite clock SDs.')
    bank = Bank.from_sweeps(read_archive(args.archive), 1)[0]
    context, truth, budget = freeze(bank, args.shared_clock_sd)
    report = dict(version='brush-v13-1', source=DOI, sha256=SHA256, license=LICENSE,
                  attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                  scope='Synthetic repeat 1. Conditional on original fit acceptance. Diagnostic retries excluded.',
                  seed=args.seed, trials_per_batch=args.trials, shared_us_ppm=args.shared_clock_sd,
                  parameter_order=list(NAMES), axes=['fx','fy'], evaluation_rows=budget['evaluation_rows'])
    seeds = np.random.SeedSequence(args.seed).spawn(2*args.trials)
    batches = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        work = partial(trial, context=context, shared=args.shared_clock_sd, diagnose=diagnose)
        for j, label in enumerate(('calibration','evaluation')):
            start = j*args.trials
            batch = list(pool.map(work, seeds[start:start+args.trials]))
            report[label] = summarize(batch, truth, budget)
            report[label]['failures'] = [dict(child_index=start+i, **r) for i,r in enumerate(batch) if 'blocked' in r]
            print(label, report[label]['accepted'], report[label]['blocked'], flush=True)
            batches.append(batch)
    report['comparison'] = compare_bands(*batches, truth, budget)
    encoded = json.dumps(report, allow_nan=False, indent=2)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')


if __name__ == '__main__':
    main()
