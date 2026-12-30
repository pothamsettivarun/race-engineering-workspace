"""Brush V3. Two-load transfer hypotheses for the offline, zero-camber study."""
from dataclasses import asdict, dataclass
import math

from brush_tire import Brush, Tail, fit_brush, fit_tail, forces


@dataclass(frozen=True)
class Anchor:
    load_n: float
    direction: int
    brush: Brush
    longitudinal: Tail
    lateral: Tail

    @classmethod
    def fit(cls, load_n, direction, x, y):
        if not math.isfinite(load_n) or load_n <= 0:
            raise ValueError('Expected positive vertical load.')
        return cls(load_n, direction, fit_brush(x, y, direction),
                   fit_tail(x, direction), fit_tail(y, -1))


def transfer(low, high, target, *, extrapolate=False):
    """Hold the nearest kinetic tail fixed across all cases to isolate load effects."""
    if (not 0 < low.load_n < high.load_n < math.inf or low.direction != high.direction
            or not 0 < target < math.inf or target in (low.load_n, high.load_n)):
        raise ValueError('Require distinct loads, increasing anchors and matching directions.')
    outside = not low.load_n < target < high.load_n
    if outside and not extrapolate:
        raise ValueError('Outside the measured loads. Extrapolation is diagnostic only.')
    near = min((low, high), key=lambda a: abs(target-a.load_n))
    ratio = target/near.load_n
    interval = math.log(high.load_n/low.load_n)
    exponent = {k: math.log(getattr(high.brush, k)/v)/interval
                for k, v in asdict(low.brush).items()}

    def model(*families):
        return Brush(**{k: v*ratio**(exponent[k] if k.startswith(families) else 1.)
                        for k, v in asdict(near.brush).items()})

    cases = dict(proportional=model(), peak_only=model('peak'), stiffness_only=model('stiffness'),
                 brush_v3=model('peak', 'stiffness'))
    return cases, near, exponent


def predict_load(cases, anchor, slip, angle):
    """All variants use the V2 sliding direction and the same measured tail limits."""
    return {name: forces(model, slip, angle, slip_direction=True,
                         tails=(anchor.longitudinal, anchor.lateral))['force_n']
            for name, model in cases.items()}
