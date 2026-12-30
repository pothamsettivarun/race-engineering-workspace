"""Build a local development inventory from original IBTs without writing workspace data."""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np

from analysis import analyze
from corner_map import check_profile, load_profile
from lap_comparison import confirmed_corners, partition
from experiment import fingerprint
from recordings import digest
from repeatability import repeated_settings
from setup_evidence import matched_report, source, setup_history
from stint_evidence import CONTROLS, LIMITS, native_context, screened_pairs
from telemetry import IBT


def session_group(weekend):
    # One event may contain many recordings. A missing ID cannot certify a new session.
    value = str(weekend.get('SubSessionID') or '').strip()
    if value.isdecimal() and int(value) > 0:
        return fingerprint(['iRacing', 'SubSessionID', int(value)])
    return None


def control_events(samples, times):
    """Run-length encode scalar channels at their native sample positions, including gaps."""
    events = {}
    for name, signal in samples.items():
        if not len(signal):
            events[name] = []
            continue
        valid = np.isfinite(signal)
        changes = (valid[1:] != valid[:-1]) | (valid[1:] & (signal[1:] != signal[:-1]))
        events[name] = [{'sample': int(i), 'time_s': float(times[i]),
                         'value': float(signal[i]) if valid[i] else None}
                        for i in [0, *(np.flatnonzero(changes) + 1)]]
    return events


def inventory(paths, car_id=None, track_id=None, *, corners=False):
    runs, records, comparisons, seen = {}, [], [], set()
    duplicates = 0
    for path in paths:
        key = digest(path)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        run = analyze(path, recording_sha=key)
        meta = run['metadata']
        if any(v is not None and str(meta[k]) != str(v)
               for k, v in (('car_id', car_id), ('track_id', track_id))):
            continue
        log = IBT(path, False)
        group = session_group(log.session.get('WeekendInfo') or {})
        controls = log.read_samples(['SessionTime', *(n for n in CONTROLS if n in log.headers)])
        times = controls.pop('SessionTime')
        row = source(run)
        segments = []
        if corners:
            profile = load_profile('.', run, builtin=True)
            mapping = check_profile(profile, run, log)
            if mapping['status'] == 'validated':
                segments = partition(confirmed_corners(profile))
        context = native_context(log, row['laps'], segments)
        if corners:
            context['corners'] = dict(status=mapping['status'], revision=(profile or {}).get('revision'),
                                      segments=segments)
        if digest(path) != key:
            raise ValueError('Recording changed during analysis. Retry with a finished recording.')
        record = {**row, 'context': context, 'session_group': group, 'sample_count': log.count,
                  'tick_rate': log.tick_rate, 'controls': control_events(controls, times),
                  'session_conditions': meta['conditions'],
                  'missing_controls': sorted(set(CONTROLS) - set(controls)),
                  'available_channels': meta['available_channels']}
        records.append(record)
        for lap in run['laps']:
            lap.pop('traces', None)
        runs[key] = run

    records.sort(key=lambda r: (r['recorded_at'], r['recording_sha256']))
    for b, a in itertools.combinations(records, 2):
        if any(a[k] != b[k] for k in ('car_id', 'track_id', 'configuration', 'build')):
            continue
        current, baseline = a['recording_sha256'], b['recording_sha256']
        report = matched_report(runs[current], runs[baseline])
        groups = (a['session_group'], b['session_group'])
        report['checks'] = screened_pairs(report['pairs'], a['context'], b['context'])
        report.update(current=current, baseline=baseline,
                      session_relation='unknown' if None in groups else
                      'same' if groups[0] == groups[1] else 'different')
        comparisons.append(report)
    return {'schema': 'calibration-2', 'scope': 'development only', 'context_limits': LIMITS,
            'setup_history': setup_history(records), 'repeatability': repeated_settings(records),
            'selection': 'automatic lap eligibility from originals, no worksheet edits',
            'duplicate_inputs': duplicates, 'records': records, 'comparisons': comparisons}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', type=Path, nargs='*')
    parser.add_argument('--retained', action='store_true', help='Use data/recordings/*.ibt')
    parser.add_argument('--corners', action='store_true', help='Check built-in profiles and group thermal inputs by corner')
    parser.add_argument('--car-id')
    parser.add_argument('--track-id')
    parser.add_argument('--output', required=True, type=Path, help='New private JSON file')
    parser.add_argument('--markdown', type=Path, help='Also write a new private human-readable report')
    args = parser.parse_args()
    if args.markdown and args.markdown.resolve() == args.output.resolve():
        parser.error('Choose separate JSON and Markdown paths.')
    if args.output.exists() or (args.markdown and args.markdown.exists()):
        parser.error('Choose new output paths. Existing files are preserved.')
    if bool(args.files) == args.retained:
        parser.error('Choose explicit files or --retained.')
    paths = sorted(Path('data/recordings').glob('*.ibt')) if args.retained else args.files
    report = inventory(paths, args.car_id, args.track_id, corners=args.corners)
    rows = report['records']
    if not rows:
        parser.error('No matching recordings.')
    payload = json.dumps(report, sort_keys=True, indent=2, allow_nan=False)
    if args.markdown:
        from calibration_report import markdown
        summary = markdown(report)
        with args.markdown.open('x', encoding='utf8', newline='\n') as f:
            f.write(summary)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(payload + '\n')
    print(f"{len(rows)} recordings, {sum(len(r['laps']) for r in rows)} eligible laps, "
          f"{len({r['session_group'] for r in rows if r['session_group']})} known session groups, "
          f"{sum(r['session_group'] is None for r in rows)} ungrouped. Development only.")


if __name__ == '__main__':
    main()
