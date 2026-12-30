"""Brush V10. Freeze independent instrument calibration before testing tire fits."""
from dataclasses import asdict, replace
import math

import numpy as np

from brush_sensor import Channel, compare


def _series(rows, minimum):
    data = np.asarray(rows, dtype=float)
    if (data.ndim != 2 or data.shape[1] != 2 or len(data) < minimum or not np.isfinite(data).all()
            or (data[:, 0] < 0).any() or (np.diff(data[:, 0]) <= 0).any()):
        raise ValueError(f'Need at least {minimum} finite pairs with increasing nonnegative times.')
    return data.T


def _step(t, tau):
    return -np.expm1(-t/tau) if tau else np.ones_like(t)


def _fit_step(t, y):
    """Fit a normalized one-pole step in response space, including a bypass control."""
    def loss(tau):
        return np.mean((_step(t, tau)-y)**2)

    # Bracket the best time constant, then refine it without log-transforming noisy amplitudes.
    grid = np.geomspace(t[0]/50, t[-1]*100, 101)
    i = int(np.argmin([loss(tau) for tau in grid]))
    lo, hi = grid[max(i-1, 0)], grid[min(i+1, len(grid)-1)]
    for _ in range(60):
        a, b = (2*lo+hi)/3, (lo+2*hi)/3
        if loss(a) < loss(b):
            hi = b
        else:
            lo = a
    tau = float((lo+hi)/2)
    return 0. if loss(0.) <= loss(tau) else tau


def calibrate_axis(record, marker_limit_us, step_limit):
    """Clock markers are paired timestamps in seconds. Step times are physical milliseconds."""
    if not 0 < marker_limit_us < math.inf or not 0 < step_limit < 1:
        raise ValueError('Supply positive finite marker and fractional step tolerances.')
    t, logged = _series(record['clock_fit'], 3)
    check, reference = _series(record['clock_check'], 2)
    order = np.argsort(np.r_[t, check])
    if (np.intersect1d(t, check).size or check[0] < t[0] or check[-1] > t[-1]
            or np.any(np.diff(np.r_[logged, reference][order]) <= 0)):
        raise ValueError('Need distinct in-span markers with monotonic sensor timestamps.')
    # Work with offsets and centered epochs to avoid subtracting a large fitted slope.
    dt = t-t.mean()
    offsets = logged-t
    drift = float(dt @ (offsets-offsets.mean()) / (dt @ dt))
    delay = float(offsets.mean()-t.mean()*drift)
    x, y = _series(record['step_fit'], 4)
    u, v = _series(record['step_check'], 3)
    if min(x[0], u[0]) <= 0 or np.array_equal(record['step_fit'], record['step_check']):
        raise ValueError('Supply two independent step captures after time zero.')
    tau = _fit_step(x, y)
    channel = Channel(delay*1000, tau, drift*1e6)
    residuals = dict(clock_fit_us=(logged-t-delay-drift*t)*1e6,
                     clock_check_us=(reference-check-delay-drift*check)*1e6,
                     step_fit=y-_step(x, tau), step_check=v-_step(u, tau))
    flags = [k for k, a in residuals.items()
             if np.max(np.abs(a)) > (marker_limit_us if k.startswith('clock') else step_limit)]
    # A flat or uncompleted response cannot establish a filter time at this resolution.
    if not x[0] <= tau <= x[-1] or not u[0] <= tau <= u[-1]:
        flags.append('step_not_resolved')
    return dict(channel=asdict(channel), span_s=[float(t[0]), float(t[-1])], flags=flags,
                residuals={k: a.tolist() for k, a in residuals.items()},
                peak_abs={k: float(np.max(np.abs(a))) for k, a in residuals.items()})


def calibrate(records, marker_limit_us, step_limit):
    if set(records) != {'fx', 'fy'}:
        raise ValueError('Supply fx and fy calibration records.')
    return {key: calibrate_axis(records[key], marker_limit_us, step_limit) for key in ('fx', 'fy')}


def study(bank, training, evaluation, starts_s, calibration, initial, sigma_n, axis_limit_n, *, factor=2.):
    """Instrument choice is frozen before fitting. A force residual is not a diagnosis."""
    if not 0 < axis_limit_n < math.inf or len(starts_s) != len(training)+1:
        raise ValueError('Need a positive axis error limit and one epoch per run.')
    flags = []
    for axis in ('fx', 'fy'):
        c = calibration[axis]
        flags.extend(axis+'_'+k for k in c['flags'])
        lo, hi = c['span_s']
        if any(start < lo or start+sum(run['dt_s']) > hi+1e-12
               for start, run in zip(starts_s, [*training, evaluation])):
            flags.append(axis+'_outside_marker_span')
    if flags:
        return dict(status='calibration_blocked', flags=flags)
    pair = tuple(Channel(**calibration[k]['channel']) for k in ('fx', 'fy'))
    candidates = dict(clock_only=tuple(replace(c, filter_ms=0.) for c in pair), calibrated=pair)
    result = compare(bank, training, evaluation, starts_s, candidates, initial, sigma_n, factor=factor)
    # V9 ranking is diagnostic only. Neither tire observations nor evaluation can change the instrument.
    trial = result['trials']['calibrated']
    if not trial['fit']['interior_solution']:
        flags.append('unresolved_tire_fit')
    if result['selected'] != 'calibrated':
        flags.append('training_inconclusive')
    held = trial['evaluation']
    if 'axis_rmse_n' in held:
        truth = np.column_stack([evaluation[k] for k in ('fx_n', 'fy_n')])[result['evaluation_rows']]
        error = np.asarray(held['force_n'])-truth
        held.update(residual_n=error.tolist(), bias_n=error.mean(axis=0).tolist(),
                    peak_abs_n=np.max(abs(error), axis=0).tolist())
        for axis, value in zip(('fx', 'fy'), held['axis_rmse_n']):
            if value > axis_limit_n:
                flags.append(axis+'_evaluation_mismatch')
    else:
        flags.append('no_evaluation_forces')
    return dict(status='review' if flags else 'within_limits', flags=flags, comparison=result)
