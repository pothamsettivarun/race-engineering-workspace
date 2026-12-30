"""Recording-bound service sheets. Keep external attestations separate from telemetry."""
import json
from pathlib import Path
import re

from tire_history import WHEELS


def _text(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 120 and value == value.strip()


def ledger(context, sha, sheet):
    """Validate the entire sheet before associating any entries with a lap."""
    stops = {s['sample_start']:s for s in context['service_stops']}
    if (not isinstance(sheet, dict) or sheet.get('version') != 1 or sheet.get('recording_sha256') != sha
            or not isinstance(sheet.get('entries'), list)):
        raise ValueError('Check service sheet version, recording fingerprint and entries.')
    events = {}
    for item in sheet['entries']:
        if not isinstance(item, dict):
            raise ValueError('Expected a service entry.')
        start, wheel = item.get('sample'), item.get('wheel')
        if type(start) is not int or start != 0 and start not in stops or wheel not in WHEELS:
            raise ValueError('Unknown stall entry sample or wheel.')
        key = (start, wheel)
        if key in events:
            raise ValueError('Duplicate wheel entry at this stop.')
        state, tire, source = item.get('state'), item.get('tire'), item.get('source')
        if state not in ('new','reused','retained') or not _text(tire) or not _text(source):
            raise ValueError('Supply new, reused or retained, a tire ID and a service log reference.')
        if state == 'reused' and not _text(item.get('prior_use')):
            raise ValueError('A reused tire requires a prior use reference.')
        evidence = stops[start]['wheels'][wheel]['evidence'] if start else None
        if state == 'retained':
            if not start or evidence != 'No reset':
                raise ValueError('Retention requires a complete stop without a wheel distance reset.')
        elif start and evidence not in ('Likely change','Reset only','Distance drop'):
            raise ValueError('Installation does not align with a recorded distance change.')
        events[key] = dict(sample=start, wheel=wheel, state=state, tire=tire, source=source,
                           prior_use=item['prior_use'] if state == 'reused' else None)
    used, mounted = set(), {}
    for start in sorted({0, *stops}):
        for wheel in WHEELS:
            if (start, wheel) not in events:
                mounted.pop(wheel, None)
        for wheel in WHEELS:
            row = events.get((start, wheel))
            if row is None:
                continue
            tire = row['tire']
            if row['state'] == 'retained':
                if mounted.get(wheel) != tire:
                    raise ValueError('Retention must continue a documented tire on this wheel.')
            elif row['state'] == 'new' and tire in used:
                raise ValueError('A previously documented tire cannot be new again.')
            mounted[wheel] = tire
            used.add(tire)
        if len(set(mounted.values())) != len(mounted):
            raise ValueError('One tire cannot be fitted to multiple wheels at a stop.')
    return events


def attach(context, sha, directory):
    if not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha):
        raise ValueError('Missing original recording fingerprint.')
    path = Path(directory)/(sha+'.json')
    sheet = dict(version=1, recording_sha256=sha, entries=[])
    if path.exists():
        sheet = json.loads(path.read_text(encoding='utf-8-sig'))
    events = ledger(context, sha, sheet)
    context['service_log'] = dict(recording_sha256=sha, entries=len(events))
    for lap in context['laps'].values():
        records = {}
        observed = {context['service_stops'][i]['sample_start'] for i in lap['stop_indices']}
        lap['service_records'] = [e for (start, wheel), e in sorted(events.items())
                                  if start in observed
                                  or (start == 0 and lap['wheel_history'].get(wheel, {}).get('sample') == 0)]
        for w,h in lap['wheel_history'].items():
            # Only carry a log-start or stop fit through the identical continuous wheel history.
            anchor = events.get((0,w)) if h['sample'] == 0 else None
            for index in lap['stop_indices']:
                stop = context['service_stops'][index]
                if stop['sample_stop'] <= h['sample']:
                    continue
                entry = events.get((stop['sample_start'],w))
                if entry and entry['state'] == 'retained' and anchor and entry['tire'] == anchor['tire']:
                    continue
                anchor = entry if (entry and entry['state'] != 'retained'
                                   and stop['wheels'][w].get('sample') == h['sample']) else None
            if anchor:
                records[w] = anchor
        lap['documented_tires'] = records
    return events


def setup_relation(a, b):
    """Compare candidate values, excluding fuel load and measured readouts."""
    x, y = (r.get('candidates') or {} for r in (a,b))
    if not x or not y or x.keys() != y.keys() or any(
            v is None or not str(v).strip() for v in (*x.values(), *y.values())):
        return dict(status='incomplete', changed=[])
    changed = sorted(k for k in x if x[k] != y[k])
    return dict(status='different' if changed else 'same', changed=changed,
                differences=[[k,x[k],y[k]] for k in changed])
