"""Optional direct IBT cross-check. Prints only aggregate counts."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from analysis import analyze
from disturbances import review,WHEELS
from recordings import open_recording


def validate(data):
    count = Counter()
    for path in (data/'recordings').glob('*.ibt'):
        source = dict(id='local',recording=dict(sha256=path.stem))
        log = open_recording(data,source)
        run = dict(analyze(path,recording_sha=path.stem),**source)
        index = json.loads(json.dumps(review(data,run),allow_nan=False))
        count['files'] += 1
        for lap,entry in zip(run['laps'],index['laps'],strict=True):
            if not entry['eligible']:
                continue
            if entry['status']!='ready':
                count[entry['status']] += 1
                continue
            count['eligible'] += 1
            start,stop = lap['sample_start'],lap['sample_stop']
            names = ['Brake','Throttle','SteeringWheelAngle','VertAccel','SessionTime','LapDistPct']
            names += [w+k for w in WHEELS for k in ('shockVel','rideHeight')]
            raw = log.read_samples([k for k in names if k in log.headers],start,stop)
            for w in WHEELS:
                key = w+'shockVel'
                if key not in raw or not entry['coverage'][w]:
                    count['missing'] += 1
                    continue
                speed = abs(raw[key].astype(float)*1000.)
                hot = set(np.flatnonzero((speed>=200)&(raw['LapDistPct']>=0)&(raw['LapDistPct']<=1)))
                count['trigger_ticks'] += len(hot)
                for e in entry['events']:
                    if e['wheel']!=w:
                        continue
                    count[e['kind']] += 1
                    i = e['sample']-start
                    if e['value']!=float(raw[e['channel']][i])*1000:
                        raise ValueError('Original reading mismatch.')
                    if e['kind']=='height':
                        continue
                    a,b = e['start']-start,e['end']-start
                    hits = {j for j in range(a,b+1) if speed[j]>=200}
                    np.testing.assert_allclose(e['trigger_pct'],raw['LapDistPct'][sorted(hits)].astype(float)*100,
                                               rtol=0,atol=1e-8)
                    if i!=a+np.argmax(speed[a:b+1]) or len(hits)!=e['hits'] or not hits<=hot:
                        raise ValueError('Incorrect trigger group.')
                    hot -= hits
                    if e['accel'] is not None:
                        j = e['accel_sample']-start
                        if raw['VertAccel'][j]!=e['accel'] or abs(raw['SessionTime'][j]-raw['SessionTime'][i])>.0500001:
                            raise ValueError('Acceleration mismatch.')
                        count['acceleration'] += 1
                    for k,change in e['changes'].items():
                        after = e['after']-start
                        factor = 180/np.pi if k=='SteeringWheelAngle' else 100.
                        if abs((float(raw[k][after])-float(raw[k][i]))*factor-change)>1e-8:
                            raise ValueError('Driver delta mismatch.')
                        count['driver_changes'] += 1
                if hot:
                    raise ValueError('Lost a trigger.')
    if not count['eligible']:
        raise ValueError('No eligible laps.')
    return count


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('data',type=Path)
    print(json.dumps(validate(cli.parse_args().data),indent=2))
