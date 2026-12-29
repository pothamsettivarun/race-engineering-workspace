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


def _service_wheel(data, wheel, start, end, rate):
    # Include the last approach sample so a reset on stall entry is observable.
    span = slice(start-1, end)
    surface = _surface(data, wheel, span)
    pressure = data.get(wheel+'pressure')
    if pressure is not None:
        pressure = pressure[span]
        if not np.isfinite(pressure).all() or (pressure <= 0).any() or np.ptp(pressure) == 0:
            pressure = None
    row = {'evidence': 'Unknown'}
    for key, signal in [('surface_c', surface), ('pressure_kpa', pressure)]:
        if signal is not None:
            row[key] = [float(signal[0]), float(signal[-1])]
    odo = data.get(wheel+'odometer')
    if odo is None:
        return row
    odo = odo[span]
    if not np.isfinite(odo).all() or (odo < 0).any() or not odo[0]:
        return row
    drops = np.flatnonzero(odo[1:] < odo[:-1])+1
    if not len(drops):
        row['evidence'] = 'No reset'
    elif len(drops) == 1:
        i = int(drops[0])
        row.update(evidence='Distance drop', sample=start-1+i)
        if odo[i] == 0:
            row['evidence'] = 'Reset only'
            # The pressure channel may update one sample after the odometer.
            j = min(i+1, len(odo)-1) if rate >= 4 else i
            if (pressure is not None and surface is not None and
                    pressure[i-1]-pressure[j] >= 5 and surface[i-1]-surface[j] >= 5):
                row['evidence'] = 'Likely change'
    return row


def service_stops(data, rate):
    """Complete observed stall visits, with sample_stop the first sample outside."""
    if not all(k in data for k in ('PlayerCarInPitStall', 'OnPitRoad', 'SessionNum')):
        return []
    stall = data['PlayerCarInPitStall']
    times = data['SessionTime']
    edges = np.flatnonzero(np.diff(np.r_[False, stall == 1, False]))
    stops = []
    for start, end in edges.reshape(-1, 2).tolist():
        if start == 0 or end == len(stall) or stall[start-1] != 0 or stall[end] != 0:
            continue
        span = slice(start-1, end+1)
        dt = np.diff(times[span])
        session = data['SessionNum'][span]
        duration = float(times[end]-times[start])
        if (not np.all(data['OnPitRoad'][span] == 1) or not np.isfinite(session).all()
                or np.any(session != session[0]) or duration <= 0
                or not np.all((dt >= 0) & (dt <= 2.5/rate))):
            continue
        stops.append(dict(sample_start=start, sample_stop=end, duration_s=duration,
                          wheels={w: _service_wheel(data, w, start, end, rate) for w in WHEELS}))
    return stops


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
