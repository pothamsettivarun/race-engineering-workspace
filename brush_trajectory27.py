"""V27. Freeze static fits before two synthetic, out-of-family maneuvers."""
import argparse
import json
from math import fsum
from pathlib import Path

import numpy as np

from brush_braking import support
from brush_load import Anchor
from brush_recovery25 import bank, CASES, GRID, perturb, predict
from brush_sliding import predict as generator
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from tire_bench import axis
from wheel_work import Context, Sample, replay


SOURCES = ((1, 13), (3, 14), (5, 15), (7, 16))
TRAIN = np.array([[-.01, 3.], [-.07, 4.], [-.04, 3.]])
NOISE = .005
TAU_S = .04


def freeze(tables, readings):
    """Per-law grid indices and training winner. No trajectory input."""
    if (tables.ndim != 4 or tables.shape[2:] != TRAIN.shape or readings.ndim != 3
            or readings.shape[1:] != TRAIN.shape or not np.isfinite(tables).all()
            or not np.isfinite(readings).all()):
        raise ValueError('Expected three finite force pairs per fit and reading.')
    loss = ((tables[:, :, None] - readings)**2).sum(axis=(-1, -2))
    return loss.argmin(axis=1), loss.min(axis=1).argmin(axis=0)


def motion(label, hz=100):
    t = np.linspace(0., 2., 2*hz + 1)
    pulse = np.sin(np.pi*t/2)**2
    if label == 'braking':
        k, angle = -.015-.06*pulse, 1.5+.8*t
    elif label == 'turn_in':
        k, angle = -.065+.025*t, 1.5+3*pulse
    else:
        raise ValueError('Unknown maneuver.')
    return t, 38.-6*t, np.column_stack((k, angle))


def lag(t, force):
    """Synthetic first order response to piecewise linear equilibrium force."""
    if (t.ndim != 1 or not len(t) or force.shape != (len(t), 2) or
            not np.isfinite(t).all() or not np.isfinite(force).all() or np.any(np.diff(t) <= 0)):
        raise ValueError('Invalid time or force history.')
    out = force.astype(float).copy()
    for i, h in enumerate(np.diff(t)/TAU_S, 1):
        a = -np.expm1(-h)
        out[i] = out[i-1] + a*(force[i-1]-out[i-1]) + (1-a/h)*(force[i]-force[i-1])
    return out


def work(context, t, vx, commands, force, load):
    """Integrate relative work only. Synthetic radius cancels at prescribed slip."""
    samples = (Sample(context, i, time, speed, speed*np.tan(np.deg2rad(angle)),
                      speed*(1+k)/.32, .32, load, fx, fy)
               for i, (time, speed, (k, angle), (fx, fy)) in enumerate(
                   zip(t, vx, commands, force, strict=True)))
    intervals = list(replay(samples, max_step_s=.02))
    if not intervals or any(r.reason or abs(r.residual_j) > 1e-8 for r in intervals):
        raise ArithmeticError('Broken replay or mechanical work balance.')
    return fsum(r.slip_j for r in intervals)


def evaluate(anchor, rng, repeats, sources):
    if not support([anchor], *TRAIN.T).all():
        raise ValueError('Unsupported training commands.')
    tables = np.stack([bank(anchor, law, GRID, [(0, 0)], commands=TRAIN)[:, 0] for law in CASES])
    truth = perturb(anchor, 1.05, .97)
    calibration = generator(truth, *TRAIN.T, 'dissipation') / anchor.load_n
    indices, best = freeze(tables, calibration + rng.normal(0, NOISE, (repeats, *TRAIN.shape)))
    return evaluate_frozen(anchor, sources, indices, best)


def evaluate_frozen(anchor, sources, indices, best):
    """Replay saved grid IDs against the fixed V27 maneuver pair without fitting."""
    indices, best = np.asarray(indices), np.asarray(best)
    if (best.ndim != 1 or not best.size or indices.shape != (len(CASES), best.size)
            or any(x.dtype.kind not in 'iu' or x.min() < 0 or x.max() >= n
                   for x, n in ((indices, len(GRID)), (best, len(CASES))))):
        raise ValueError('Invalid frozen fit.')
    truth = perturb(anchor, 1.05, .97)
    result = {}
    for label in ('braking', 'turn_in'):
        t, vx, path = motion(label)
        if not support([anchor], *path.T).all():
            raise ValueError('Unsupported trajectory.')
        target = lag(t, generator(truth, *path.T, 'dissipation'))
        forces = []
        for law, ix in zip(CASES, indices, strict=True):
            unique, inv = np.unique(ix, return_inverse=True)
            f = np.stack([predict(perturb(anchor, *(1+GRID[j])), *path.T, law) for j in unique])
            forces.append(f[inv])
        forces = np.stack(forces)
        context = Context(SHA256, label, str(sources), 'synthetic', 'LF', 'v27', 'prescribed', 'model')
        actual = work(context, t, vx, path, target, anchor.load_n)
        refinement = [actual]
        for hz in (200, 400):
            times, speed, finer = motion(label, hz)
            if not support([anchor], *finer.T).all():
                raise ValueError('Unsupported refinement.')
            reference = lag(times, generator(truth, *finer.T, 'dissipation'))
            refinement.append(work(context, times, speed, finer, reference, anchor.load_n))

        def score(batch):
            rms = np.sqrt(np.mean(np.sum((batch-target)**2, axis=2), axis=1))/anchor.load_n
            delta = np.array([work(context, t, vx, path, f, anchor.load_n) for f in batch])-actual
            return dict(rms_over_load=float(rms.mean()), p95_over_load=float(np.quantile(rms, .95)),
                        work_bias_j=float(delta.mean()), work_mae_j=float(abs(delta).mean()))

        inside = (target >= forces.min(axis=0)) & (target <= forces.max(axis=0))
        result[label] = dict(speed=score(forces[0]), selected=score(forces[best, np.arange(best.size)]),
                             ensemble=score(forces.mean(axis=0)), reference_work_j=actual,
                             work_100_200_400_hz_j=refinement,
                             both_components_inside=float(inside.all(axis=2).mean()))
    return dict(sources=sources, load_n=anchor.load_n, fits=indices.tolist(), winners=best.tolist(),
                maneuvers=result)


def study(sweeps, seed=2701, repeats=32):
    if type(repeats) != int or repeats < 1:
        raise ValueError('Require positive repeats.')
    runs = {s.run:s for s in sweeps}
    rng = np.random.default_rng(seed)
    rows = []
    for pair in SOURCES:
        x, y = [runs[i] for i in pair]
        if x.load_n != y.load_n or x.kind != 'LONG' or y.kind != 'SIDE' or x.direction != -1:
            raise ValueError('Expected matched braking and lateral pure axes.')
        rows.append(evaluate(Anchor.fit(x.load_n, -1, axis(x), axis(y)), rng, repeats, pair))
    return dict(version='brush-v27-1', seed=seed, repeats=repeats, laws=CASES,
                training=TRAIN.tolist(), noise_over_load=NOISE, lag_s=TAU_S, rows=rows,
                scope='Synthetic trajectories. Component ranges are descriptive only.',
                source=DOI, sha256=SHA256, license=LICENSE, attribution='Philipp Buehler, KIT, 2025')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    cli.add_argument('--seed', type=int, default=2701)
    cli.add_argument('--repeats', type=int, default=32)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    report = study(read_archive(args.archive), args.seed, args.repeats)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(json.dumps(report, allow_nan=False, indent=2)+'\n')
