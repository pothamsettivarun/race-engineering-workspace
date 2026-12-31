"""Brush V18. Split measured combined-force errors into magnitude and direction terms."""
import argparse
import json
from pathlib import Path

import numpy as np

from brush_combined import study as transfer
from brush_load import Anchor
from brush_tire import forces
from kit_tydex import read_archive
from tire_bench import axis


def decompose(predicted,observed):
    """Exact squared Euclidean error split. Direction undefined for either zero vector."""
    a,b = np.asarray(predicted,float),np.asarray(observed,float)
    if (a.shape!=b.shape or a.ndim!=2 or a.shape[1]!=2 or not len(a)
            or not np.isfinite([a,b]).all()):
        raise ValueError('Need aligned finite force vectors.')
    p,q = np.linalg.norm(a,axis=1),np.linalg.norm(b,axis=1)
    valid = (p>0)&(q>0)
    direction = np.zeros(len(a))
    angle = np.zeros(len(a))
    u,v = a[valid]/p[valid,None],b[valid]/q[valid,None]
    direction[valid] = p[valid]*q[valid]*np.sum((u-v)**2,axis=1)
    angle[valid] = np.rad2deg(np.arctan2(v[:,0]*u[:,1]-v[:,1]*u[:,0],np.sum(u*v,axis=1)))
    total = np.sum((a-b)**2,axis=1)
    if not np.allclose(total,(p-q)**2+direction,atol=1e-8,rtol=1e-10):
        raise ArithmeticError('Force decomposition failed closure.')
    return dict(signed_magnitude_n=p-q,direction_n2=direction,total_n2=total,angle_deg=angle,valid=valid)


def summarize(rows):
    """Equal weight to sweeps, then fits, then input rows within the selected region."""
    groups = {}
    for r in rows:
        groups.setdefault(r['run'],{}).setdefault(r['repeat'],[]).append(r)
    def mean(key):
        return float(np.mean([np.mean([np.mean([key(r) for r in cells]) for cells in fits.values()])
                              for fits in groups.values()]))
    def normalized(key):
        return mean(lambda r:r[key]/r['load_n']**2)
    magnitude = mean(lambda r:(r['signed_magnitude_n']/r['load_n'])**2)
    direction = normalized('direction_n2')
    total = normalized('total_n2')
    if not np.isclose(total,magnitude+direction,rtol=1e-10,atol=1e-12):
        raise ArithmeticError('Aggregation failed closure.')
    valid = mean(lambda r:int(r['angle_deg'] is not None))
    return dict(sweeps=len(groups),fits=sum(map(len,groups.values())),rows_with_repeats=len(rows),
                vector_rms_over_load=total**.5,magnitude_rms_over_load=magnitude**.5,
                direction_rms_over_load=direction**.5,direction_share=direction/total if total else None,
                signed_magnitude_over_load=mean(lambda r:r['signed_magnitude_n']/r['load_n']),
                undefined_angles=sum(r['angle_deg'] is None for r in rows),
                mean_abs_angle_deg=mean(lambda r:abs(r['angle_deg'] or 0.))/valid if valid else None)


def study(sweeps):
    baseline = transfer(sweeps)
    by_id = {s.run:s for s in sweeps}
    if len(by_id)!=len(sweeps):
        raise ValueError('Duplicate sweep IDs.')
    samples = []
    for sweep in baseline['rows']:
        test = by_id[sweep['run']]
        idx = np.array(sweep['source_rows'])
        observed = np.column_stack((test.fx,test.fy))[idx]
        for repeat,fold in enumerate(sweep['folds'],1):
            x,y = [axis(by_id[k]) for k in fold['sources']]
            anchor = Anchor.fit(test.load_n,test.direction,x,y)
            out = forces(anchor.brush,test.slip[idx],test.angle[idx],slip_direction=True,
                         tails=(anchor.longitudinal,anchor.lateral))
            terms = decompose(out['force_n'],observed)
            expected = fold['scores']['original']['full']['vector_over_load']
            if not np.isclose(np.sqrt(terms['total_n2'].mean())/test.load_n,expected,rtol=1e-10,atol=1e-12):
                raise ArithmeticError('V17 baseline mismatch.')
            for j,i in enumerate(idx):
                slide = float(out['sliding_length_fraction'][j])
                samples.append(dict(run=test.run,repeat=repeat,source_row=int(i),sources=fold['sources'],
                    angle=test.angle_deg,load_n=test.load_n,direction=test.direction,
                    slip_band='low' if i in sweep['low_rows'] else 'zero' if test.slip[i]==0 else 'above_3pct',
                    slide_fraction=slide,region='saturated' if slide==1 else 'partial',
                    signed_magnitude_n=float(terms['signed_magnitude_n'][j]),
                    direction_n2=float(terms['direction_n2'][j]),total_n2=float(terms['total_n2'][j]),
                    angle_deg=float(terms['angle_deg'][j]) if terms['valid'][j] else None))
    result = dict(all=summarize(samples))
    for fields in [('region',),('angle',),('direction',),('load_n',),('slip_band',),
                   ('angle','region'),('load_n','region'),('direction','region'),('repeat',)]:
        groups = {}
        for row in samples:
            key = ','.join(f'{k}={row[k]}' for k in fields)
            groups.setdefault(key,[]).append(row)
        result.update({k:summarize(v) for k,v in groups.items()})
    return dict(version='brush-v18-1',summary=result,samples=samples,
                scope='Original V17 model. Saturation is a prediction. Two fits share each measured sweep.',
                **{k:baseline[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(study(read_archive(args.archive)),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
