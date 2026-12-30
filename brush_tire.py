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


def forces(model, kappa, angle_deg):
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
    sliding_force = limit*(sliding**2*(3-2*sliding))[:, None]
    # First moment of lateral density about the patch midpoint, positive x forward.
    moment = -demand[:, 1]*b**3/6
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
