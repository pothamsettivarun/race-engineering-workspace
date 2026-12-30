"""Steady-state, single-load tire force comparisons. No speed or thermal extrapolation."""
from dataclasses import dataclass
import numpy as np


@dataclass(frozen=True)
class Axis:
    """Positive input magnitude, signed force. Direction is set by the supplied curve."""
    coordinate: np.ndarray
    force: np.ndarray

    def __post_init__(self):
        x, f = self.coordinate, self.force
        if (x.ndim != 1 or x.shape != f.shape or len(x) < 3 or not np.isfinite([x, f]).all()
                or x[0] != 0 or not np.all(np.diff(x) > 0) or np.max(abs(f)) <= 0):
            raise ValueError('Expected finite, increasing pure-slip support from zero.')

    @property
    def peak(self):
        return float(np.max(abs(self.force)))

    def sample(self, x):
        return np.interp(x, self.coordinate, self.force, left=np.nan, right=np.nan)

    def scale(self, small):
        value = abs(self.sample(small)-self.force[0])/(small*self.peak)
        if not np.isfinite(value) or value <= 0:
            raise ValueError('Missing small-slip response.')
        return value


def predict(longitudinal, lateral, slip, angle_deg):
    """Compare separate forces, a radial ellipse cap and a smooth cross-axis hypothesis.

    Inputs are slip magnitude as a fraction and positive slip angle in degrees.
    Lateral curve coordinates use tan(angle). Return only mutually supported rows.
    """
    x, a = np.asarray(slip, float), np.asarray(angle_deg, float)
    if (x.ndim != 1 or x.shape != a.shape or not np.isfinite([x, a]).all()
            or np.any(x < 0) or np.any((a < 0) | (a >= 90))):
        raise ValueError('Invalid combined slip coordinates.')
    y = np.tan(np.deg2rad(a))
    fx, fy = longitudinal.sample(x), lateral.sample(y)
    valid = np.isfinite(fx) & np.isfinite(fy)
    fx, fy = fx[valid], fy[valid]
    independent = np.column_stack((fx, fy))
    radius = np.hypot(fx/longitudinal.peak, fy/lateral.peak)
    ellipse = independent/np.maximum(1., radius[:, None])
    # Stiffness proxies from pure sweeps only. These weights are an experimental
    # baseline and do not impose an exact friction boundary.
    u = x[valid]*longitudinal.scale(.02)
    v = y[valid]*lateral.scale(np.tan(np.deg2rad(1.)))
    weight = np.sqrt(np.column_stack((1+u*u, 1+v*v))/(1+u*u+v*v)[:, None])
    return valid, {'independent': independent, 'ellipse': ellipse, 'smooth': independent*weight}
