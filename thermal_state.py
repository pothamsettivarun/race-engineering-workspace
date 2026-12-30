"""Pre-input tire observations and fixed limits for thermal controls."""
from statistics import median

import numpy as np


RULE = dict(version=1, lead_s=3, history_s=10, surface_c=3., mean_c=3., distance_m=10000.)


def initial_state(index, keys, origin, sample):
    """Last held reading before the input window, plus the preceding time-weighted mean."""
    d = index.data
    odo = d.get(keys[0][:2]+'odometer')
    if odo is None:
        return None
    t = d['SessionTime']
    end = float(t[sample])-RULE['lead_s']
    start = end-RULE['history_s']
    clock = t[origin:sample+1]
    left = origin+int(clock.searchsorted(start, side='right'))-1
    last = origin+int(clock.searchsorted(end))-1
    if left < origin or last < left:
        return None
    ticks = np.diff(t[left:sample+1])
    if (not np.all((ticks > 0) & (ticks <= index.max_dt)) or np.any(d['OnPitRoad'][left:sample+1] != 0)):
        return None
    meters = odo[left:last+1]
    tread = np.array([d[k][left:last+1] for k in keys], dtype=float)
    if (not np.isfinite(meters).all() or np.any(meters < 0) or np.any(np.diff(meters) < 0)
            or not np.isfinite(tread).all() or np.any(tread <= -273.15)):
        return None
    weights = np.diff(np.r_[start, t[left+1:last+1], end])
    surface = tread.mean(axis=0)
    return dict(sample=last, surface_c=float(surface[-1]), mean_c=float(surface @ weights/RULE['history_s']),
                distance_m=float(odo[last]))


def distance(a, b):
    gaps = {k: abs(a[k]-b[k]) for k in ('surface_c', 'mean_c', 'distance_m')}
    if any(value > RULE[k] for k, value in gaps.items()):
        return None
    return sum((v/RULE[k])**2 for k, v in gaps.items()), gaps


def balance(rows):
    if not rows:
        return None
    return {k: median(r['gaps'][k] for r in rows) for k in rows[0]['gaps']}
