"""Optional read-only cross-check of inspector JSON exports. Print counts only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from analysis import analyze
from recordings import open_recording
from wheel_inspection import query


JS = """
const {evidence}=require('./web/wheel-views.js');
const r=JSON.parse(require('fs').readFileSync(0,'utf8'));
r.cut=new Set(r.breaks);
const cursor=Math.floor(r.sample.length/2);
const source={cursor:r.sample[cursor],zero:r.sample[cursor],sha:r.recording_sha256};
const bounds=r.distance_range;
const order=['LFshockVel','RFshockVel','LRshockVel','RRshockVel','Diagonal','VertAccel','Brake'];
const inside=i=>r.distance[i]>=bounds[0]&&r.distance[i]<=bounds[1];
console.log(JSON.stringify([false,true].map(timed=>evidence({bounds,timed,order,sources:[source]},[r],
  (_,i)=>inside(i)&&(!timed||Math.abs(r.elapsed[i]-r.elapsed[cursor])<=1),null).laps[0])));
"""


def validate(data):
    checks = Counter()
    for path in (data/'recordings').glob('*.ibt'):
        source = dict(id='local',recording=dict(sha256=path.stem))
        log = open_recording(data,source)
        run = dict(analyze(path,recording_sha=path.stem),**source)
        checks['files'] += 1
        for lap in [l for l in run['laps'] if l['eligible']][:2]:
            row = query(data,run,dict(lap_ids=[lap['id']],distance_range=[15,25],
                                      include_motion=True,include_platform=True,include_edges=True))
            if row['status']!='ready':
                checks[row['status']] += 1
                continue
            exports = json.loads(subprocess.check_output(['node','-e',JS],cwd=ROOT,
                                  input=json.dumps(row,allow_nan=False).encode()))
            start,stop = lap['sample_start'],lap['sample_stop']
            keys = [k for k in exports[0]['channels'] if k in log.headers]
            raw = log.read_samples([*keys,'SessionTime','LapDistPct'],start,stop)
            dist = raw['LapDistPct'].astype(float)*100
            time = raw['SessionTime'].astype(float)
            for timed,out in zip((False,True),exports,strict=True):
                mask = (dist>=15)&(dist<=25)
                if timed:
                    mask &= abs(time-time[out['source']['zero']-start])<=1.
                ids = np.flatnonzero(mask)
                np.testing.assert_array_equal(out['sample'],ids+start)
                np.testing.assert_array_equal(out['elapsed_s'],(time-time[0])[ids])
                np.testing.assert_array_equal(out['distance_pct'],dist[ids])
                np.testing.assert_array_equal([i for a,b in out['spans_inclusive'] for i in range(a,b+1)],ids+start)
                checks['exports'] += 1
                for name,c in out['channels'].items():
                    if c['status']!='available':
                        checks['unavailable'] += 1
                        continue
                    if name=='Diagonal':
                        lf,rf,lr,rr = [raw[w+'rideHeight'][ids].astype(float)*1000 for w in ('LF','RF','LR','RR')]
                        expected = (lf+rr-rf-lr)/2
                    else:
                        factor = 1 if name=='VertAccel' else 100 if name=='Brake' else 1000
                        expected = raw[name][ids].astype(float)*factor
                    expected[~np.isfinite(expected)] = np.nan
                    np.testing.assert_allclose(np.asarray(c['values'],float),expected,atol=1e-10,rtol=0,equal_nan=True)
                    checks['channels'] += 1
                    if np.isfinite(expected).any():
                        for label,fn in [('low',np.nanargmin),('high',np.nanargmax)]:
                            if c[label]['sample']!=start+ids[fn(expected)]:
                                raise ValueError('Exported extremum moved.')
                            checks['extrema'] += 1
    if not checks['exports']:
        raise ValueError('No eligible exports.')
    return checks


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('data',type=Path)
    print(json.dumps(validate(cli.parse_args().data),indent=2))
