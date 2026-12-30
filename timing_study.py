"""Fit Brush V8 with a shared force clock offset and explicit measurement noise."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from brush_dynamic import Bank, COLUMNS
from brush_identification import NAMES
from brush_nonlinear import Carcass, replay
from brush_timing import align, profile
from identification_study import TRUTH, demo
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from transient_study import read_trace


def delayed_demo(bank, sigma_n):
    """Reproduce the V7 one-row delay, now with noise and a separate irregular trace."""
    runs, other = demo(bank)
    rng = np.random.default_rng(310)
    for run in runs:
        for key in ('fx_n', 'fy_n'):
            run[key] = np.r_[0., run[key][:-1]] + rng.normal(0., sigma_n, len(run[key]))
    # The evaluation intervals exceed the injected offset, so no padding is needed.
    delayed = align(other, np.arange(len(other['dt_s'])), 2.)
    trace, _ = replay(bank, TRUTH, delayed, refinement=4)
    other['fx_n'], other['fy_n'] = trace['force_n'][delayed['sample_rows']].T
    return runs, other


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true')
    mode.add_argument('--train', nargs='+', type=Path)
    cli.add_argument('--evaluate', type=Path)
    cli.add_argument('--initial', type=float, nargs=4, required=True, metavar=('A', 'CX', 'CY', 'TAU'))
    cli.add_argument('--factor', type=float, default=2.)
    cli.add_argument('--offsets-ms', type=float, nargs='+', required=True)
    cli.add_argument('--sigma-n', type=float, required=True)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if bool(args.train) != bool(args.evaluate):
        cli.error('Provide --evaluate with --train only.')
    initial = Carcass(*args.initial)
    sweeps = read_archive(args.archive)
    banks = [Bank.from_sweeps(sweeps, i) for i in (1, 2)]
    if args.demo:
        training, evaluation = delayed_demo(banks[0][0], args.sigma_n)
        provenance = dict(kind='synthetic', generator_repeat=1, truth=asdict(TRUTH),
                          offset_ms=2., training_noise_seed=310, evaluation_input='examples/brush-load.csv')
    else:
        training = [read_trace(p, columns=COLUMNS) for p in args.train]
        evaluation = read_trace(args.evaluate, columns=COLUMNS)
        provenance = dict(kind='external', training_sha256=[sha256(p.read_bytes()).hexdigest() for p in args.train],
                          evaluation_sha256=sha256(args.evaluate.read_bytes()).hexdigest())
    results = []
    for repeat, (bank, runs) in enumerate(banks, 1):
        result = profile(bank, training, evaluation, initial, args.offsets_ms, args.sigma_n, factor=args.factor)
        results.append(dict(repeat=repeat, pure_runs=runs, **result))
        print('Repeat', repeat, 'candidate ms', result['candidate_ms'], 'flags', result['flags'])
    payload = dict(version='brush-v8-1', source=DOI, license=LICENSE, sha256=SHA256,
                   attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                   scope='Positive offset means forces logged late. Conditional local errors assume independent '
                         'equal-variance force noise. No physical calibration or guaranteed timing precision.',
                   initial=asdict(initial), bound_factor=args.factor, parameter_order=NAMES,
                   force_sigma_n=args.sigma_n, provenance=provenance, results=results)
    encoded = json.dumps(payload, indent=2, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')


if __name__ == '__main__':
    main()
