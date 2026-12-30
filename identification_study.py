"""Fit Brush V6 dynamics and compare local sensitivity across independent maneuvers."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from brush_dynamic import Bank, COLUMNS
from brush_identification import NAMES, PROBE, RANK_TOL, study
from brush_nonlinear import Carcass, replay
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from transient_study import read_trace


TRUTH = Carcass(.08, 300000., 180000., .01)


def demo(bank):
    """Two pure probes and a separate changing-load reversal, all synthetic."""
    def observe(x):
        force = replay(bank, TRUTH, x, refinement=4)[0]['force_n']
        return dict(x, fx_n=force[:, 0], fy_n=force[:, 1])

    command = np.repeat([0., 1., 0., -1., 0.], 5)
    training = [observe(dict(dt_s=np.full(25, .002), speed_mps=np.full(25, speed),
                             load_n=np.full(25, 4000.), kappa=command*k, angle_deg=command*a))
                for speed, k, a in [(15., .025, 0.), (30., 0., 2.)]]
    evaluation = read_trace(Path(__file__).parent/'examples'/'brush-load.csv', columns=COLUMNS)
    return training, observe(evaluation)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true')
    mode.add_argument('--train', nargs='+', type=Path)
    cli.add_argument('--evaluate', type=Path)
    cli.add_argument('--initial', type=float, nargs=4, required=True, metavar=('A', 'CX', 'CY', 'TAU'))
    cli.add_argument('--factor', type=float, default=2.)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if bool(args.train) != bool(args.evaluate):
        cli.error('Use --evaluate with --train only. The demo has its own independent evaluation.')
    initial = Carcass(*args.initial)
    sweeps = read_archive(args.archive)
    banks = [Bank.from_sweeps(sweeps, i) for i in (1, 2)]
    if args.demo:
        training, evaluation = demo(banks[0][0])
        provenance = dict(kind='synthetic', generator_repeat=1, truth=asdict(TRUTH),
                          evaluation_input='examples/brush-load.csv')
    else:
        training = [read_trace(p, columns=COLUMNS) for p in args.train]
        evaluation = read_trace(args.evaluate, columns=COLUMNS)
        provenance = dict(kind='external', training_sha256=[sha256(p.read_bytes()).hexdigest() for p in args.train],
                          evaluation_sha256=sha256(args.evaluate.read_bytes()).hexdigest())
    results = []
    for repeat, (bank, runs) in enumerate(banks, 1):
        result = study(bank, training, evaluation, initial, factor=args.factor)
        results.append(dict(repeat=repeat, pure_runs=runs, **result))
        fit = result['fit']
        print('Repeat', repeat, fit['stop'], 'boundaries', fit['at_bounds'], fit['parameters'])
    payload = dict(version='brush-v7-1', source=DOI, license=LICENSE, sha256=SHA256,
                   attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                   scope='Local sensitivity only. No uncertainty bound, tire validation or iRacing calibration.',
                   provenance=provenance, initial=asdict(initial), bound_factor=args.factor,
                   parameter_order=NAMES, log_step=PROBE, relative_rank_tolerance=RANK_TOL, results=results)
    encoded = json.dumps(payload, indent=2, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')


if __name__ == '__main__':
    main()
