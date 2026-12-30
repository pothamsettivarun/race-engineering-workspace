"""Steady rolling brush with parabolic pressure and an elliptical local friction limit."""
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class Brush:
    """Single-load force scales in N and stiffnesses in N per unit theoretical slip."""
    peak_x_n: float
    peak_y_n: float
    stiffness_x_n: float
    stiffness_y_n: float

    def __post_init__(self):
        if not all(math.isfinite(v) and v > 0 for v in vars(self).values()):
            raise ValueError('Brush stiffnesses and force scales must be finite and positive.')


@dataclass(frozen=True)
class Tail:
    """Pure-axis fractional force loss between the measured peak and final input."""
    onset: float
    end: float
    loss: float
    points: int

    def __post_init__(self):
        if (not 0 < self.onset <= self.end < math.inf or not 0 <= self.loss < 1
                or self.points < 0 or (self.loss and (self.points < 2 or self.onset == self.end))):
            raise ValueError('Invalid post-peak fit.')

    def scale(self, x):
        if np.any(x > self.end):
            raise ValueError('Slip exceeds measured post-peak support.')
        if not self.loss:
            return np.ones_like(x)
        return 1-self.loss*np.maximum(0., x-self.onset)/(self.end-self.onset)


def fit_tail(axis, sign):
    """Fit a bounded linear decline anchored at the signed pure peak."""
    if sign not in (-1, 1):
        raise ValueError('Expected force sign.')
    i = int(np.argmax(sign*axis.force))
    if i == 0 or sign*axis.force[i] != axis.peak:
        raise ValueError('Pure peak must have the expected sign at nonzero slip.')
    start, end = float(axis.coordinate[i]), float(axis.coordinate[-1])
    tail = sign*axis.force[i+1:]/axis.peak
    if np.any(tail <= 0):
        raise ValueError('Direction reversal after pure peak.')
    loss = 0.
    if len(tail) >= 2:
        u = (axis.coordinate[i+1:]-start)/(end-start)
        loss = float(np.clip(u @ (1-tail)/(u @ u), 0., 1-tail.min()))
    return Tail(start, end, loss, len(tail))


def forces(model, kappa, angle_deg, *, slip_direction=False, tails=None):
    """Return signed forces and moment per patch length for a forward-rolling wheel.

    kappa = peripheral speed / forward speed - 1. Positive slip angle yields negative Fy.
    Coordinate t runs from leading edge (0) to trailing edge (1). Pressure density
    normalized to unit load is 6t(1-t). The unconstrained elastic density is 2t D.
    """
    k, a = np.asarray(kappa, float), np.asarray(angle_deg, float)
    if (k.ndim != 1 or a.shape != k.shape or not np.isfinite([k, a]).all()
            or (k <= -1).any() or (abs(a) >= 90).any()):
        raise ValueError('Require finite rolling slip above -1 and angles within +/-90 degrees.')
    demand = np.column_stack((model.stiffness_x_n*k, -model.stiffness_y_n*np.tan(np.deg2rad(a))))
    demand /= (1+k)[:, None]
    radius = np.hypot(demand[:, 0]/model.peak_x_n, demand[:, 1]/model.peak_y_n)
    if not np.isfinite(radius).all():
        raise ValueError('Invalid brush force demand.')
    # Integrate over the sticking region [0, b] and saturated region [b, 1].
    sliding = np.minimum(radius/3, 1.)
    b = 1-sliding
    adhesive = demand*b[:, None]**2
    limit = np.divide(demand, radius[:, None], out=np.zeros_like(demand), where=radius[:, None] > 0)
    original = limit
    if slip_direction or tails is not None:
        # The adhesion boundary still follows the static ellipse. Sliding can
        # use a separate direction and a smaller kinetic ellipse.
        tangent = np.tan(np.deg2rad(a))
        vector = np.column_stack((k, -tangent)) if slip_direction else demand
        px, py = model.peak_x_n, model.peak_y_n
        if tails is not None:
            px *= tails[0].scale(abs(k))
            py *= tails[1].scale(abs(tangent))
        norm = np.hypot(vector[:, 0]/px, vector[:, 1]/py)
        limit = np.divide(vector, norm[:, None], out=np.zeros_like(vector), where=norm[:, None] > 0)
    sliding_force = limit*(sliding**2*(3-2*sliding))[:, None]
    # First moment of lateral density about the patch midpoint, positive x forward.
    moment = -demand[:, 1]*b**3/6
    # Integral of (.5-t)*6t(1-t) over the sliding portion.
    moment -= 1.5*(b*sliding)**2*(limit[:, 1]-original[:, 1])
    return dict(force_n=adhesive+sliding_force, adhesion_n=adhesive, sliding_n=sliding_force,
                sliding_length_fraction=sliding, mz_per_length_n=moment)


def _stiffness(curve, sign, longitudinal):
    """Invert the partial-adhesion cubic at small pure slips and fit through zero."""
    x = curve.coordinate
    keep = (x > 0) & (x <= (.02 if longitudinal else np.tan(np.deg2rad(1.))))
    sigma = x[keep]
    if longitudinal:
        if (1+sign*sigma <= 0).any():
            raise ValueError('Pure branch includes lock.')
        sigma = sigma/(1+sign*sigma)
    fraction = sign*curve.force[keep]/curve.peak
    ok = (fraction > 0) & (fraction < 1)
    if not ok.any():
        raise ValueError('No supported partial-adhesion points on pure branch.')
    sigma = sigma[ok]
    demand = 3*curve.peak*(1-np.cbrt(1-fraction[ok]))
    return float((sigma @ demand)/(sigma @ sigma))


def fit_brush(longitudinal, lateral, direction):
    """Infer one branch from the matching pure sweeps only."""
    if direction not in (-1, 1):
        raise ValueError('Expected braking (-1) or traction (+1).')
    return Brush(longitudinal.peak, lateral.peak, _stiffness(longitudinal, direction, True),
                 _stiffness(lateral, -1, False))
