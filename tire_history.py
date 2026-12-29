"""Native, per-wheel lap readings. Never interpolate wear or carcass snapshots."""
import numpy as np

WHEELS = ('LF', 'RF', 'LR', 'RR')
UNITS = {'pressure': 'kPa', 'tempL': 'C', 'tempM': 'C', 'tempR': 'C'}
HISTORY_S = 30.


def channels(headers):
    return [w+k for w in WHEELS for k, unit in UNITS.items()
            if headers.get(w+k, {}).get('unit') == unit and headers[w+k]['count'] == 1]


def _surface(data, wheel, span):
    keys = [wheel+'temp'+side for side in 'LMR']
    if any(k not in data for k in keys):
        return None
    tread = np.array([data[k][span] for k in keys], dtype=float)
    if not np.isfinite(tread).all() or (tread <= -273.15).any() or (np.ptp(tread, axis=1) == 0).any():
        return None
    return tread.mean(axis=0)


def _prior(data, wheel, lo, rate):
    """Time-weight the half-open history, clipping its first interval to the exact horizon."""
    if not all(k in data for k in ('OnPitRoad', 'SessionNum', wheel+'odometer')):
        return None
    t = data['SessionTime']
    boundary = t[lo]-HISTORY_S
    start = lo
    while start > 0 and t[start] > boundary:
        dt = t[start]-t[start-1]
        if not 0 < dt <= 1.5/rate:
            return None
        start -= 1
    if t[start] > boundary or start == lo:
        return None
    span = slice(start, lo+1)
    if np.any(data['OnPitRoad'][span] != 0) or np.any(data['SessionNum'][span] != data['SessionNum'][lo]):
        return None
    odo = data[wheel+'odometer'][span]
    if not np.isfinite(odo).all() or (odo < 0).any() or (np.diff(odo) < 0).any():
        return None
    temps = _surface(data, wheel, slice(start, lo))
    if temps is None:
        return None
    dt = np.diff(t[span]).astype(float)
    dt[0] = t[start+1]-boundary
    return float(temps @ dt/HISTORY_S)


def lap_readings(data, lo, hi, rate, continuous):
    if not continuous:
        return {}
    readings = {}
    for w in WHEELS:
        pressure = data.get(w+'pressure')
        row = {}
        if pressure is not None:
            p = pressure[lo:hi]
            if np.isfinite(p).all() and (p > 0).all() and np.ptp(p) > 0:
                row['pressure_kpa'] = [float(p[0]), float(p[-1])]
        surface = _surface(data, w, slice(lo, hi))
        if surface is not None:
            row['surface_c'] = [float(surface[0]), float(surface[-1])]
            row['peak_c'] = float(surface.max())
            row['prior_c'] = _prior(data, w, lo, rate)
        if row:
            readings[w] = row
    return readings
