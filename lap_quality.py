"""Shared timing-line evidence for recorded laps. Raw SDK samples are never altered."""
from __future__ import annotations

import numpy as np

RULES = 'crossings-4'
# Fraction of a lap. Only one sample either side of a verified increment
# may be outside the expected range. Each lap needs its own SDK timing.
LINE_EPSILON = .00005
CAUTION = 8 | 16 | 256 | 16384 | 32768


def gap_limit(tick_rate):
    return max(.5, 3 / tick_rate)


def distance_view(raw, *, correct_finish=True):
    """Keep the derived axis in [0, 1), reserving 1 for the timed finish."""
    axis = np.array(raw, dtype=float, copy=True)
    if len(axis) and -LINE_EPSILON <= axis[0] < 0:
        axis[0] = 0
    if correct_finish and len(axis) and 1 <= axis[-1] <= 1 + LINE_EPSILON:
        axis[-1] = np.nextafter(1., 0.)
    return axis


def crossing(ch, i, tick_rate):
    time, dist, lap = (ch[k] for k in ('SessionTime','LapDistPct','Lap'))
    session = ch.get('SessionNum')
    if not (0 <= i < len(time) and -LINE_EPSILON <= dist[i] < .03): return False
    if i == 0: return dist[i] >= 0
    if not (.97 < dist[i-1] <= 1 + LINE_EPSILON and lap[i] == lap[i-1]+1
            and (session is None or session[i] == session[i-1])
            and 0 <= time[i]-time[i-1] <= gap_limit(tick_rate)):
        return False
    overshoot = dist[i-1] >= 1
    if overshoot:
        # Verify forward travel into the line, even when checking the next lap.
        if (i < 2 or not .97 < dist[i-2] < 1 or lap[i-2] != lap[i-1]
                or (session is not None and session[i-2] != session[i-1])
                or not 0 <= time[i-1]-time[i-2] <= gap_limit(tick_rate)
                or dist[i] < 0 or 'LapCompleted' not in ch):
            return False
    if dist[i] < 0 or overshoot:
        # A spawn, reset or reverse crossing is not numerical jitter.
        completed = ch.get('LapCompleted')
        if completed is not None and completed[i] != completed[i-1]+1: return False
        if i+1 >= len(time) or not 0 <= dist[i+1] < .03 or lap[i+1] != lap[i]: return False
        if overshoot and dist[i+1] < dist[i]: return False
        if session is not None and session[i+1] != session[i]: return False
        if not 0 <= time[i+1]-time[i] <= gap_limit(tick_rate): return False
    return True


def sdk_timing(ch, stop, duration, tick_rate):
    """Wait within the next lap for the SDK result, which can lag the line."""
    raw, time = ch.get('LapLastLapTime'), ch['SessionTime']
    if raw is None or stop >= len(time): return {'status': 'unavailable'}
    end = min(len(time), stop + 1 + tick_rate*5)
    lag = time[stop:end]-time[stop]
    valid = (lag >= 0) & (lag <= 5) & (ch['Lap'][stop:end] == ch['Lap'][stop])
    if 'SessionNum' in ch:
        valid &= ch['SessionNum'][stop:end] == ch['SessionNum'][stop]
    if len(valid) > 1:
        dt = np.diff(time[stop:end])
        valid[1:] &= (dt >= 0) & (dt <= gap_limit(tick_rate))
    count = int(np.logical_and.accumulate(valid).sum())
    values = raw[stop:stop+count]
    positive = np.flatnonzero(np.isfinite(values) & (values > 0))
    changed = np.flatnonzero(values != raw[stop-1])
    # Prefer a newly published result even if the previous time was close.
    # An unchanged value can corroborate identical successive times.
    if len(changed):
        positive = positive[positive >= changed[0]]
    if not len(positive):
        return {'status': 'invalid' if len(changed) and values[-1] < 0 else 'unavailable'}
    i = int(positive[0])
    error = abs(float(values[i])-duration)
    consistent = error <= max(.12, 2/tick_rate)
    return {'status': 'matched' if consistent else 'mismatch',
            'seconds': float(values[i]), 'delay_seconds': round(float(lag[i]), 4),
            'sample': stop+i, 'difference_seconds': round(error, 5),
            'updated': bool(len(changed))}


def forward_jump(delta, dt):
    """Flag discontinuities within a lap, not ordinary corner cutting or timing-line wraps."""
    # Allow 3% projection noise or four times the mean progress of the
    # shortest representative lap (15 s) for low-rate samples and gaps.
    limit = np.minimum(.5, np.maximum(.03, 4 * dt / 15))
    return bool(np.any(delta > limit))


def assess(ch, start, stop, tick_rate, *, correct_finish=True, check_progress=True):
    """Classify alignment independently from representative-pace exclusions."""
    time, dist, lap = (ch[k] for k in ('SessionTime','LapDistPct','Lap'))
    session = ch.get('SessionNum')
    ended = (stop < len(time) and lap[stop] == lap[start]+1
             and (session is None or session[stop] == session[start]))
    last = stop if ended else stop-1
    duration = float(time[last]-time[start])
    timing = sdk_timing(ch, stop, duration, tick_rate) if ended else {'status': 'unavailable'}
    d = distance_view(dist[start:stop], correct_finish=correct_finish)
    dt = np.diff(time[start:last+1])
    delta = np.diff(d)
    gap = bool(np.any(dt > gap_limit(tick_rate)))
    jumped = check_progress and forward_jump(delta, dt[:len(delta)])
    aligned = (ended and not jumped and crossing(ch, start, tick_rate) and crossing(ch, stop, tick_rate)
               and .97 < d[-1] < 1 and np.isfinite(d).all()
               and np.all((delta >= 0) & (delta <= .5)) and np.all(dt >= 0) and not gap)
    overshoot = (start > 0 and dist[start-1] >= 1) or (ended and dist[stop-1] >= 1)
    if overshoot and not correct_finish:
        aligned = False
    corrected = bool(dist[start] < 0 or (ended and dist[stop] < 0) or overshoot)
    reasons = []
    if not aligned: reasons.append('Partial lap / outlap / discontinuity')
    if jumped: reasons.append('Abrupt forward jump in lap distance')
    if gap: reasons.append('Telemetry gap')
    if duration < 15: reasons.append('Too short for a representative lap')
    if aligned and corrected and timing['status'] != 'matched':
        reasons.append('Timing-line correction requires matching simulator time')
        aligned = False
    elif aligned and timing['status'] == 'mismatch':
        reasons.append('Simulator lap time disagrees with recorded interval')
    elif aligned and timing['status'] == 'invalid':
        reasons.append('Simulator reported an invalid lap time')
    if 'OnPitRoad' in ch and np.any(ch['OnPitRoad'][start:stop] > 0):
        reasons.append('Pit lane')
    if 'PlayerTrackSurface' in ch and np.any(ch['PlayerTrackSurface'][start:stop] <= 0):
        reasons.append('Off track / not in world')
    if 'PlayerCarMyIncidentCount' in ch:
        incidents = ch['PlayerCarMyIncidentCount'][max(0, start-1):stop+1]
        if np.any(np.diff(incidents) > 0): reasons.append('Incident counter increased')
    if 'SessionFlags' in ch and np.any(ch['SessionFlags'][start:stop].astype(np.uint32) & CAUTION):
        reasons.append('Caution or red flag')
    return {'complete': bool(aligned), 'duration': duration, 'ended': bool(ended), 'reasons': reasons,
            'timing': timing, 'corrected_boundary': bool(aligned and corrected)}
