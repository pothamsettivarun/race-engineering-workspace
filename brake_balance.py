"""Quasi-static brake distribution checks, independent of the transient wheel solver."""
import math

import numpy as np

from wheel_dynamics import G


def axle_demand(front_pressure, rear_pressure, front_gain, rear_gain):
    """Per-axle force = line pressure times the axle's force gain (sum of torque gains / radius)."""
    if (not all(math.isfinite(x) for x in (front_pressure, rear_pressure, front_gain, rear_gain))
            or min(front_pressure, rear_pressure) < 0 or max(front_pressure, rear_pressure) == 0
            or min(front_gain, rear_gain) <= 0):
        raise ValueError('Positive gains and nonzero braking required.')
    front = front_pressure*front_gain
    rear = rear_pressure*rear_gain
    return front, rear, front/(front+rear)


def distribution(params, speed, demand):
    """Flat road, braking magnitudes per vehicle mass. Ignore wheel inertia and drag here."""
    if not math.isfinite(speed) or not math.isfinite(demand) or speed < 0 or demand <= 0:
        raise ValueError('Invalid speed or brake demand.')
    aero = G*params.downforce_at_60_g*(speed/60)**2
    nf0 = G*params.front_static + aero*params.aero_front
    nr0 = G*(1-params.front_static) + aero*(1-params.aero_front)
    h, mu, beta = params.height_over_wheelbase, params.peak_mu, params.front_brake
    nf, nr = nf0+h*demand, nr0-h*demand
    if nr <= 0:
        raise ValueError('Requested deceleration implies axle lift.')
    # At first saturation, beta*a = mu*(nf0+h*a) or (1-beta)*a = mu*(nr0-h*a).
    def limit(load, denominator):
        return mu*load/denominator if denominator > 0 else math.inf
    front = limit(nf0, beta-mu*h)
    rear = limit(nr0, 1-beta+mu*h)
    low, high = max(0., 1-mu*nr/demand), min(1., mu*nf/demand)
    if math.isclose(low, high, rel_tol=0, abs_tol=1e-12):
        low = high = (low+high)/2
    return {'front_load_m_s2': nf, 'rear_load_m_s2': nr,
            'front_mu_required': beta*demand/nf, 'rear_mu_required': (1-beta)*demand/nr,
            'feasible_front_share': [low, high] if low <= high else None,
            'first_limit_m_s2': min(front, rear),
            'first_axle': 'both' if math.isclose(front, rear) else 'front' if front < rear else 'rear'}


def pressure_study(lines, gains):
    """Inspect independent pressure variation before hypothesizing a force split."""
    p = np.asarray(lines, dtype=float)
    if (p.ndim != 2 or p.shape[1] != 4 or len(p) < 2 or not np.isfinite(p).all()
            or (p < 0).any()):
        raise ValueError('Expected four valid wheel pressures.')
    axles = p.reshape(-1, 2, 2).mean(axis=2)
    norms = np.linalg.norm(axles, axis=0)
    if min(norms) <= 0:
        raise ValueError('Both axles require pressure observations.')
    singular = np.linalg.svd(axles/norms, compute_uv=False)
    front = (gains['LF']+gains['RF'])/2
    rear = (gains['LR']+gains['RR'])/2
    if min(front, rear) <= 0:
        raise ValueError('Both axles require positive pressure gains.')
    scenarios = {}
    for relative_gain in (1., 1.25, 1.5, 1.75):
        _, _, share = axle_demand(front, rear, relative_gain, 1.)
        scenarios[f'gain_{relative_gain:.2f}'] = dict(relative_front_gain=relative_gain, front_brake=share)
    return {'samples': len(p), 'normalized_singular_ratio': float(singular[1]/singular[0]),
            'bar_per_unit': {'front': front, 'rear': rear}, 'scenarios': scenarios}
