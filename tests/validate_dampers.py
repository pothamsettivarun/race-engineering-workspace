"""Optional local check of the browser bins against direct IBT intervals."""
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
from lap_quality import distance_view
from recordings import open_recording
from wheel_inspection import query


JS = """
const {distribution}=require('./web/damper.js');
const {row,keys,time}=JSON.parse(require('fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(keys.map(key=>{
  const r=distribution(row,key,10,row.distance_range,time);
  return [...r.bins.map(b=>b.seconds),r.included,r.excluded];
})));
"""


def validate(data):
    checks = Counter()
    for path in (data/'recordings').glob('*.ibt'):
        source = dict(id='local',recording=dict(sha256=path.stem))
        log = open_recording(data,source)
        run = dict(analyze(path,recording_sha=path.stem),**source)
        checks['files'] += 1
        for lap in [l for l in run['laps'] if l['eligible']][:2]:
            keys = [w+'shockVel' for w in ('LF','RF','LR','RR') if w+'shockVel' in log.headers]
            arrays = log.read_samples([k for k in [*keys,'SessionTime','LapDistPct','SessionNum']
                                       if k in log.headers],lap['sample_start'],lap['sample_stop'])
            d = distance_view(arrays['LapDistPct'])*100
            t = arrays['SessionTime'].astype(float)
            t -= t[0]
            dt,dx = np.diff(t),np.diff(d)
            valid = (dt>0)&(dt<=1.5/log.tick_rate)&(dx>=0)
            if 'SessionNum' in arrays:
                valid &= np.diff(arrays['SessionNum'])==0
            for bounds in ([0,100],[15,25]):
                row = query(data,run,dict(lap_ids=[lap['id']],distance_range=bounds,include_edges=True))
                if row['status']!='ready':
                    checks[row['status']] += 1
                    continue
                use = [k for k in keys if row['channels'][k]['status']=='available']
                checks['unsupported'] += 4-len(use)
                left,right = bounds
                middle = t[np.argmin(abs(d-np.mean(bounds)))]
                for time in (None,[middle-1.003,middle+1.003]):
                    # Intersect in seconds, then use NumPy's independent bin search.
                    slope = np.divide(dt,dx,out=np.zeros_like(dt),where=dx!=0)
                    lo = np.where(dx==0,t[:-1],t[:-1]+(np.where(dx>0,left,right)-d[:-1])*slope)
                    hi = np.where(dx==0,t[1:],t[:-1]+(np.where(dx>0,right,left)-d[:-1])*slope)
                    begin,end = time or [-np.inf,np.inf]
                    seconds = np.maximum(0,np.minimum(hi,np.minimum(t[1:],end))-np.maximum(lo,np.maximum(t[:-1],begin)))
                    seconds[(dx==0)&((d[:-1]<left)|(d[:-1]>right))] = 0
                    payload = json.dumps(dict(row=row,keys=use,time=time),allow_nan=False)
                    actual = json.loads(subprocess.check_output(['node','-e',JS],cwd=ROOT,input=payload.encode()))
                    for k,hist in zip(use,actual,strict=True):
                        vel = arrays[k].astype(float)*1000
                        v = (vel[1:]+vel[:-1])/2
                        keep = valid&np.isfinite(v)
                        bins = np.bincount(np.digitize(v[keep],np.arange(-100,101,10)),seconds[keep],minlength=22)
                        np.testing.assert_allclose(hist,np.r_[bins,seconds[keep].sum(),seconds[~keep].sum()],rtol=0,atol=1e-8)
                        checks['histograms'] += 1
                        checks['bins'] += len(bins)
                    checks['windows'] += 1
    if not checks['histograms']:
        raise ValueError('No supported recordings.')
    return checks


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('data',type=Path)
    print(json.dumps(validate(cli.parse_args().data),indent=2))
