"""Brush V9. Predict two logged force channels from one continuous tire state."""
from dataclasses import asdict, dataclass
import math

import numpy as np

from brush_dynamic import COLUMNS
from brush_identification import _predict, _unique, identify
from brush_nonlinear import Carcass
from brush_timing import common_rows, uncertainty
from transient_study import FORCES


@dataclass(frozen=True)
class Channel:
    delay_ms: float = 0.
    filter_ms: float = 0.
    drift_ppm: float = 0.

    def __post_init__(self):
        if (not all(isinstance(v, (float, int, np.floating)) and not isinstance(v, bool)
                    and math.isfinite(v) for v in asdict(self).values())
                or self.filter_ms < 0 or self.drift_ppm <= -1e6):
            raise ValueError('Need finite timing, nonnegative filter time and positive clock rate.')

    def physical(self, ends, start_s):
        # logged absolute time = (1 + drift) * physical absolute time + delay
        drift = self.drift_ppm*1e-6
        t = np.round((ends-self.delay_ms*.001-start_s*drift)/(1+drift), 12)
        if not np.isfinite(t).all() or np.any(np.diff(t) <= 0):
            raise ValueError('Unresolvable channel clock.')
        return t


@dataclass
class Sampler:
    indices: np.ndarray
    gain: np.ndarray

    def observe(self, forces):
        # The extra zero row represents a relaxed tire before command time zero.
        x = np.vstack((forces, [0., 0.]))[self.indices, np.arange(2)]
        state = np.zeros(2)
        for i, gain in enumerate(self.gain):
            state += gain*(x[i]-state)
            x[i] = state
        return x


def schedule(run, start_s, candidates):
    """Common scoring rows across both channels and all proposed instruments."""
    if type(start_s) not in (int, float) or not math.isfinite(start_s) or start_s < 0:
        raise ValueError('Supply elapsed command start in seconds since synchronization.')
    common_rows(run, [0.])
    ends = np.round(np.cumsum(run['dt_s'], dtype=float), 12)
    times = {name: np.column_stack([c.physical(ends, start_s) for c in channels])
             for name, channels in candidates.items()}
    valid = np.logical_and.reduce([((t > 0) & (t <= ends[-1])).all(axis=1) for t in times.values()])
    rows = np.flatnonzero(valid)
    if len(rows) < 3:
        raise ValueError('Fewer than three force rows in common. Extend the command trace.')
    return ends, times, rows


def instrument(run, ends, times, rows, channels):
    """Replay the union of both acquisition schedules. Filter before dropping lead-in rows."""
    t = times[:rows[-1]+1]
    grid = np.union1d(ends, t[t > 0])
    source = np.searchsorted(ends, grid)
    data = {k: np.asarray(run[k])[source] for k in COLUMNS if k != 'dt_s'}
    indices = np.where(t > 0, np.searchsorted(grid, t), -1)
    gain = np.ones_like(t)
    for j, ch in enumerate(channels):
        if ch.filter_ms:
            dt = np.diff(np.maximum(t[:, j], 0.), prepend=0.)
            gain[:, j] = -np.expm1(-1000*dt/ch.filter_ms)
    data.update(dt_s=np.diff(grid, prepend=0.), sample_rows=rows, sensor=Sampler(indices, gain))
    for k in FORCES:
        if k in run:
            data[k] = np.asarray(run[k])[rows]
    return data


def evaluate(bank, run, parameters):
    force, _ = _predict(bank, Carcass(**parameters), run)
    out = dict(force_n=force.tolist())
    if 'fx_n' in run:
        diff = force-np.column_stack([run[k] for k in FORCES])
        out.update(vector_rmse_n=float(np.sqrt(np.mean(np.sum(diff**2, axis=1)))),
                   axis_rmse_n=np.sqrt(np.mean(diff**2, axis=0)).tolist())
    return out


def compare(bank, training, evaluation, starts_s, candidates, initial, sigma_n, *, factor=2.):
    """Compare declared instruments, including the unmodified control. No holdout tuning."""
    runs = [*training, evaluation]
    if not training or len(starts_s) != len(runs) or not 0 < sigma_n < math.inf:
        raise ValueError('Need training, one start per run including evaluation, and positive force noise.')
    if (not candidates or 'raw' in candidates or
            any(not isinstance(k, str) or not k.strip() or len(pair) != 2 or
                not all(isinstance(c, Channel) for c in pair) for k, pair in candidates.items())):
        raise ValueError('Name each candidate with two channels. The raw control is automatic.')
    _unique(runs)
    sensors = {'raw': (Channel(), Channel()), **candidates}
    plans = [schedule(run, start, sensors) for run, start in zip(runs, starts_s)]
    trials = {}
    for name, pair in sensors.items():
        aligned = [instrument(run, ends, times[name], rows, pair)
                   for run, (ends, times, rows) in zip(training, plans)]
        fit = identify(bank, aligned, initial, factor=factor, pooled=True)
        trials[name] = dict(channels=[asdict(c) for c in pair], fit=fit,
                            training_rmse_n=fit['training_vector_rmse_n'][-1],
                            conditional=uncertainty(bank, aligned, fit, sigma_n))
    best = min(trials, key=lambda k: trials[k]['training_rmse_n'])
    count = sum(len(p[2]) for p in plans[:-1])
    for trial in trials.values():
        trial['delta_chi2'] = count*(trial['training_rmse_n']**2-trials[best]['training_rmse_n']**2)/sigma_n**2
    close = [name for name, trial in trials.items() if trial['delta_chi2'] <= 1.]
    flags = []
    if len(close) > 1:
        flags.append('near_tie')
    if not trials[best]['fit']['interior_solution']:
        flags.append('unresolved_fit')
    ends, times, rows = plans[-1]
    for name, pair in sensors.items():
        held = instrument(evaluation, ends, times[name], rows, pair)
        trials[name]['evaluation'] = evaluate(bank, held, trials[name]['fit']['parameters'])
    return dict(candidate=best, selected=None if flags else best, flags=flags, near=close,
                training_rows=[p[2].tolist() for p in plans[:-1]], evaluation_rows=rows.tolist(), trials=trials)
