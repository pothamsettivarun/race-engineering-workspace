"""Brush V10 through V12. Calibrate two force sensors from markers and step captures."""
import argparse
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from brush_calibration import calibrate, study
from brush_dynamic import Bank, COLUMNS
from brush_uncertainty import propagate
from brush_nonlinear import Carcass
from identification_study import TRUTH
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from sensor_study import sensor_demo
from transient_study import read_trace


def bench_demo():
    """Separate synthetic bench observations. No tire force enters calibration."""
    rng = np.random.default_rng(312)
    records = {}
    for axis, offset, ppm, tau in [('fx', .001, 40., 1.5), ('fy', .002, 20., 3.)]:
        def clock(t):
            return [[s, s*(1+ppm*1e-6)+offset+rng.normal(0., 2e-6)] for s in t]

        def step(t):
            return [[s, 1-np.exp(-s/tau)+rng.normal(0., .002)] for s in t]

        records[axis] = dict(clock_fit=clock([0, 8, 16, 24, 32]), clock_check=clock([4, 12, 20, 28]),
                             step_fit=step([.25, .5, 1, 1.5, 2, 3, 4, 6, 9, 12, 18]),
                             step_check=step([.3, .75, 1.25, 2.5, 5, 8, 15]))
    return records


def challenges(records, marker_us, step_fraction):
    broken = deepcopy(records)
    broken['fx']['clock_check'][-1][1] += .0002
    # Response of two identical cascaded poles, independently measured after the fit.
    broken['fy']['step_check'] = [[t, 1-(1+t/3)*np.exp(-t/3)] for t, _ in records['fy']['step_check']]
    return calibrate(broken, marker_us, step_fraction)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true')
    mode.add_argument('--train', nargs='+', type=Path)
    cli.add_argument('--evaluate', type=Path)
    cli.add_argument('--bench', type=Path)
    cli.add_argument('--starts-s', nargs='+', type=float)
    cli.add_argument('--initial', type=float, nargs=4, required=True)
    cli.add_argument('--sigma-n', type=float, required=True)
    cli.add_argument('--factor', type=float, default=2.)
    cli.add_argument('--marker-us', type=float, required=True)
    cli.add_argument('--step-fraction', type=float, required=True)
    cli.add_argument('--axis-n', type=float, required=True)
    cli.add_argument('--bench-sd', nargs=2, type=float, metavar=('MARKER_US', 'STEP_FRACTION'),
                     help='Enable V11 with independent per-reading standard uncertainties.')
    cli.add_argument('--shared-clock-sd', nargs=2, type=float, metavar=('OFFSET_US', 'RATE_PPM'),
                     help='V12 common bench time reference errors, additional to --bench-sd.')
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if any(bool(x) != bool(args.train) for x in (args.evaluate, args.starts_s, args.bench)):
        cli.error('Use --train with --evaluate, --bench and --starts-s together.')
    if not 0 < args.sigma_n < np.inf:
        cli.error('Supply positive finite force noise.')
    if args.bench_sd and not all(0 <= x < np.inf for x in args.bench_sd):
        cli.error('Supply finite nonnegative bench standard deviations.')
    if args.shared_clock_sd and (not args.bench_sd or not all(0 <= x < np.inf for x in args.shared_clock_sd)):
        cli.error('Supply --bench-sd and finite nonnegative shared clock standard deviations.')
    offset, rate = args.shared_clock_sd or (0., 0.)
    initial = Carcass(*args.initial)
    records = bench_demo() if args.demo else json.loads(args.bench.read_text(encoding='utf8'))
    limits = dict(marker_limit_us=args.marker_us, step_limit=args.step_fraction)
    calibration = calibrate(records, **limits)
    sweeps = read_archive(args.archive)
    banks = [Bank.from_sweeps(sweeps, i) for i in (1, 2)]
    if args.demo:
        training, evaluation, starts, sensors = sensor_demo(banks[0][0], args.sigma_n)
        source = dict(kind='synthetic', truth=asdict(TRUTH), channels=[asdict(c) for c in sensors['drifting']],
                      generator_repeat=1, force_seed=311, bench_seed=312,
                      fault_checks=challenges(records, args.marker_us, args.step_fraction))
    else:
        training = [read_trace(p, columns=COLUMNS) for p in args.train]
        evaluation = read_trace(args.evaluate, columns=COLUMNS)
        starts = args.starts_s
        source = dict(kind='external', input_sha256=[sha256(p.read_bytes()).hexdigest()
                                                   for p in [*args.train, args.evaluate, args.bench]])
    results = []
    for repeat, (bank, runs) in enumerate(banks, 1):
        result = study(bank, training, evaluation, starts, calibration, initial, args.sigma_n,
                       args.axis_n, factor=args.factor)
        if args.bench_sd:
            result['uncertainty'] = propagate(bank, training, evaluation, starts, records, result,
                                              initial, *args.bench_sd, factor=args.factor,
                                              shared_us=offset, shared_ppm=rate)
            print('Uncertainty', result['uncertainty']['status'], result['uncertainty'].get('reason', ''))
        results.append(dict(repeat=repeat, pure_runs=runs, **result))
        print('Repeat', repeat, result['status'], result['flags'])
    payload = dict(version='brush-v10-1', source=DOI, license=LICENSE, sha256=SHA256,
                   attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                   scope='Engineering limits only. Axis order Fx, Fy. Conditional errors exclude sensor uncertainty.',
                   initial=asdict(initial), bound_factor=args.factor, starts_s=starts, bench=records,
                   calibration=calibration, limits=dict(**limits, axis_limit_n=args.axis_n),
                   force_sigma_n=args.sigma_n, provenance=source, results=results)
    if args.bench_sd:
        payload.update(version='brush-v11-1', bench_sd=dict(marker_us=args.bench_sd[0],
                                                           step_fraction=args.bench_sd[1]),
                       scope='Local standard uncertainty in fitted parameters and predicted logged Fx, Fy. '
                             'Excludes systematic model discrepancy and new readout noise.')
    if args.shared_clock_sd:
        payload.update(version='brush-v12-1', shared_clock_sd=dict(offset_us=offset, rate_ppm=rate))
    encoded = json.dumps(payload, allow_nan=False, indent=2)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')


if __name__ == '__main__':
    main()
