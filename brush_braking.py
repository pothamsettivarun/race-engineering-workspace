"""Brush V21. Fixed-law sensitivity on measured braking sweeps and a virtual load."""
import argparse
from dataclasses import replace
from itertools import product
import json
from pathlib import Path

import numpy as np

from brush_load import Anchor, transfer
from brush_residuals import decompose
from brush_transition import predict, study as previous
from kit_tydex import read_archive
from tire_bench import axis


OFFSETS = tuple(product((0.,-.001,.001),(0.,-.1,.1)))
LAWS = ('speed','lateral')


def support(anchors,k,angle):
    """Keep the same braking rows across repeats and offset hypotheses."""
    if not anchors or any(a.direction!=-1 for a in anchors):
        raise ValueError('Require braking anchors.')
    x = min(a.longitudinal.end for a in anchors)
    y = min(a.lateral.end for a in anchors)
    keep = np.ones(len(k),bool)
    for dk,da in OFFSETS:
        q = np.tan(np.deg2rad(angle+da))
        keep &= ((k+dk<0)&(k+dk>-1)&(angle+da>0)&(angle+da<90)
                 &(q<=y)&(np.hypot(k+dk,q)<=x))
    return keep


def score(anchor,k,angle,observed):
    results = []
    for dk,da in OFFSETS:
        row = dict(delta_slip=dk,delta_deg=da)
        for law in LAWS:
            e = decompose(predict(anchor,k+dk,angle+da,law),observed)
            degrees = e['angle_deg'][e['valid']]
            row[law] = dict(vector_rms_over_load=float(np.sqrt(e['total_n2'].mean())/anchor.load_n),
                            mean_abs_angle_deg=float(np.abs(degrees).mean()) if degrees.size else None,
                            valid_angles=int(degrees.size),
                            magnitude_bias_n=float(e['signed_magnitude_n'].mean()))
        row['delta'] = row['lateral']['vector_rms_over_load']-row['speed']['vector_rms_over_load']
        results.append(row)
    return results


def virtual(low,high):
    """An interpolation diagnostic. No measured forces exist at this load."""
    models,near,_ = transfer(low,high,5000)
    a = replace(near,load_n=5000,brush=models['brush_v3'])
    k,angle = np.meshgrid(-np.arange(1,9)/100.,np.arange(1.,6.))
    k,angle = k.ravel(),angle.ravel()
    keep = support([low,high],k,angle)
    if not keep.any():
        raise ValueError('No supported virtual commands.')
    k,angle = k[keep],angle[keep]
    velocity = np.column_stack([k,-np.tan(np.deg2rad(angle))])
    curves = {}
    for law in LAWS:
        f = predict(a,k,angle,law)
        mirror = predict(a,k,-angle,law)
        if not (np.allclose(mirror,f*[1,-1]) and np.all(np.sum(f*velocity,axis=1)>0)):
            raise ArithmeticError('Virtual braking symmetry or work sign failed.')
        curves[law] = f
    diff = np.linalg.norm(curves['speed']-curves['lateral'],axis=1)
    return dict(load_n=5000,tail_load_n=near.load_n,excluded=int((~keep).sum()),
                slip=k.tolist(),angle_deg=angle.tolist(),difference_n=diff.tolist(),
                force_n={law:f.tolist() for law,f in curves.items()})


def study(sweeps):
    baseline = previous(sweeps)
    by_id = {s.run:s for s in sweeps}
    groups = {}
    for r in baseline['samples']:
        if r['region']=='partial' and r['direction']==-1 and r['case'] in LAWS:
            groups.setdefault(r['run'],{}).setdefault(r['repeat'],{}).setdefault(r['case'],[]).append(r)
    folds,interpolated = [],[]
    bank = {}
    for run,repeats in groups.items():
        test = by_id[run]
        anchors = {}
        partial = [{r['source_row'] for r in b['speed']} for b in repeats.values()]
        indices = sorted(set.intersection(*partial))
        disagreement = sorted(set.union(*partial)-set(indices))
        if not indices:
            raise ValueError('No shared partial region.')
        for rep,batch in repeats.items():
            for law in LAWS:
                batch[law] = [r for r in batch[law] if r['source_row'] in indices]
            if any([r['source_row'] for r in batch[c]]!=indices for c in LAWS):
                raise ValueError('Misaligned baseline support.')
            sources = batch['speed'][0]['sources']
            a = Anchor.fit(test.load_n,-1,*[axis(by_id[i]) for i in sources])
            anchors[rep] = a
            bank.setdefault((rep,batch['speed'][0]['angle']),{})[test.load_n] = a
        idx = np.asarray(indices)
        keep = support(list(anchors.values()),test.slip[idx],test.angle[idx])
        if not keep.any():
            raise ValueError('No common braking support.')
        ids = idx[keep]
        k,angle = test.slip[ids],test.angle[ids]
        observed = np.column_stack((test.fx[ids],test.fy[ids]))
        for rep,a in anchors.items():
            batch = repeats[rep]
            for law in LAWS:
                replay = np.array([r['force_n'] for r in batch[law]])[keep]
                if not np.allclose(predict(a,k,angle,law),replay,rtol=1e-12,atol=1e-9):
                    raise ArithmeticError('V20 replay mismatch.')
            scores = score(a,k,angle,observed)
            deltas = [s['delta'] for s in scores]
            folds.append(dict(run=run,repeat=rep,sources=batch['speed'][0]['sources'],
                              angle=batch['speed'][0]['angle'],load_n=test.load_n,
                              region_disagreement=disagreement,source_rows=ids.tolist(),
                              excluded=idx[~keep].tolist(),scores=scores,
                              better=sum(d<0 for d in deltas),worse=sum(d>0 for d in deltas),
                              reversal=min(deltas)<0<max(deltas)))
    if not folds:
        raise ValueError('No partial braking sweeps.')
    for (rep,angle),pair in bank.items():
        if angle==1 and 4000 in pair and 6000 in pair:
            interpolated.append(dict(repeat=rep,**virtual(pair[4000],pair[6000])))
    return dict(version='brush-v21-1',folds=folds,virtual=interpolated,
                scope='Retrospective V20 partial braking rows. Offsets are probes. Virtual forces are unmeasured.',
                **{k:baseline[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    report = study(read_archive(args.archive))
    encoded = json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
