"""Freeze state-matched comparisons and check transfer across distinct iRacing sessions."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import median

from experiment import fingerprint
from tire_service import attach, setup_relation
from thermal_state import RULE
from thermal_windows import LOOKBACK, WINDOWS
from thermal_events import HOLD_S, LONG_HOLD_S, CHANGE_C
from thermal_inputs import MAX_DISTANCE


MIN_LAPS = 3
PROTOCOL = dict(version=1, state=RULE, widths=list(WINDOWS), lookback=LOOKBACK, distance=MAX_DISTANCE,
                holds=[HOLD_S, LONG_HOLD_S], change_c=CHANGE_C, min_laps=MIN_LAPS, response_s=2)


def observations(history):
    """Median event minus control change over two seconds. Only use eligible histories."""
    for hold in ('sustained', 'extended'):
        study = (history.get(hold) or {}).get('windows')
        if not study:
            continue
        if (study.get('state_rule') != RULE or study['seconds'] != list(WINDOWS)
                or study['lookback'] != LOOKBACK):
            raise ValueError('Thermal matching rules differ. Rebuild both inventories.')
        for phase in ('drops', 'rises'):
            for corner, group in study[phase].items():
                state = group['state']
                if not state or state['laps'] < MIN_LAPS:
                    continue
                if state['reference_laps'] != state['laps'] or state['pairs'] != state['laps']:
                    raise ValueError('Repeated event or control lap.')
                value = state['change_c'][WINDOWS.index(2)]
                if not math.isfinite(value):
                    raise ValueError('Nonfinite temperature difference.')
                yield (hold, phase, corner), value


def pair_check(baseline, current, relation):
    """Compare exactly one selected pair of lap-start snapshots, without pooling histories."""
    rows = []
    if relation == 'different':
        for wheel in sorted(baseline.keys() & current.keys()):
            before = dict(observations(baseline[wheel]))
            for key, actual in observations(current[wheel]):
                if key in before:
                    hold, phase, corner = key
                    rows.append(dict(wheel=wheel, hold=hold, phase=phase, corner=corner,
                                     baseline_c=before[key], current_c=actual, error_c=actual-before[key]))
    return dict(relation=relation, min_laps=MIN_LAPS, rows=rows)


def _reduce(groups):
    return {k: median(v) for k, v in groups.items()}


def _record(record, match_setup=False, service_dir=None):
    ctx = record['context']
    mapping = ctx.get('corners')
    if mapping is None:
        raise ValueError('Build the inventory with calibration.py --corners.')
    if mapping['status'] != 'validated' or not mapping.get('revision'):
        return {}
    spec = tuple(record[k] for k in ('car_id', 'track_id', 'configuration', 'build'))
    if any(v is None or str(v).strip() == '' for v in spec):
        return {}
    if match_setup:
        setup = record.get('setup') or {}
        if setup_relation(setup, setup)['status'] != 'same':
            return {}
        spec += (fingerprint(setup['candidates']),)
    if service_dir is not None:
        # Use a shallow private copy of lap rows. Do not annotate the caller's inventory.
        ctx = dict(ctx, laps={k:dict(v) for k,v in ctx['laps'].items()})
        attach(ctx, record['recording_sha256'], service_dir)
    # Each lap snapshot is cumulative. Keep only the final snapshot per wheel origin.
    histories = {}
    for lap in sorted(ctx['laps'].values(), key=lambda x: x['sample_start']):
        for wheel, h in lap['wheel_history'].items():
            histories[wheel, h['sample']] = (h, lap.get('documented_tires', {}).get(wheel))
    grouped = defaultdict(list)
    corners = {c['id']: c for c in mapping['segments'] if c['kind'] == 'corner'}
    for (wheel, _), (h, entry) in histories.items():
        if service_dir is not None and not entry:
            continue
        for (hold, phase, cid), value in observations(h):
            c = corners[cid]
            key = (*spec, mapping['revision'], cid, c['label'], json.dumps(c['ranges']), wheel, hold, phase)
            if service_dir is not None:
                key += (entry['state'],)
            grouped[key].append(value)
    return _reduce(grouped)


def _aggregate(rows):
    cells = defaultdict(list)
    for row in rows:
        for k, value in row.items():
            cells[k].append(value)
    return _reduce(cells)


def _freeze(groups):
    return [dict(key=list(key), change_c=value) for key, value in sorted(_aggregate(groups).items(),
                                                                          key=lambda kv: str(kv[0]))]


def validate(report, reference=None, *, match_setup=False, service_dir=None):
    protocol = dict(PROTOCOL)
    if match_setup or service_dir is not None:
        protocol.update(match_setup=match_setup, match_service=service_dir is not None)
    if not report.get('records'):
        raise ValueError('Empty inventory.')
    if reference is not None and reference.get('protocol') != protocol:
        raise ValueError('Incompatible reference protocol.')
    seen, groups, unknown = set(), defaultdict(list), 0
    for r in report['records']:
        sha, group = r['recording_sha256'], r['session_group']
        if not sha or sha in seen:
            raise ValueError('Missing or duplicate recording identity.')
        seen.add(sha)
        if not group:
            unknown += 1
            continue
        groups[group].append(r)
    if reference is not None and (seen.intersection(reference['recordings']) or
                                  set(groups).intersection(reference['sessions'])):
        raise ValueError('Recording or session reused across development and evaluation.')
    if not groups:
        raise ValueError('No confirmed session IDs available.')
    sessions = {g: _aggregate(_record(r, match_setup, service_dir) for r in rows) for g, rows in groups.items()}
    if reference is None:
        # All files in a group stay on the same side. Hold back the latest whole session.
        ordered = sorted(groups, key=lambda g: (max(r['recorded_at'] for r in groups[g]), g))
        base = _freeze(sessions[g] for g in ordered[:-1])
        targets = ordered[-1:] if len(ordered) > 1 else []
        mode = 'retrospective'
    else:
        base = reference['cells']
        targets = sorted(groups)
        mode = 'separate_inventory'
    scores = []
    for g in targets:
        cells = []
        for ref in base:
            key, baseline = tuple(ref['key']), ref['change_c']
            if key in sessions[g]:
                actual = sessions[g][key]
                cells.append(dict(**ref, observed_c=actual, error_c=actual-baseline))
        scores.append(dict(session=g, recordings=len(groups[g]), available=len(sessions[g]), cells=cells,
                           mae_c=sum(abs(c['error_c']) for c in cells)/len(cells) if cells else None,
                           zero_mae_c=sum(abs(c['observed_c']) for c in cells)/len(cells) if cells else None))
    result = dict(mode=mode, protocol=protocol, unknown_excluded=unknown, sessions=len(groups),
                  eligible_cells={k: len(v) for k,v in sessions.items()}, reference_cells=len(base),
                  scores=scores, status='scored' if any(s['cells'] for s in scores) else 'insufficient_overlap')
    if reference is None:
        result['frozen'] = dict(protocol=protocol, recordings=sorted(seen), sessions=sorted(groups),
                                cells=_freeze(sessions.values()))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('inventory', type=Path)
    cli.add_argument('--reference', type=Path, help='Earlier validation report with frozen development cells')
    cli.add_argument('--match-setup', action='store_true', help='Require identical recorded setup candidates')
    cli.add_argument('--service-dir', type=Path, help='Require matching documented new or reused tire histories')
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    ref = json.loads(args.reference.read_text(encoding='utf8'))['frozen'] if args.reference else None
    if args.service_dir is not None and not args.service_dir.is_dir():
        cli.error('Supply a directory of recording-bound service sheets.')
    result = validate(json.loads(args.inventory.read_text(encoding='utf8')), ref,
                      match_setup=args.match_setup, service_dir=args.service_dir)
    encoded = json.dumps(result, indent=2, allow_nan=False)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(encoded+'\n')
    print(result['mode'], result['status'], result['sessions'], 'sessions,', result['unknown_excluded'],
          'unidentified recordings excluded')


if __name__ == '__main__':
    main()
