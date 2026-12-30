"""Brush V9. Compare declared force sensor responses on held-out maneuvers."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from brush_dynamic import Bank, COLUMNS
from brush_nonlinear import Carcass, replay
from brush_sensor import Channel, compare, instrument, schedule
from identification_study import TRUTH, demo
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from transient_study import read_trace


def sensor_demo(bank, sigma_n):
    """Two pairs of pure maneuvers at different epochs, then a changing-load reversal."""
    sensors = dict(shared=(Channel(1.5), Channel(1.5)),
                   split=(Channel(1), Channel(2)),
                   filtered=(Channel(1, 1.5), Channel(2, 3)),
                   drifting=(Channel(1, 1.5, 40), Channel(2, 3, 20)))
    runs, held = demo(bank)
    runs += [dict(r, speed_mps=np.full(25, v)) for r, v in zip(runs, (21., 25.))]
    starts = [0., 1., 20., 21., 30.]
    rng = np.random.default_rng(311)
    for i, run in enumerate([*runs, held]):
        ends, times, _ = schedule(run, starts[i], sensors)
        # Generate every logged sample including any initial relaxed rows.
        aligned = instrument(run, ends, times['drifting'], np.arange(len(ends)), sensors['drifting'])
        force = aligned['sensor'].observe(replay(bank, TRUTH, aligned, refinement=4)[0]['force_n'])
        if i < len(runs):
            force += rng.normal(0., sigma_n, force.shape)
        run['fx_n'], run['fy_n'] = force.T
    return runs, held, starts, sensors


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo', action='store_true')
    mode.add_argument('--train', nargs='+', type=Path)
    cli.add_argument('--evaluate', type=Path)
    cli.add_argument('--instruments', type=Path)
    cli.add_argument('--starts-s', nargs='+', type=float)
    cli.add_argument('--initial', type=float, nargs=4, required=True)
    cli.add_argument('--sigma-n', type=float, required=True)
    cli.add_argument('--factor', type=float, default=2.)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if any(bool(x) != bool(args.train) for x in (args.evaluate, args.starts_s, args.instruments)):
        cli.error('Use --train with --evaluate, --instruments and --starts-s together.')
    if not 0 < args.sigma_n < np.inf:
        cli.error('Supply positive finite force noise.')
    initial = Carcass(*args.initial)
    sweeps = read_archive(args.archive)
    banks = [Bank.from_sweeps(sweeps, i) for i in (1, 2)]
    if args.demo:
        training, evaluation, starts, sensors = sensor_demo(banks[0][0], args.sigma_n)
        source = dict(kind='synthetic', truth=asdict(TRUTH), instrument='drifting',
                      generator_repeat=1, seed=311)
    else:
        training = [read_trace(p, columns=COLUMNS) for p in args.train]
        evaluation = read_trace(args.evaluate, columns=COLUMNS)
        starts = args.starts_s
        config = json.loads(args.instruments.read_text(encoding='utf8'))
        sensors = {name: tuple(Channel(**c) for c in pair) for name, pair in config.items()}
        source = dict(kind='external', input_sha256=[sha256(p.read_bytes()).hexdigest()
                                                   for p in [*args.train, args.evaluate, args.instruments]])
    results = []
    for repeat, (bank, runs) in enumerate(banks, 1):
        result = compare(bank, training, evaluation, starts, sensors, initial, args.sigma_n, factor=args.factor)
        results.append(dict(repeat=repeat, pure_runs=runs, **result))
        print('Repeat', repeat, result['candidate'], result['flags'])
    payload = dict(version='brush-v9-1', source=DOI, license=LICENSE, sha256=SHA256,
                   attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                   scope='Candidate comparison only. Channels ordered Fx, Fy. Errors conditional on declared '
                         'sensors and independent post-filter noise. No physical calibration.',
                   initial=asdict(initial), bound_factor=args.factor, starts_s=starts,
                   force_sigma_n=args.sigma_n, provenance=source, results=results)
    encoded = json.dumps(payload, allow_nan=False, indent=2)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')


if __name__ == '__main__':
    main()
