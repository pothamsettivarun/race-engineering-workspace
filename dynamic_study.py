"""Run Brush V5 against a separate variable-load trace, with optional pure training runs."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from brush_dynamic import Bank, COLUMNS, identify
from brush_transient import Relaxation
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from transient_study import read_trace, score


def study(sweeps, inputs, repeat, *, lengths=None, training=None, grid=None):
    if (lengths is None) == (training is None):
        raise ValueError('Supply either lengths or a pair of independent training runs.')
    bank, runs = Bank.from_sweeps(sweeps, repeat)
    profiles = []
    if training is not None:
        if len(training) != 2:
            raise ValueError('One pure training run per axis required.')
        if grid is None:
            grid = np.geomspace(.01, 5., 101)
        for i, train in enumerate(training):
            if all(np.array_equal(train[k], inputs[k]) for k in COLUMNS):
                raise ValueError('Reused training inputs in evaluation.')
            profiles.append(identify(bank, train, i, grid))
        lengths = Relaxation(*(p['length_m'] for p in profiles))
    trace, final = bank.replay(lengths, inputs)
    return dict(version='brush-v5-1', source=DOI, license=LICENSE, sha256=SHA256,
                attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                scope='Interpolated static forces, prescribed load, constant slip lengths. '
                      'Zero initial slip. No iRacing calibration or contact loss.',
                repeat=repeat, pure_runs=runs, bank=asdict(bank), lengths=asdict(lengths),
                training=profiles, scores=score(inputs, trace), final=asdict(final),
                inputs={k: np.asarray(v).tolist() for k, v in inputs.items()},
                trace={k: v.tolist() for k, v in trace.items()})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    cli.add_argument('intervals', type=Path)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument('--lengths-m', type=float, nargs=2, metavar=('LONG', 'LAT'))
    group.add_argument('--train', type=Path, nargs=2, metavar=('LONG_CSV', 'LAT_CSV'))
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    inputs = read_trace(args.intervals, columns=COLUMNS)
    training = [read_trace(p, columns=COLUMNS) for p in args.train] if args.train else None
    lengths = Relaxation(*args.lengths_m) if args.lengths_m else None
    sweeps = read_archive(args.archive)
    results = [study(sweeps, inputs, i, lengths=lengths, training=training) for i in (1, 2)]
    payload = dict(evaluation_sha256=sha256(args.intervals.read_bytes()).hexdigest(),
                   training_sha256=[sha256(p.read_bytes()).hexdigest() for p in args.train or []],
                   results=results)
    encoded = json.dumps(payload, indent=2, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')
    for r in results:
        print('Repeat', r['repeat'], r['lengths'], r['scores'] or 'No evaluation force observations.')


if __name__ == '__main__':
    main()
