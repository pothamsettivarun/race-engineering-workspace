"""Play private player channels through the collector, without starting the SDK."""
import argparse
from collections import Counter
from pathlib import Path
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis import analyze
from live import LiveService
from recordings import digest
from telemetry import IBT


class DiskOnly:
    def read(self):
        raise AssertionError('This check must never poll the simulator.')

    def close(self):
        pass


FIELDS = ('SessionTime SessionNum SessionState SessionTick SessionFlags SessionTimeRemain '
          'SessionLapsRemainEx SessionLapsTotal SessionUniqueID Lap LapCompleted LapDistPct '
          'LapLastLapTime LapBestLapTime FuelLevel OnPitRoad PlayerTrackSurface '
          'PlayerCarMyIncidentCount IsOnTrack PlayerCarIdx Speed PitstopActive PlayerCarInPitStall').split()


def play(log, ch, stride):
    metadata = dict(log.session)
    info = dict(metadata.get('DriverInfo') or {})
    # IBTs do not supply a complete field feed. Never invent opponent positions.
    info['Drivers'] = [d for d in info.get('Drivers', []) if d.get('CarIdx') == info.get('DriverCarIdx')]
    metadata['DriverInfo'] = info
    with tempfile.TemporaryDirectory() as root:
        now = 0.
        live = LiveService(Path(root), source=DiskOnly(), clock=lambda:now)
        observed, previous, index = {}, None, None
        try:
            for i in range(0, log.count, stride):
                now = i / log.tick_rate
                frame = {key:values[i].item() for key,values in ch.items()}
                live.ingest({'values':frame,'metadata':metadata})
                latest = live.laps[-1] if live.laps else None
                if latest is not None and latest is not previous:
                    if previous is None or latest['session_time'] != previous['session_time']:
                        index = i
                    observed[index] = latest
                previous = latest
            assert not live.pit.enabled
        finally:
            live.close()
        if index is not None and live.laps:
            observed[index] = live.laps[-1]
        return observed


def check(path):
    sha = digest(path)
    log = IBT(path, False)
    if log.tick_rate < 20 or log.tick_rate % 20:
        raise ValueError('Expected an IBT sampled at a whole multiple of 20 Hz.')
    stride = log.tick_rate // 20
    ch = log.read_samples([key for key in FIELDS if key in log.headers])
    required = {'LapCompleted','FuelLevel','LapLastLapTime','SessionFlags','PlayerTrackSurface',
                'IsOnTrack','PlayerCarMyIncidentCount','OnPitRoad'}
    if required - ch.keys():
        raise ValueError('Missing channels: '+', '.join(sorted(required-ch.keys())))
    run = analyze(path, recording_sha=sha)
    observed = play(log, ch, stride)
    counts = Counter(frames=len(range(0,log.count,stride)), samples=log.count)
    max_time = max_burn = 0.
    clock, fuel = ch['SessionTime'], ch['FuelLevel']
    for lap in run['laps']:
        start, stop = lap['sample_start'], lap['sample_stop']
        first, last = (int(np.ceil(i/stride))*stride for i in (start,stop))
        current = observed.get(last)
        if not lap['eligible']:
            if current and current['eligible']:
                counts['live_only'] += 1
                if lap['timing']['status'] in ('mismatch','invalid'):
                    raise AssertionError(f"Lap {lap['number']} entered Live fuel with conflicting simulator timing.")
            continue
        burn = float(fuel[start])-float(fuel[stop])
        assert abs(lap['metrics']['fuel_used_l']-burn) < .00001
        counts['import_eligible'] += 1
        if not current or not current['eligible']:
            counts['no_positive_burn' if burn <= 0 else 'import_only'] += 1
            continue
        assert current['number'] == lap['number']
        assert abs(current['duration']-float(clock[last]-clock[first])) < .00001
        assert abs(current['fuel_used']-(float(fuel[first])-float(fuel[last]))) < .00001
        counts['both'] += 1
        max_time = max(max_time,abs(current['duration']-float(clock[stop]-clock[start])))
        max_burn = max(max_burn,abs(current['fuel_used']-burn))
    assert digest(path)==sha, 'Recording changed during verification.'
    return counts, max_time, max_burn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--retained',action='store_true',help='Read every local data/recordings/*.ibt file.')
    source.add_argument('--files',type=Path,nargs='+',help='One or more completed player IBTs.')
    args = parser.parse_args()
    paths = sorted((ROOT/'data'/'recordings').glob('*.ibt')) if args.retained else args.files
    if not paths:
        parser.error('No recordings found.')
    counts = Counter()
    worst_time = worst_burn = 0.
    for number,path in enumerate(paths,1):
        result, dt, df = check(path)
        counts.update(result)
        worst_time, worst_burn = max(worst_time,dt), max(worst_burn,df)
        print(f"{number}/{len(paths)} · {result['both']} matched laps",flush=True)
    print(dict(counts))
    if not counts['both']:
        parser.error('No laps with timing and positive fuel use qualified in both views.')
    print(f'Largest differences against native crossings: {worst_time:.5f} s, {worst_burn:.5f} L.')
    print('Player-only playback. Review eligibility differences separately from simulator acceptance.')


if __name__ == '__main__':
    main()