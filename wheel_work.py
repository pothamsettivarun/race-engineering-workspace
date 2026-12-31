"""C1. Offline one-wheel replay in SI units, prescribed motion, no heat feedback."""
from dataclasses import dataclass
from math import isfinite, fsum


@dataclass(frozen=True)
class Context:
    digest: str
    session: str
    setup: str
    tire: str
    wheel: str
    revision: str
    motion_source: str
    force_source: str

    def __post_init__(self):
        if (self.wheel not in ('LF', 'RF', 'LR', 'RR') or
                not all(isinstance(v, str) and v.strip() for v in vars(self).values())):
            raise ValueError('Missing wheel identity or provenance.')


@dataclass(frozen=True)
class Sample:
    context: Context
    sample: int
    time_s: float
    vx_m_s: float
    vy_m_s: float
    omega_rad_s: float
    radius_m: float
    load_n: float
    fx_n: float
    fy_n: float
    stored_j: float | None = None
    valid: bool = True

    def __post_init__(self):
        fields = (self.time_s, self.vx_m_s, self.vy_m_s, self.omega_rad_s,
                  self.radius_m, self.load_n, self.fx_n, self.fy_n)
        if (not isinstance(self.context, Context) or type(self.sample) != int or self.sample < 0
                or type(self.valid) != bool or not all(isfinite(x) for x in fields)
                or self.radius_m <= 0 or self.load_n < 0
                or self.stored_j is not None and (not isfinite(self.stored_j) or self.stored_j < 0)):
            raise ValueError('Invalid wheel state.')

    def power_w(self):
        # Road on tire, +x forward, +y left, positive omega for forward rolling.
        rim = self.radius_m * self.omega_rad_s
        return (self.fx_n * self.vx_m_s + self.fy_n * self.vy_m_s,
                -self.fx_n * rim,
                -(self.fx_n * (self.vx_m_s - rim) + self.fy_n * self.vy_m_s))


@dataclass(frozen=True)
class Interval:
    start: Sample
    end: Sample
    reason: str | None
    translation_j: float | None = None
    rotation_j: float | None = None
    slip_j: float | None = None
    storage_change_j: float | None = None
    dissipation_j: float | None = None
    residual_j: float | None = None


def replay(samples, *, max_step_s):
    """Trapezoids on adjacent samples only. Return explicit breaks and signed work."""
    if not isfinite(max_step_s) or max_step_s <= 0:
        raise ValueError('Require positive maximum step.')
    from itertools import pairwise
    for a, b in pairwise(samples):
        dt = b.time_s - a.time_s
        if a.context != b.context:
            yield Interval(a, b, 'context')
        elif not (a.valid and b.valid):
            yield Interval(a, b, 'quality')
        elif b.sample != a.sample + 1 or not 0 < dt <= max_step_s:
            yield Interval(a, b, 'gap')
        elif min(a.load_n, b.load_n) == 0:
            yield Interval(a, b, 'unloaded')
        else:
            trans, rot, slip = [dt * (x + y) / 2 for x, y in zip(a.power_w(), b.power_w())]
            change = loss = None
            if a.stored_j is not None and b.stored_j is not None:
                change = b.stored_j - a.stored_j
                loss = slip - change
            if not all(isfinite(x) for x in (trans, rot, slip, change, loss) if x is not None):
                raise ValueError('Work overflow.')
            yield Interval(a, b, None, trans, rot, slip, change, loss, fsum((trans, rot, slip)))
