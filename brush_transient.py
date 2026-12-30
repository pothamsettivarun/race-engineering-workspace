"""Brush V4. Distance-domain effective slip for one forward-rolling tire."""
from dataclasses import dataclass
import math

import numpy as np

from brush_tire import forces


@dataclass(frozen=True)
class Relaxation:
    longitudinal_m: float
    lateral_m: float

    def __post_init__(self):
        if not all(0 < x < math.inf for x in vars(self).values()):
            raise ValueError('Both relaxation lengths must be finite positive meters.')


@dataclass(frozen=True)
class State:
    kappa: float = 0.
    tangent: float = 0.

    def __post_init__(self):
        if not (-1 < self.kappa < math.inf and math.isfinite(self.tangent)):
            raise ValueError('Invalid prior slip state.')


def _response(braking, traction, kappa, tangent):
    """Branch on effective slip, including during a commanded reversal."""
    force = np.empty((len(kappa), 2))
    sliding = np.empty(len(kappa))
    moment = np.empty(len(kappa))
    for mask, anchor in ((kappa < 0, braking), (kappa >= 0, traction)):
        if not mask.any():
            continue
        if (np.any(abs(kappa[mask]) > anchor.longitudinal.end)
                or np.any(abs(tangent[mask]) > anchor.lateral.end)):
            raise ValueError('Slip exceeds the measured brush support.')
        result = forces(anchor.brush, kappa[mask], np.rad2deg(np.arctan(tangent[mask])),
                        slip_direction=True, tails=(anchor.longitudinal, anchor.lateral))
        force[mask] = result['force_n']
        sliding[mask] = result['sliding_length_fraction']
        moment[mask] = result['mz_per_length_n']
    return dict(force_n=force, sliding_length_fraction=sliding, mz_per_length_n=moment)


def replay(braking, traction, lengths, dt_s, speed_mps, kappa, angle_deg, *, initial=State()):
    """One row per constant input interval. Return end states and steady comparators.

    The caller must start a new trace at contact loss, missing data or a tire change.
    The lateral state uses tan(alpha). Lengths belong to slip, not force.
    """
    _validate_pair(braking, traction)
    def response(x, y, start=False):
        return _response(braking, traction, x, y)
    return _integrate(response, lengths, dt_s, speed_mps, kappa, angle_deg, initial)


def _validate_pair(braking, traction):
    if (braking.direction != -1 or traction.direction != 1 or braking.load_n != traction.load_n
            or not 0 < braking.load_n < math.inf
            or braking.lateral != traction.lateral
            or braking.brush.peak_y_n != traction.brush.peak_y_n
            or braking.brush.stiffness_y_n != traction.brush.stiffness_y_n):
        raise ValueError('Expected matching braking and traction fits at one load.')


def _intervals(dt_s, speed_mps, kappa, angle_deg):
    dt, speed, k, a = (np.asarray(x, float) for x in (dt_s, speed_mps, kappa, angle_deg))
    if (dt.ndim != 1 or not dt.size or any(v.shape != dt.shape for v in (speed, k, a))
            or not np.isfinite([dt, speed, k, a]).all() or np.any(dt <= 0) or np.any(speed <= 0)
            or np.any(k <= -1) or np.any(abs(a) >= 90)):
        raise ValueError('Require finite forward rolling intervals with positive duration and valid slip.')
    distance = dt*speed
    if np.any(distance <= 0) or not np.isfinite(distance.sum()) or not np.isfinite(dt.sum()):
        raise ValueError('Invalid distance or elapsed time.')
    return dt, speed, distance, k, np.tan(np.deg2rad(a))


def _integrate(response, lengths, dt_s, speed_mps, kappa, angle_deg, initial):
    dt, speed, distance, k, tangent = _intervals(dt_s, speed_mps, kappa, angle_deg)
    steady = response(k, tangent)
    response(np.array([initial.kappa]), np.array([initial.tangent]), start=True)
    x, y = initial.kappa, initial.tangent
    xs, ys = np.empty_like(k), np.empty_like(tangent)
    # Exact constant-input solution. expm1 keeps the increment for small steps.
    gx = -np.expm1(-distance/lengths.longitudinal_m)
    gy = -np.expm1(-distance/lengths.lateral_m)
    for i in range(len(k)):
        x += gx[i]*(k[i]-x)
        y += gy[i]*(tangent[i]-y)
        xs[i], ys[i] = x, y
    dynamic = response(xs, ys)
    trace = dict(elapsed_s=dt.cumsum(), distance_m=distance.cumsum(), effective_kappa=xs,
                 effective_angle_deg=np.rad2deg(np.arctan(ys)), steady_force_n=steady['force_n'],
                 **dynamic)
    return trace, State(float(xs[-1]), float(ys[-1]))
