"""Offline energy-balance prototype. No fitted tire properties or grip feedback."""
import numpy as np

NODES = ('skin_l','skin_m','skin_r','tread_l','tread_m','tread_r','carcass','gas','rim')
# Each edge conducts heat in both directions. Values are caller-supplied W/K.
EDGES = ((0,3),(1,4),(2,5),(3,4),(4,5),(3,6),(4,6),(5,6),(6,7),(7,8),(6,8))


def _array(values, n):
    a = np.asarray(values, dtype=float)
    if a.shape != (n,) or not np.isfinite(a).all():
        raise ValueError(f'Expected {n} finite inputs.')
    return a


def advance(temperatures_k, dt_s, *, capacities_j_k, conductance_w_k, road_k, air_k,
            road_w_k, air_w_k, slip_w, tire_fraction, flex_w, hub_w):
    """Implicit step. Heat rates are interval means. Fixed gas mass and volume."""
    old = _array(temperatures_k, len(NODES))
    capacity = _array(capacities_j_k, len(NODES))
    g = _array(conductance_w_k, len(EDGES))
    road = np.r_[_array(road_w_k, 3), np.zeros(6)]
    air = _array(air_w_k, len(NODES))
    slip = _array(slip_w, 3)
    part = _array(tire_fraction, 3)
    if (not np.isfinite([dt_s,road_k,air_k,flex_w,hub_w]).all()
            or min(dt_s,road_k,air_k,old.min(),capacity.min()) <= 0
            or min(g.min(),air.min(),road.min(),slip.min(),part.min(),flex_w) < 0
            or part.max() > 1 or air[7] != 0):
        raise ValueError('Invalid heat network, absolute temperature or power partition.')
    source = np.r_[slip*part, np.zeros(3), flex_w, 0., hub_w]
    a = np.diag(capacity/dt_s+road+air)
    for (i,j), k in zip(EDGES, g):
        a[i,i] += k
        a[j,j] += k
        a[i,j] -= k
        a[j,i] -= k
    new = np.linalg.solve(a, capacity/dt_s*old+source+road*road_k+air*air_k)
    if not np.isfinite(new).all() or np.min(new) <= 0:
        raise ValueError('Invalid thermal state after integration.')
    energy = dict(slip=float(dt_s*(slip@part)), flex=float(flex_w*dt_s), hub=float(hub_w*dt_s),
                  road=float(dt_s*(road@(road_k-new))), air=float(dt_s*(air@(air_k-new))))
    change = float(capacity@(new-old))
    return dict(temperatures_k=new.tolist(), exchange_j=energy, stored_j=change,
                balance_error_j=change-sum(energy.values()), slip_to_road_j=float(dt_s*(slip@(1-part))),
                fixed_volume_pressure_ratio=float(new[7]/old[7]))
