"""Recheck the Daytona road profile against original logs in an isolated workspace."""
import argparse
from pathlib import Path
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis import analyze, eligible
from corner_map import geo_distance, load_profile, map_for
from lap_comparison import calculate
from live_maps import get_map
from recordings import digest, open_recording, retain


def validate(root, paths, reference):
    profile = load_profile(root, {'metadata': dict(track_id=192, configuration='Road Course')}, builtin=True)
    assert digest(reference) == profile['source']['sha256'], 'Expected the cited Track Maps v0.8 workbook.'
    assert len(get_map(root, 192, 'Road Course')['corners']) == 12
    assert get_map(root, 192, 'Oval')['status'] == 'lap_progress'
    errors, runs, seen = [], [], set()
    for path in paths:
        recording = retain(root, path)
        key = recording['sha256']
        assert key not in seen, 'Duplicate original'
        seen.add(key)
        run = analyze(root/'recordings'/(key+'.ibt'), recording_sha=key)
        run.update(id=key, recording=recording)
        assert str(run['metadata']['track_id']) == '192' and run['metadata']['configuration'] == 'Road Course'
        laps = eligible(run)
        assert laps, f'No eligible laps in input {len(runs)+1}'
        assert map_for(root, run)['status'] == 'validated'
        log = open_recording(root, run)
        for lap in laps:
            a = log.read_samples(['Lat', 'Lon', 'LapDistPct', 'SteeringWheelAngle'],
                                 lap['sample_start'], lap['sample_stop'])
            distance = a['LapDistPct'] * 100
            for turn in profile['corners']:
                offset = abs(distance - turn['reference'])
                near = offset < .2
                where = (len(runs)+1, lap['number'], turn['label'])
                assert near.any(), where
                sign = 1 if turn['direction'] == 'left' else -1
                assert np.median(a['SteeringWheelAngle'][near])*sign > 0, where
                i = np.argmin(offset)
                error = geo_distance(a['Lat'][i], a['Lon'][i], turn['lat'], turn['lon'])
                assert error < 35, (where, error)
                errors.append(error)
        best = min(laps, key=lambda l: l['duration'])
        runs.append((run, best['id']))
    assert len(runs) >= 2, 'Provide at least two distinct recordings.'
    for (a, first), (b, second) in zip(runs, runs[1:]):
        result = calculate(root, a, b, dict(selected_lap_id=first, reference_lap_id=second))
        assert result['provenance']['source'] == 'confirmed corner profile'
        segments = result['segments']
        assert [s['label'] for s in segments if s['kind'] == 'corner'] == [f'T{i}' for i in range(1, 13)]
        pieces = sorted(p for s in segments for p in s['ranges'])
        assert pieces[0][0] == 0 and pieces[-1][1] == 100
        assert all(x[1] == y[0] for x, y in zip(pieces, pieces[1:]))
        for side in ('selected', 'reference'):
            assert abs(sum(s[side]['elapsed_s'] for s in segments) - result[side]['duration']) < 1e-8
            assert result['map'][side]
        assert abs(sum(s['delta_s'] for s in segments) - result['delta_s']) < 1e-8
    print(f'{len(runs)} originals, {len(errors)//12} laps, {len(errors)} steering and GPS checks, '
          f'maximum anchor offset {max(errors):.2f} m, {len(runs)-1} reconciled comparisons.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook', type=Path)
    parser.add_argument('recordings', nargs='+', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        validate(Path(folder), args.recordings, args.workbook)
