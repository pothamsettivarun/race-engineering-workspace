"""Brush V8. Profile a shared force timestamp offset and local parameter uncertainty."""
import math

import numpy as np

from brush_dynamic import COLUMNS
from brush_identification import NAMES, _jacobian, _predict, _unique, identify
from brush_nonlinear import Carcass
from transient_study import FORCES


def common_rows(run, offsets_ms):
    """Fixed original measurement rows valid for every trial, including the zero control."""
    dt = np.asarray(run['dt_s'], float)
    if (dt.ndim != 1 or not dt.size or not np.isfinite(dt).all() or np.any(dt <= 0)
            or any(np.shape(run[k]) != dt.shape for k in COLUMNS)):
        raise ValueError('Invalid command intervals.')
    if any(k in run for k in FORCES) and not all(
            k in run and np.shape(run[k]) == dt.shape and np.isfinite(run[k]).all() for k in FORCES):
        raise ValueError('Supply complete finite force observations or neither column.')
    ends = np.round(dt.cumsum(), 12)
    if not np.isfinite(ends).all() or np.any(np.diff(np.r_[0., ends]) <= 0):
        raise ValueError('Unresolvable time steps.')
    keep = ((np.round(ends-max(offsets_ms)/1000, 12) > 0)
            & (np.round(ends-min(offsets_ms)/1000, 12) <= ends[-1]))
    if keep.sum() < 3:
        raise ValueError('Too little common time support. Narrow the offset search or extend the runs.')
    return np.flatnonzero(keep)


def align(run, rows, offset_ms):
    """Positive offset means forces are logged late. Never interpolate observed forces."""
    ends = np.round(np.cumsum(run['dt_s'], dtype=float), 12)
    sample_time = np.round(ends[rows]-offset_ms/1000, 12)
    if not np.isfinite(sample_time).all() or np.any(sample_time <= 0) or np.any(sample_time > ends[-1]):
        raise ValueError('Force timestamp outside the command trace.')
    # Subdivide held commands only. Exact boundaries use the interval just completed.
    grid = np.union1d(ends[ends <= sample_time[-1]], sample_time)
    source = np.searchsorted(ends, grid)
    data = {k: np.asarray(run[k])[source] for k in COLUMNS if k != 'dt_s'}
    data.update(dt_s=np.diff(np.r_[0., grid]), sample_rows=np.searchsorted(grid, sample_time))
    for k in FORCES:
        if k in run:
            data[k] = np.asarray(run[k])[rows]
    return data


def uncertainty(bank, training, fit, sigma_n):
    """Conditional, local linear approximation for independent equal-variance force errors."""
    if not fit['interior_solution']:
        return None
    model = Carcass(**fit['parameters'])
    blocks = []
    for run in training:
        _, steps = _predict(bank, model, run)
        blocks.append(_jacobian(bank, model, run, steps))
    _, singular, vt = np.linalg.svd(np.vstack(blocks), full_matrices=False)
    covariance = (vt.T*(sigma_n/singular)**2) @ vt
    sd = np.sqrt(np.diag(covariance))
    correlation = covariance/np.outer(sd, sd)
    # Linearized standard errors in native units. Keep the log-scale result
    # available so a large error is visible without overflowing an exponential.
    errors = {k: fit['parameters'][k]*float(s) for k, s in zip(NAMES, sd)}
    return dict(standard_error=errors, log_standard_error=dict(zip(NAMES, sd.tolist())),
                log_correlation=correlation.tolist())


def _evaluate(bank, run, rows, offset, parameters):
    aligned = align(run, rows, offset)
    force, _ = _predict(bank, Carcass(**parameters), aligned)
    result = dict(force_n=force.tolist())
    if 'fx_n' in aligned:
        diff = force-np.column_stack([aligned[k] for k in FORCES])
        result['vector_rmse_n'] = float(np.sqrt(np.mean(np.sum(diff**2, axis=1))))
    return result


def profile(bank, training, evaluation, initial, offsets_ms, sigma_n, *, factor=2.):
    """Refit every timing candidate on identical force samples. Keep the holdout sealed."""
    grid = np.asarray(offsets_ms, float)
    if (grid.ndim != 1 or len(grid) < 3 or not np.isfinite(grid).all() or np.any(np.diff(grid) <= 0)
            or 0 not in grid or not 0 < sigma_n < math.inf):
        raise ValueError('Supply positive force noise and at least three increasing offsets including zero.')
    if not training or any(not all(k in run for k in FORCES) for run in training):
        raise ValueError('Require measured training runs.')
    _unique([*training, evaluation])
    rows = [common_rows(run, grid) for run in training]
    count = sum(map(len, rows))
    trials = []
    for offset in grid.tolist():
        aligned = [align(run, idx, offset) for run, idx in zip(training, rows)]
        fit = identify(bank, aligned, initial, factor=factor, pooled=True)
        error = fit['training_vector_rmse_n'][-1]
        trials.append(dict(offset_ms=offset, training_rmse_n=error, fit=fit,
                           conditional=uncertainty(bank, aligned, fit, sigma_n)))
    best = min(trials, key=lambda t: t['training_rmse_n'])
    for t in trials:
        t['delta_chi2'] = count*(t['training_rmse_n']**2-best['training_rmse_n']**2)/sigma_n**2
    # A descriptive one-unit change in weighted squared residuals, not a time CI.
    close = [t for t in trials if t['delta_chi2'] <= 1.]
    reasons = []
    if len(close) > 1:
        reasons.append('near_tie')
    if best['offset_ms'] in (grid[0], grid[-1]):
        reasons.append('grid_edge')
    if not best['fit']['interior_solution']:
        reasons.append('unresolved_fit')
    idx = common_rows(evaluation, grid)
    zero = next(t for t in trials if t['offset_ms'] == 0)
    held = dict(rows=idx.tolist(), candidate=_evaluate(bank, evaluation, idx, best['offset_ms'],
                                                    best['fit']['parameters']),
                zero_offset=_evaluate(bank, evaluation, idx, 0, zero['fit']['parameters']))
    ranges = {}
    for name in NAMES:
        values = [t['fit']['parameters'][name] for t in close]
        ranges[name] = [min(values), max(values)]
    return dict(training_rows=[r.tolist() for r in rows], trials=trials, candidate_ms=best['offset_ms'],
                flags=reasons, selected_ms=None if reasons else best['offset_ms'],
                near_offsets_ms=[t['offset_ms'] for t in close],
                timing_parameter_range=ranges, evaluation=held)
