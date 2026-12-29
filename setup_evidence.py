"""Auditable, condition-matched comparisons for the worksheet and offline research."""
from __future__ import annotations

import heapq
import math
import re
from statistics import median

from analysis import eligible
from experiment import fingerprint, incompatibilities, recording_id

RULES = {'version': 'pairs-1', 'fuel_l': 1.0, 'track_c': 2.0,
         'wetness': 'same known median category', 'direction': 'current minus baseline',
         'objective': 'maximum count, then minimum sum of normalized absolute gaps (millionths)'}
READOUT = re.compile(r'LastHot|LastTemps|TreadRemaining|UpdateCount|CornerWeight|ShockDefl|'
                     r'SpringDefl|SliderDefl|DamperDefl|TorsionBarDefl|RideHeight|'
                     r'AeroCalculator|AeroBalanceCalc|CrossWeight|CenterFrontSplitterHeight')


def snapshot(run):
    groups = {'candidates': {}, 'readouts': {}, 'load': {}}
    for key, value in run['metadata'].get('setup_flat', {}).items():
        group = ('readouts' if READOUT.search(key) else 'load' if key.split(' / ')[-1] == 'FuelLevel'
                 else 'candidates')
        groups[group][key] = value
    candidates = groups['candidates']
    return {**groups, 'candidate_sha256': fingerprint(candidates) if candidates else None}


def setup_differences(current, baseline):
    changes = []
    for group in ('candidates', 'load', 'readouts'):
        a, b = current[group], baseline[group]
        for key in sorted(a.keys() | b.keys()):
            if a.get(key) != b.get(key):
                changes.append({'group': group, 'setting': key,
                                'baseline': b.get(key), 'current': a.get(key)})
    return changes


def setup_history(records):
    """Chronological observations, scoped to car, layout and build. No inferred parentage."""
    history, groups = [], {}
    for record in records:
        key = tuple(record[k] for k in ('car_id', 'track_id', 'configuration', 'build'))
        identified = all(str(v or '').lower() not in ('', 'unknown', '-1', '0') for v in (key[0], key[1], key[3]))
        group = groups.setdefault(key, []) if identified else []
        previous = group[-1] if group else None
        setup = record['setup']
        signature = setup['candidate_sha256']
        first = next((r for r in group if r['setup']['candidate_sha256'] == signature), None) if signature else None
        matches = [r for r in group if r['setup_label'] == record['setup_label'] and
                   r['setup']['candidate_sha256'] and r['setup']['candidate_sha256'] != signature]
        history.append({'recording': record['recording_sha256'],
                        'previous': previous['recording_sha256'] if previous else None,
                        'seen_before': first['recording_sha256'] if first else None,
                        'same_name_different_values': bool(signature and matches and record['setup_label'] != 'Unnamed setup'),
                        'changes': setup_differences(setup, previous['setup'])
                        if previous and signature and previous['setup']['candidate_sha256'] else None})
        group.append(record)
    return history


def lap_input(lap):
    row = {k: lap.get(k) for k in ('id', 'session', 'number', 'sample_start', 'sample_stop', 'duration')}
    for name in ('fuel_start_l', 'TrackTemp', 'TrackWetness', 'AirTemp', 'WindVel'):
        value = lap.get('metrics', {}).get(name)
        row[name] = value if isinstance(value, (float, int)) and math.isfinite(value) else None
    return row


def setup_record(run):
    meta = run['metadata']
    name = str(run.get('notes', {}).get('setup_label') or meta.get('setup_name') or '')
    label = re.sub(r'(?i)\.sto$', '', re.split(r'[/\\]', name)[-1])
    return {'recording_sha256': recording_id(run), 'recorded_at': meta.get('recorded_at'),
            'setup_label': label or 'Unnamed setup',
            **{k: meta.get(k) for k in ('car_id', 'track_id', 'configuration', 'build')},
            'setup': snapshot(run)}


def source(run):
    excluded = set(run.get('notes', {}).get('excluded_laps', []))
    return {**setup_record(run),
            'analysis': {k: run.get('analysis', {}).get(k) for k in ('version', 'importer', 'rules')},
            'laps': [lap_input(l) for l in eligible(run)],
            'omitted': [{**lap_input(l), 'manual': l['id'] in excluded, 'reasons': l.get('reasons', [])}
                        for l in run['laps'] if not l['eligible'] or l['id'] in excluded]}


def _minimum_cost(n, m, edges):
    """Unit-capacity flow. Reverse arcs allow a later lap to displace a greedy match."""
    start, end = n + m, n + m + 1
    graph = [[] for _ in range(end + 1)]

    def add(u, v, cost):
        graph[u].append([v, cost, 1, len(graph[v])])
        graph[v].append([u, -cost, 0, len(graph[u]) - 1])

    for i in range(n):
        add(start, i, 0)
    for j in range(m):
        add(n + j, end, 0)
    for i, j, cost in edges:
        add(i, n + j, cost)
    potential = [0] * len(graph)
    while True:
        dist, prev = [math.inf] * len(graph), [None] * len(graph)
        dist[start] = 0
        queue = [(0, start)]
        while queue:
            d, u = heapq.heappop(queue)
            if dist[u] != d:
                continue
            for k, (v, cost, capacity, _) in enumerate(graph[u]):
                alt = d + cost + potential[u] - potential[v]
                if capacity and alt < dist[v]:
                    dist[v], prev[v] = alt, (u, k)
                    heapq.heappush(queue, (alt, v))
        if prev[end] is None:
            break
        for i, d in enumerate(dist):
            if math.isfinite(d):
                potential[i] += d
        v = end
        while v != start:
            u, k = prev[v]
            arc = graph[u][k]
            arc[2] = 0
            graph[v][arc[3]][2] = 1
            v = u
    return [(i, v - n) for i in range(n) for v, _, cap, _ in graph[i] if n <= v < start and not cap]


def _missing(row):
    if row['duration'] is None or not math.isfinite(row['duration']) or row['duration'] <= 0:
        return 'Invalid lap time'
    if row['fuel_start_l'] is None or row['fuel_start_l'] < 0:
        return 'Missing or invalid starting fuel'
    if row['TrackTemp'] is None:
        return 'Missing track temperature'
    if row['TrackWetness'] not in range(1, 8):
        return 'Missing or ambiguous wetness'
    return None


def _no_partner(row, others, missing):
    valid = [other for other, why in zip(others, missing) if not why]
    if not valid:
        return 'No partner with complete conditions'
    wet = [other for other in valid if row['TrackWetness'] == other['TrackWetness']]
    if not wet:
        return 'Wetness differs'
    fuel = any(abs(row['fuel_start_l'] - other['fuel_start_l']) <= RULES['fuel_l'] for other in wet)
    temp = any(abs(row['TrackTemp'] - other['TrackTemp']) <= RULES['track_c'] for other in wet)
    if not fuel and not temp:
        return 'Fuel and track temperature outside limits'
    if not temp:
        return 'Track temperature outside limit'
    if not fuel:
        return 'Starting fuel outside limit'
    return 'No single lap meets both limits'


def _block(a, b):
    if not a['recording_sha256'] or not b['recording_sha256']:
        return 'Attach both original recordings to verify identity.'
    if a['recording_sha256'] == b['recording_sha256']:
        return 'Choose two different recordings.'
    if str(a['build'] or '').strip().lower() in ('', 'unknown') or a['build'] != b['build']:
        return 'Choose recordings from the same known simulator build.'
    if a['analysis'] != b['analysis'] or not all(a['analysis'].values()):
        return 'Reanalyze both recordings with the same importer and lap rules.'
    if not a['laps'] or not b['laps']:
        return 'Both runs need eligible laps.'
    if len(a['laps']) * len(b['laps']) > 500_000:
        return 'Too many possible pairs. Narrow the eligible laps.'
    return None


def matched_report(current, baseline):
    return match_sources(source(current), source(baseline), ' '.join(incompatibilities(current, baseline)))


def match_sources(a, b, reason=None):
    """Match two normalized sources after the caller has checked car and layout."""
    reason = reason or _block(a, b)
    result = {'rules': RULES.copy(), 'current': a, 'baseline': b, 'reason': reason,
              'changes': setup_differences(a['setup'], b['setup']),
              'leave_one_out_s': None, 'pairs': [], 'median_s': None, 'faster': 0, 'mad_s': None, 'unmatched': []}
    if reason:
        return result
    left, right = a['laps'], b['laps']
    missing = [[_missing(row) for row in side] for side in (left, right)]
    edges = []
    for i, x in enumerate(left):
        if missing[0][i]:
            continue
        for j, y in enumerate(right):
            if missing[1][j] or x['TrackWetness'] != y['TrackWetness']:
                continue
            fuel = abs(x['fuel_start_l'] - y['fuel_start_l']) / RULES['fuel_l']
            temp = abs(x['TrackTemp'] - y['TrackTemp']) / RULES['track_c']
            if fuel <= 1 and temp <= 1:
                edges.append((i, j, round((fuel + temp) * 1_000_000)))
                if len(edges) * min(len(left), len(right)) > 3_000_000:
                    result['reason'] = 'Too many overlapping candidates. Narrow the eligible laps.'
                    return result

    matches = _minimum_cost(len(left), len(right), edges) if edges else []
    for i, j in matches:
        x, y = left[i], right[j]
        result['pairs'].append({'current': x['id'], 'baseline': y['id'],
                                'delta_s': round(x['duration'] - y['duration'], 4)})
    for k, (name, rows) in enumerate((('current', left), ('baseline', right))):
        used = {pair[k] for pair in matches}
        available = {edge[k] for edge in edges}
        for index, row in enumerate(rows):
            if index not in used:
                why = missing[k][index] or ('Partner used by another lap' if index in available
                                             else _no_partner(row, (right, left)[k], missing[1-k]))
                result['unmatched'].append({'side': name, 'id': row['id'], 'reason': why})
    deltas = [pair['delta_s'] for pair in result['pairs']]
    if deltas:
        mid = round(median(deltas), 5)
        if len(deltas) >= 2:
            ordered = sorted(deltas)
            # Dropping either end gives the extremes of all leave-one-pair-out medians.
            result['leave_one_out_s'] = [round(median(ordered[:-1]), 5), round(median(ordered[1:]), 5)]
        result.update(median_s=mid, faster=sum(d < 0 for d in deltas),
                      mad_s=round(median(abs(d - mid) for d in deltas), 5) if len(deltas) >= 2 else None)
    else:
        result['reason'] = 'No eligible laps meet all three condition checks.'
    return result
