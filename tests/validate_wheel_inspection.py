"""Optional local IBT cross-check. Print aggregate counts only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from analysis import analyze
from lap_quality import distance_view
from recordings import open_recording
from wheel_inspection import query


def validate(data):
    checks = Counter()
    factors = {w+signal:1000 for w in ('LF','RF','LR','RR') for signal in ('shockVel','rideHeight')}
    factors.update(Throttle=100,Brake=100,SteeringWheelAngle=180/np.pi,Pitch=180/np.pi,Roll=180/np.pi)
    for path in (data/'recordings').glob('*.ibt'):
        source = dict(id='local',recording=dict(sha256=path.stem))
        log = open_recording(data,source)
        run = dict(analyze(path,recording_sha=path.stem),**source)
        checks['files'] += 1
        for lap in [l for l in run['laps'] if l['eligible']][:2]:
            start,stop = lap['sample_start'],lap['sample_stop']
            arrays = log.read_samples(['SessionTime','LapDistPct',*[k for k in factors if k in log.headers
                                      and log.headers[k]['count']==1 and log.headers[k]['type'] in (4,5)]],start,stop)
            axis = distance_view(arrays['LapDistPct'])*100
            elapsed = arrays['SessionTime'].astype(float)-float(arrays['SessionTime'][0])
            for bounds in ([0,100],[15,25]):
                row = query(data,run,dict(lap_ids=[lap['id']],distance_range=bounds,include_platform=True))
                if row['status']!='ready':
                    checks[row['status']] += 1
                    continue
                row = json.loads(json.dumps(row,allow_nan=False))
                ids = np.flatnonzero((axis>=bounds[0])&(axis<=bounds[1]))
                np.testing.assert_array_equal(row['sample'],ids+start)
                np.testing.assert_array_equal(row['elapsed'],elapsed[ids])
                np.testing.assert_array_equal(row['distance'],axis[ids])
                checks['windows'] += 1
                for name,factor in factors.items():
                    c = row['channels'][name]
                    if c['status']!='available':
                        checks[c['status']] += 1
                        continue
                    raw = arrays[name][ids].astype(float)*factor
                    raw[~np.isfinite(raw)] = np.nan
                    trace = np.array(c['values'],float)
                    np.testing.assert_array_equal(trace,raw)
                    checks['signals'] += 1
                    for op in (np.nanargmin,np.nanargmax):
                        i = op(trace)
                        if row['sample'][i]!=start+ids[op(raw)]:
                            raise ValueError('Peak index mismatch.')
                        checks['extrema'] += 1
                if all(row['channels'][w+'rideHeight']['status']=='available' for w in ('LF','RF','LR','RR')):
                    lf,rf,lr,rr = [arrays[w+'rideHeight'][ids].astype(float)*1000 for w in ('LF','RF','LR','RR')]
                    front,rear = (lf+rf)/2,(lr+rr)/2
                    derived = dict(FrontMean=front,RearMean=rear,PlatformMean=(front+rear)/2,
                                   RearMinusFront=rear-front,FrontSplit=rf-lf,RearSplit=rr-lr,
                                   Diagonal=((rr-lr)-(rf-lf))/2)
                    for key,expected in derived.items():
                        c = row['channels'][key]
                        if not np.isfinite(expected).any():
                            if c['status']!='invalid':
                                raise ValueError('Missing readings became valid.')
                            continue
                        values = np.array(c['values'],float)
                        expected[~np.isfinite(expected)] = np.nan
                        np.testing.assert_allclose(values,expected,atol=1e-10,rtol=0,equal_nan=True)
                        checks['platform_signals'] += 1
                        for op in (np.nanargmin,np.nanargmax):
                            if row['sample'][op(values)]!=start+ids[op(expected)]:
                                raise ValueError('Derived extreme moved.')
                            checks['platform_extrema'] += 1
    if not checks['signals']:
        raise ValueError('No usable retained channels.')
    return checks


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('data',type=Path)
    print(json.dumps(validate(cli.parse_args().data),indent=2))
