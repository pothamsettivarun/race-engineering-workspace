"""Compare nonlinear carcass and patch dynamics with fixed-length Brush V5."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from brush_dynamic import Bank, COLUMNS
from brush_nonlinear import Carcass, replay
from brush_transient import Relaxation
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from transient_study import read_trace, score


def study(sweeps, inputs, repeat, model, lengths):
    bank, runs = Bank.from_sweeps(sweeps, repeat)
    fixed, _ = bank.replay(lengths, inputs)
    coarse, _ = replay(bank, model, inputs)
    fine, final = replay(bank, model, inputs, refinement=2)
    error = np.linalg.norm(fine['force_n']-coarse['force_n'], axis=1)
    # Score once the predictions are frozen. Report the fine solution.
    scores = score(inputs, fine)
    if scores:
        scores['v5_force_n'] = score(inputs, fixed)['force_n']
    return dict(repeat=repeat, pure_runs=runs, bank=asdict(bank), scores=scores,
                max_step_halving_delta_n=float(np.max(error)),
                final=asdict(final), v5_force_n=fixed['force_n'].tolist(),
                trace={key: v.tolist() for key, v in fine.items()})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    cli.add_argument('intervals', type=Path)
    cli.add_argument('--half-patch-m', type=float, required=True)
    cli.add_argument('--stiffness-n-m', type=float, nargs=2, metavar=('LONG', 'LAT'), required=True)
    cli.add_argument('--damping-time-s', type=float, required=True)
    cli.add_argument('--v5-lengths-m', type=float, nargs=2, metavar=('LONG', 'LAT'), required=True)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    inputs = read_trace(args.intervals, columns=COLUMNS)
    model = Carcass(args.half_patch_m, *args.stiffness_n_m, args.damping_time_s)
    lengths = Relaxation(*args.v5_lengths_m)
    sweeps = read_archive(args.archive)
    results = [study(sweeps, inputs, i, model, lengths) for i in (1, 2)]
    payload = dict(version='brush-v6-1', source=DOI, license=LICENSE, sha256=SHA256,
                   attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                   scope='Illustrative uncalibrated dynamics. Starts relaxed. Prescribed load, constant '
                         'half-patch, stiffnesses and damping time. No iRacing calibration.',
                   evaluation_sha256=sha256(args.intervals.read_bytes()).hexdigest(),
                   model=asdict(model), v5_lengths=asdict(lengths),
                   inputs={k: v.tolist() for k, v in inputs.items()}, results=results)
    encoded = json.dumps(payload, indent=2, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')
    for r in results:
        print('Repeat', r['repeat'], 'max step-halving change (N)', r['max_step_halving_delta_n'],
              r['scores'] or 'No force observations.')


if __name__ == '__main__':
    main()
