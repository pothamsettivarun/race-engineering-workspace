"""Cross-event comparisons of the same recorded setup candidates."""
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median

from experiment import fingerprint
from setup_evidence import match_sources


def scope(row):
    return tuple(row[k] for k in ('car_id', 'track_id', 'configuration', 'build')) + (fingerprint(row['analysis']),)


def signature(row):
    return row['setup']['candidate_sha256']


def _pool(rows):
    """Give each eligible lap a recording-scoped ID before one-to-one matching."""
    laps = []
    for row in rows:
        for lap in row['laps']:
            laps.append({**lap, 'id': f"{row['recording_sha256']}:{lap['id']}"})
    return {**rows[0], 'laps': laps}


def _summary(events):
    values = sorted(e['median_s'] for e in events if e['median_s'] is not None)
    if len(values) < 2:
        return None
    mid = median(values)
    return {'median_s': mid, 'faster': sum(v < 0 for v in values), 'slower': sum(v > 0 for v in values),
            'mad_s': median(abs(v-mid) for v in values),
            'drop_event_s': [median(values[:-1]), median(values[1:])]}


def event_report(records, current, baseline):
    """One A/B contrast per known event. Never create an A/B result between events."""
    a, b = signature(current), signature(baseline)
    if not a or not b:
        raise ValueError('Both runs need recorded setup settings.')
    if scope(current) != scope(baseline) or not all(current['analysis'].values()):
        raise ValueError('Use the same car, layout, build and analysis rules.')
    if any(str(v or '').strip().lower() in ('', 'unknown', '0', '-1')
           for v in (current['build'], current['track_id'], current['car_id'])):
        raise ValueError('Unknown car, layout or build.')
    groups = defaultdict(lambda: defaultdict(list))
    excluded = Counter()
    seen = {}
    for row in records:
        if scope(row) != scope(current) or signature(row) not in (a, b):
            continue
        key = row.get('recording_sha256')
        if not key:
            excluded['missing_original'] += 1
            continue
        if key in seen:
            excluded['duplicate'] += 1
            continue
        seen[key] = row
        if not row.get('session_group'):
            excluded['unknown_event'] += 1
            continue
        if not row['laps']:
            excluded['no_laps'] += 1
            continue
        groups[row['session_group']][signature(row)].append(row)

    def order(row):
        return (row['recorded_at'] or '', row['recording_sha256'])

    def entry(group):
        return [v for rows in groups[group].values() for v in rows]

    ordered = sorted(groups, key=lambda g: min(map(order, entry(g))))
    same = a == b
    events = []
    for group in ordered:
        left = sorted(groups[group][a], key=order)
        right = sorted(groups[ordered[0] if same else group][b], key=order)
        event = {'group': group, 'date': min(map(order, entry(group)))[0],
                 'current': [r['recording_sha256'] for r in left],
                 'baseline': [r['recording_sha256'] for r in right],
                 'pairs': [], 'median_s': None, 'reason': None}
        if same and group == ordered[0]:
            event['reason'] = 'Reference event'
        elif not left or not right:
            event['reason'] = 'Missing current setup' if not left else 'Missing baseline setup'
        else:
            report = match_sources(_pool(left), _pool(right))
            event.update({k: report[k] for k in ('pairs', 'median_s', 'reason')})
            for side in ('current', 'baseline'):
                labels = {l['id']: f"S{l['session']} L{l['number']}" for l in report[side]['laps']}
                for pair in event['pairs']:
                    pair[side + '_lap'] = labels[pair[side]]
        events.append(event)
    used = sum(e['median_s'] is not None for e in events)
    return {'mode': 'drift' if same else 'contrast', 'events': events, 'used': used,
            'scope': {k: current[k] for k in ('car_id', 'track_id', 'configuration', 'build', 'analysis')},
            'excluded': dict(excluded), 'current': a, 'baseline': b,
            'summary': None if same else _summary(events)}


def repeated_settings(records):
    """Inventory entries retain their chronological order for setup direction."""
    cohorts = defaultdict(list)
    for row in records:
        if (signature(row) and row.get('session_group') and row['laps'] and all(row['analysis'].values())
                and all(str(row[k] or '').strip().lower() not in ('', 'unknown', '0', '-1')
                        for k in ('car_id', 'track_id', 'build'))):
            cohorts[scope(row)].append(row)
    results = []
    for cohort in cohorts.values():
        representatives, appearances = {}, defaultdict(set)
        for row in cohort:
            key = signature(row)
            representatives.setdefault(key, row)
            appearances[key].add(row['session_group'])
        repeated = [key for key, groups in appearances.items() if len(groups) >= 2]
        for key in repeated:
            row = representatives[key]
            results.append(event_report(records, row, row))
        for b, a in combinations(repeated, 2):
            if len(appearances[a] & appearances[b]) >= 2:
                results.append(event_report(records, representatives[a], representatives[b]))
    return results
