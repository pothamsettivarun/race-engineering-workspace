"""Association of asynchronously published field times with observed line crossings."""
from __future__ import annotations

import statistics

SETTLE_SECONDS = 4.0
MATCH_SECONDS = .25


def advance(car, idx, number, lap, sdk_time, now, *, valid=True, gap=False):
    """Return completed journal entries. Never use a previous result as a fresh pace sample."""
    entries = []
    previous = car.get('completed')
    last = car.get('reported_time')
    changed = sdk_time != last
    crossed = previous is not None and lap is not None and lap > previous
    jump = (lap is None or previous is None or lap < previous or lap > previous+1)
    pending = car.get('pending_time')

    def finish(item, seconds, source):
        entry = {k: item[k] for k in ('car_idx','number','lap','session_time')}
        entry.update(time=seconds, source=source)
        car['laps'].append(entry)
        entries.append(entry)
        if seconds and item['valid'] and source != 'unavailable':
            car['pace'].append(seconds)
        car['pending_time'] = None

    if pending and (gap or jump or crossed):
        finish(pending, None, 'unavailable')
        pending = None
    if gap or jump:
        car['lap_time_blocked'] = True
        car['last_crossing'] = None
        car['pace'].clear()
        car['clean_period'] = False
    if not valid: car['clean_period'] = False
    if crossed and not jump and not gap:
        car['lap_time_blocked'] = False
        start = car.get('last_crossing')
        measured = now-start if start is not None and now > start else None
        pending = car['pending_time'] = dict(car_idx=idx, number=number, lap=int(lap),
            session_time=now, duration=measured, valid=car.get('clean_period', False) and valid,
            invalid=False)
        car['last_crossing'] = now
        car['clean_period'] = valid
    if pending:
        duration = pending['duration']
        if changed and sdk_time is None: pending['invalid'] = True
        if changed and sdk_time and (duration is None or abs(duration-sdk_time) <= MATCH_SECONDS):
            finish(pending, sdk_time, 'simulator')
        elif now - pending['session_time'] >= SETTLE_SECONDS:
            # Identical consecutive lap times may never trigger a value change.
            # Use the independently measured interval only if the SDK agrees.
            if duration and sdk_time and not pending['invalid'] and abs(duration-sdk_time) <= MATCH_SECONDS:
                finish(pending, duration, 'observed crossing')
            else:
                finish(pending, None, 'unavailable')
    car['reported_time'] = sdk_time
    return entries


def observed_pace(car):
    return statistics.median(car['pace']) if car['pace'] else None
