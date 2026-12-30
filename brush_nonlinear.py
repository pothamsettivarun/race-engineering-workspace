"""Brush V6. A damped carcass in series with a relaxing contact patch."""
from dataclasses import dataclass
import math

import numpy as np

from brush_transient import _intervals
from transient_study import INPUTS


@dataclass(frozen=True)
class Carcass:
    half_patch_m: float
    stiffness_x_n_m: float
    stiffness_y_n_m: float
    damping_time_s: float

    def __post_init__(self):
        if not all(0 < x < math.inf for x in vars(self).values()):
            raise ValueError('Patch length, stiffnesses and damping time must be finite and positive.')


@dataclass(frozen=True)
class Deflection:
    kappa: float = 0.
    tangent: float = 0.
    x_m: float = 0.
    y_m: float = 0.  # Oriented along positive lateral slip, opposite positive Fy.

    def __post_init__(self):
        if self.kappa <= -1 or not all(map(math.isfinite, vars(self).values())):
            raise ValueError('Invalid contact or carcass state.')


def _stage_force(pair, k, y):
    """Scalar V2 combined force for RK stages, in slip coordinates (Fx, -Fy).

    Keep the vector implementation for reported values and test parity across
    the adhesion transition, direction change and both post-peak tails.
    """
    anchor = pair[int(k >= 0)]
    x_tail, y_tail = anchor.longitudinal, anchor.lateral
    if not (-1 < k and abs(k) <= x_tail.end and abs(y) <= y_tail.end):
        raise ValueError('Intermediate slip exceeds brush support. Check step and model inputs.')
    if k == y == 0:
        return 0., 0.
    b = anchor.brush
    x0, y0 = b.stiffness_x_n*k/(1+k), b.stiffness_y_n*y/(1+k)
    slide = min(1., math.hypot(x0/b.peak_x_n, y0/b.peak_y_n)/3)
    stick = (1-slide)**2
    px, py = b.peak_x_n, b.peak_y_n
    if abs(k) > x_tail.onset:
        px *= 1-x_tail.loss*(abs(k)-x_tail.onset)/(x_tail.end-x_tail.onset)
    if abs(y) > y_tail.onset:
        py *= 1-y_tail.loss*(abs(y)-y_tail.onset)/(y_tail.end-y_tail.onset)
    norm = math.hypot(k/px, y/py)
    sliding = slide**2*(3-2*slide)/norm if norm else 0.
    return x0*stick + k*sliding, y0*stick + y*sliding


def _advance(z, derivative, h):
    def shift(slope, scale):
        return tuple(value+scale*d for value, d in zip(z, slope))
    a = derivative(z)
    b = derivative(shift(a, h/2))
    c = derivative(shift(b, h/2))
    d = derivative(shift(c, h))
    return tuple(v+h*(p+2*q+2*r+s)/6 for v, p, q, r, s in zip(z, a, b, c, d))


def replay(bank, model, inputs, *, initial=Deflection(), refinement=1, minimum_steps=None):
    """Advance four coupled states at fixed commands and load in each interval."""
    if type(refinement) is not int or refinement < 1:
        raise ValueError('Expected a positive integer refinement.')
    dt, speed, distance, k, y = _intervals(*(inputs[name] for name in INPUTS))
    if minimum_steps is not None:
        minimum_steps = np.asarray(minimum_steps)
        if (minimum_steps.shape != dt.shape or minimum_steps.dtype.kind not in 'iu'
                or np.any(minimum_steps < 1) or np.any(minimum_steps > 100000)):
            raise ValueError('Invalid substep counts.')
    weights, response = bank.prepare(inputs)
    steady = response(k, y)
    a, cx, cy, tau = (model.half_patch_m, model.stiffness_x_n_m,
                      model.stiffness_y_n_m, model.damping_time_s)
    z = (initial.kappa, initial.tangent, initial.x_m, initial.y_m)
    states = np.empty((len(k), 4))
    steps = np.empty(len(k), dtype=int)
    for i in range(len(k)):
        active = [(pair, float(w[i])) for pair, w in zip(bank.pairs, weights) if w[i] > 0]
        v, target_k, target_y = float(speed[i]), float(k[i]), float(y[i])

        def derivative(state):
            x, lateral, ux, uy = state
            fx = minus_fy = 0.
            for pair, weight in active:
                f, g = _stage_force(pair, x, lateral)
                fx += weight*f
                minus_fy += weight*g
            dx, dy = (fx/cx-ux)/tau, (minus_fy/cy-uy)/tau
            return ((v*(target_k-x)-dx)/a, (v*(target_y-lateral)-dy)/a, dx, dy)

        # Estimate the fastest small-slip mode. Check convergence by doubling
        # subdivisions independently for every input interval in the study.
        compliance = max(max(p.brush.stiffness_x_n/cx, p.brush.stiffness_y_n/cy)
                         for pair, _ in active for p in pair)
        rate = v/a + (1+compliance/a)/tau
        work = float(dt[i])*rate*2
        if not math.isfinite(work) or work > 100000/refinement:
            raise ValueError('Excessive substeps. Check interval length and physical units.')
        n = max(1, math.ceil(work))*refinement
        if minimum_steps is not None:
            n = max(n, int(minimum_steps[i]))
        h = float(dt[i])/n
        for _ in range(n):
            z = _advance(z, derivative, h)
        states[i], steps[i] = z, n
    if not np.isfinite(states).all():
        raise ValueError('Non-finite integration result.')
    xs, ys, ux, uy = states.T
    trace = dict(elapsed_s=dt.cumsum(), distance_m=distance.cumsum(), effective_kappa=xs,
                 effective_angle_deg=np.rad2deg(np.arctan(ys)), deflection_x_m=ux, deflection_y_m=uy,
                 substeps=steps, steady_force_n=steady['force_n'], **response(xs, ys))
    return trace, Deflection(*z)
