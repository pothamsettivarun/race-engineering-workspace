"""Offline rolling-speed evidence. Keep coast and powered observations separate."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

import numpy as np

from brake_channels import WHEELS, rolling_coverage
from maneuver_replay import check_split, load_samples

REQUIRED = {**{p+'brakeLinePress': 'bar' for p in WHEELS}, **{p+'speed': 'm/s' for p in WHEELS},
            'Gear': '', 'Throttle': '%', 'Brake': '%', 'ThrottleRaw': '%', 'BrakeRaw': '%',
            'BrakeABSactive': '', 'Speed': 'm/s', 'SessionTime': 's', 'LatAccel': 'm/s^2'}
PHASES = ('coast', 'powered')
PRESSURE_EPS_BAR = .0001
BAND_M_S = 5
MIN_LAPS = 3
MIN_BIN_S = .25


def _blocks(indices):
    if indices.size:
        yield from np.split(indices, np.flatnonzero(np.diff(indices) != 1)+1)


def _clear_windows(clock, candidates, pressure, tolerance, min_duration):
    for candidate in candidates:
        start, stop = candidate['start'], candidate['stop']
        for ix in _blocks(np.flatnonzero(pressure[start:stop] <= tolerance)+start):
            duration = float(clock[ix[-1]]-clock[ix[0]])
            if duration >= min_duration-1e-7:
                yield dict(lap_id=candidate['lap_id'], gear=candidate['gear'], start=int(ix[0]),
                           stop=int(ix[-1])+1, duration_s=duration)


def observations(data, laps, rate):
    """Split existing candidates again at every pressure interruption, then by speed."""
    coverage = rolling_coverage(data, laps, 1/rate)
    clock = data['SessionTime']
    speed = data['Speed'].astype(float)
    pressure = np.maximum.reduce([np.abs(data[w+'brakeLinePress']) for w in WHEELS])
    result = {}
    for phase in PHASES:
        candidates = coverage[phase]['windows']
        interrupted = sum(not np.all(pressure[w['start']:w['stop']] <= PRESSURE_EPS_BAR) for w in candidates)
        windows = list(_clear_windows(clock, candidates, pressure, PRESSURE_EPS_BAR, coverage['min_duration_s']))
        segments = []
        for i, window in enumerate(windows):
            ix = np.arange(window['start'], window['stop'])
            bands = np.floor(speed[ix]/BAND_M_S).astype(int)*BAND_M_S
            for part in np.split(ix, np.flatnonzero(np.diff(bands))+1):
                if clock[part[-1]]-clock[part[0]] < MIN_BIN_S-1e-7:
                    continue
                v = speed[part]
                deficit = {w: float(np.median(1-data[w+'speed'][part]/v)) for w in WHEELS}
                segments.append(dict(lap_id=window['lap_id'], gear=window['gear'], window=i,
                                     start=int(part[0]), stop=int(part[-1])+1,
                                     band_m_s=int(v[0]//BAND_M_S)*BAND_M_S, deficit=deficit))
        result[phase] = dict(candidates=len(candidates), pressure_affected=interrupted, windows=windows,
                             at_least_one_second=sum(w['duration_s'] >= 1.-1e-7 for w in windows),
                             segments=segments)
    sensitivity = []
    for tolerance in (PRESSURE_EPS_BAR, .01, .1, .5):
        durations = [w['duration_s'] for w in _clear_windows(clock, coverage['coast']['windows'], pressure,
                                                             tolerance, coverage['min_duration_s'])]
        sensitivity.append(dict(tolerance_bar=tolerance, count=len(durations), duration_s=sum(durations),
                                at_least_one_second=sum(d >= 1.-1e-7 for d in durations)))
    result['coast_pressure_sensitivity'] = sensitivity
    result['selection'] = {k: v for k, v in coverage.items() if k not in PHASES}
    return result


def _lap_values(segments):
    grouped = defaultdict(list)
    for s in segments:
        grouped[s['gear'], s['band_m_s'], s['lap_id']].append(s['deficit'])
    for (gear, band, lap), rows in sorted(grouped.items()):
        yield dict(gear=gear, band_m_s=band, lap_id=lap,
                   deficit={w: median(row[w] for row in rows) for w in WHEELS})


def reference(segments):
    """One vote per lap in each gear and speed band. Withhold sparse estimates."""
    groups = defaultdict(list)
    for row in _lap_values(segments):
        groups[row['gear'], row['band_m_s']].append(row)
    cells = []
    for (gear, band), rows in groups.items():
        stats = {}
        if len(rows) >= MIN_LAPS:
            for w in WHEELS:
                values = [r['deficit'][w] for r in rows]
                center = median(values)
                stats[w] = dict(median=center, mad=median(abs(v-center) for v in values))
        cells.append(dict(gear=gear, band_m_s=band, laps=len(rows), wheels=stats))
    return cells


def constant_reference(cells):
    """Compare against one typical offset per wheel across the supported cells."""
    supported = [c['wheels'] for c in cells if c['wheels']]
    if not supported:
        return {}
    return {w: median(s[w]['median'] for s in supported) for w in WHEELS}


def score(segments, cells):
    constant = constant_reference(cells)
    lookup = {(c['gear'], c['band_m_s']): c['wheels'] for c in cells}
    rows = list(_lap_values(segments))
    supported = []
    for row in rows:
        stats = lookup.get((row['gear'], row['band_m_s']))
        if not stats:
            row['reason'] = 'insufficient laps' if stats is not None else 'unseen gear or speed band'
            continue
        row['constant_residual'] = {w: row['deficit'][w]-constant[w] for w in WHEELS}
        row['residual'] = {w: row['deficit'][w]-stats[w]['median'] for w in WHEELS}
        supported.append(row)
    errors = {}
    if supported:
        for w in WHEELS:
            errors[w] = {key: median(abs(row[key][w]) for row in supported)
                         for key in ('deficit', 'constant_residual', 'residual')}
    return dict(lap_bands=rows, supported=len(supported), unsupported=len(rows)-len(supported),
                constant_reference=constant,
                median_absolute_fraction=errors)


def build_report(records, directory):
    relation = check_split(records)
    report = dict(version='rolling-study-1', scope='development only', session_relation=relation,
                  identity={k: records[0][k] for k in ('car_id', 'track_id', 'configuration', 'build', 'analysis')},
                  rules=dict(pressure_epsilon_bar=PRESSURE_EPS_BAR, band_width_m_s=BAND_M_S,
                             min_band_seconds=MIN_BIN_S, min_fit_laps=MIN_LAPS),
                  assumptions=['Deficit is 1 minus recorded wheel speed divided by vehicle speed.',
                               'Powered readings cannot calibrate free rolling. In-gear coasts can include engine braking.',
                               'No effective radius, physical slip or grip inferred.'], evaluation=[])
    for i, record in enumerate(records):
        data, rate = load_samples(record, directory, required_channels=REQUIRED)
        obs = observations(data, record['laps'], rate)
        obs.update(recording=record['recording_sha256'], setup=record['setup_label'],
                   session_group=record['session_group'])
        if i == 0:
            report['fit'] = obs
            report['reference'] = {p: reference(obs[p]['segments']) for p in PHASES}
        else:
            for phase in PHASES:
                obs[phase]['score'] = score(obs[phase]['segments'], report['reference'][phase])
            report['evaluation'].append(obs)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('inventory', type=Path)
    cli.add_argument('--fit', type=int, required=True)
    cli.add_argument('--evaluate', type=int, nargs='+', required=True)
    cli.add_argument('--recordings', type=Path, default=Path('data/recordings'))
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    inventory = json.loads(args.inventory.read_text(encoding='utf8'))
    indices = [args.fit, *args.evaluate]
    if inventory.get('schema') != 'calibration-2' or not all(1 <= i <= len(inventory['records']) for i in indices):
        cli.error('Use a calibration inventory and one-based recording numbers.')
    if args.output.exists():
        cli.error('Choose a new output path.')
    report = build_report([inventory['records'][i-1] for i in indices], args.recordings)
    payload = json.dumps(report, allow_nan=False, indent=2, sort_keys=True)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(payload+'\n')
    print('Session separation:', report['session_relation'])
    for phase in PHASES:
        print(phase, 'supported training cells:', sum(bool(c['wheels']) for c in report['reference'][phase]))
        for i, run in zip(indices, [report['fit'], *report['evaluation']], strict=True):
            group = run[phase]
            print('R'+str(i), group['candidates'], 'candidates,', len(group['windows']), 'clear windows,',
                  group['at_least_one_second'], 'lasting at least 1 s')
            if 'score' in group:
                s = group['score']
                print('  lap bands:', s['supported'], 'scored,', s['unsupported'], 'unsupported')


if __name__ == '__main__':
    main()
