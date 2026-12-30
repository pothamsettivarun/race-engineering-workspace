"""Offline Brush V4 replay with explicit rolling intervals and relaxation lengths."""
import argparse
import csv
from dataclasses import asdict, replace
import json
from pathlib import Path

import numpy as np

from brush_load import Anchor, transfer
from brush_transient import Relaxation, replay
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from tire_bench import axis


INPUTS = ['dt_s', 'speed_mps', 'kappa', 'angle_deg']
FORCES = ['fx_n', 'fy_n']


def read_trace(path, *, columns=INPUTS):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        fields = next(reader, None)
        if fields not in (columns, columns+FORCES):
            raise ValueError(f"Use {','.join(columns)} with optional fx_n,fy_n.")
        rows = [list(map(float, row)) for row in reader]
    if not rows or any(len(r) != len(fields) for r in rows) or not np.isfinite(rows).all():
        raise ValueError('Expected complete, finite rolling intervals.')
    return dict(zip(fields, np.asarray(rows).T))


def fit(sweeps, load, repeat):
    if repeat not in (1, 2):
        raise ValueError('Choose pure repeat 1 or 2.')
    pure = sorted((s for s in sweeps if s.kind in ('LONG', 'SIDE') and not s.camber_deg),
                  key=lambda s: s.run)
    loads = sorted({s.load_n for s in pure})
    if not loads or not loads[0] <= load <= loads[-1]:
        raise ValueError('No load extrapolation in transient replay.')
    sources = sorted({max(n for n in loads if n <= load), min(n for n in loads if n >= load)})
    fits, runs = [], []
    for n in sources:
        branches = {}
        for d in (-1, 0, 1):
            curves = [s for s in pure if s.load_n == n and s.direction == d]
            if len(curves) != 2:
                raise ValueError('Missing paired pure curves.')
            s = curves[repeat-1]
            branches[d] = axis(s)
            runs.append(s.run)
        fits.append([Anchor.fit(n, d, branches[d], branches[0]) for d in (-1, 1)])
    if len(fits) == 1:
        return fits[0], runs
    result = []
    for low, high in zip(*fits):
        cases, near, _ = transfer(low, high, load)
        result.append(replace(near, brush=cases['brush_v3'], load_n=load))
    return result, runs


def study(sweeps, inputs, load, lengths, repeat):
    anchors, runs = fit(sweeps, load, repeat)
    trace, final = replay(*anchors, lengths, *(inputs[k] for k in INPUTS))
    scores = score(inputs, trace)
    return dict(version='brush-v4-1', source=DOI, license=LICENSE, sha256=SHA256,
                attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                scope='Uncalibrated relaxation lengths. Zero initial slip. Inputs held to interval end. '
                      'KIT supplies static curves only. No iRacing calibration.',
                load_n=load, lengths=asdict(lengths), repeat=repeat, pure_runs=runs,
                fits=[asdict(a) for a in anchors], final=asdict(final), scores=scores,
                inputs={k: v.tolist() for k, v in inputs.items()},
                trace={k: v.tolist() for k, v in trace.items()})


def score(inputs, trace):
    scores = {}
    if all(key in inputs for key in FORCES):
        observed = np.column_stack([inputs[k] for k in FORCES])
        for key in ('steady_force_n', 'force_n'):
            error = trace[key]-observed
            scores[key] = dict(axis_rmse_n=np.sqrt(np.mean(error**2, axis=0)).tolist(),
                               vector_rmse_n=float(np.sqrt(np.mean(np.sum(error**2, axis=1)))))
    return scores


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    cli.add_argument('intervals', type=Path)
    cli.add_argument('--load-n', type=float, required=True)
    cli.add_argument('--lengths-m', type=float, nargs=2, metavar=('LONG', 'LAT'), required=True)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    inputs = read_trace(args.intervals)
    lengths = Relaxation(*args.lengths_m)
    sweeps = read_archive(args.archive)
    results = [study(sweeps, inputs, args.load_n, lengths, i) for i in (1, 2)]
    payload = json.dumps(results, indent=2, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(payload+'\n')
    print(f"{len(inputs['dt_s'])} intervals, two pure repeats. No automatic length fitting.")
    for result in results:
        print('Repeat', result['repeat'], result['scores'] or 'No force observations supplied.')


if __name__ == '__main__':
    main()
