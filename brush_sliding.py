"""Brush V19. Factorial test of longitudinal tail input and sliding force direction."""
import argparse
import json
from pathlib import Path

import numpy as np

from brush_load import Anchor
from brush_residuals import decompose, study as baseline, summarize
from brush_tire import forces
from kit_tydex import read_archive
from tire_bench import axis


CASES = ('original','speed','dissipation','both')


def predict(anchor, k, angle, case):
    """Keep the V18 adhesion boundary. Change only the integrated sliding force."""
    if case not in CASES:
        raise ValueError('Unknown sliding law.')
    return sliding_force(anchor,k,angle,case)


def sliding_force(anchor,k,angle,case,transition=None):
    model = anchor.brush
    x,y = anchor.longitudinal,anchor.lateral
    base = forces(model,k,angle,slip_direction=True,tails=(x,y))
    if case=='original':
        return base['force_n']
    velocity = np.column_stack((k,-np.tan(np.deg2rad(angle))))
    q = np.abs(velocity)
    if case in ('speed','both'):
        q[:,0] = np.hypot(*velocity.T)
    radii = np.column_stack((model.peak_x_n*x.scale(q[:,0]),model.peak_y_n*y.scale(q[:,1])))
    # The maximum-work point on the kinetic ellipse is P^2 v / ||P v||.
    ray = velocity*radii**2 if case in ('dissipation','both') else velocity
    def project(direction):
        norm = np.hypot(*(direction/radii).T)[:,None]
        return np.divide(direction,norm,out=np.zeros_like(direction),where=norm>0)
    limit = project(ray)
    s = base['sliding_length_fraction'][:,None]
    if transition is not None:
        # Interpolate directions, then return to the same kinetic ellipse.
        weight = transition(s)
        mixed = (1-weight)*limit+weight*project(velocity*radii**2)
        limit = np.where(weight==0,limit,project(mixed))
    return base['adhesion_n']+limit*s**2*(3-2*s)


def study(sweeps):
    return compare_laws(sweeps,CASES,predict,'brush-v19-1')


def compare_laws(sweeps,cases,predictor,version):
    original = baseline(sweeps)
    by_id = {s.run:s for s in sweeps}
    batches = {}
    for r in original['samples']:
        batches.setdefault(r['run'],{}).setdefault(r['repeat'],[]).append(r)
    rows,excluded = [],[]
    for run,folds in batches.items():
        test = by_id[run]
        idx = np.array([r['source_row'] for r in folds[1]])
        anchors = {}
        for repeat,records in folds.items():
            if [r['source_row'] for r in records]!=idx.tolist():
                raise ValueError('Inconsistent V18 support.')
            x,y = [axis(by_id[i]) for i in records[0]['sources']]
            anchors[repeat] = Anchor.fit(test.load_n,test.direction,x,y)
        # Do not clip the speed or extrapolate the pure longitudinal curve.
        speed = np.hypot(test.slip[idx],np.tan(np.deg2rad(test.angle[idx])))
        keep = speed<=min(a.longitudinal.end for a in anchors.values())
        if not keep.any():
            raise ValueError('A sweep has no common sliding support.')
        excluded.extend(dict(run=run,source_row=int(i)) for i in idx[~keep])
        ids = idx[keep]
        observed = np.column_stack((test.fx[ids],test.fy[ids]))
        for repeat,anchor in anchors.items():
            for case in cases:
                pred = predictor(anchor,test.slip[ids],test.angle[ids],case)
                terms = decompose(pred,observed)
                for j,pos in enumerate(np.flatnonzero(keep)):
                    r = folds[repeat][pos]
                    if case=='original' and not np.isclose(terms['total_n2'][j],r['total_n2'],rtol=1e-10,atol=1e-8):
                        raise ArithmeticError('V18 baseline mismatch.')
                    rows.append(dict(r,case=case,force_n=pred[j].tolist(),
                                     signed_magnitude_n=float(terms['signed_magnitude_n'][j]),
                                     direction_n2=float(terms['direction_n2'][j]),total_n2=float(terms['total_n2'][j]),
                                     angle_deg=float(terms['angle_deg'][j]) if terms['valid'][j] else None))
    groups = {}
    for r in rows:
        for fields in [(),('region',),('direction','region'),('angle','region'),
                       ('load_n','direction','region'),('load_n','angle','region'),('run','repeat')]:
            label = ','.join(f'{k}={r[k]}' for k in fields) or 'all'
            groups.setdefault(label,{}).setdefault(r['case'],[]).append(r)
    return dict(version=version,scope='Retrospective static test. Fixed V18 regions. No combined fitting.',
                summary={k:{c:summarize(group[c]) for c in cases} for k,group in groups.items()},
                excluded=excluded,samples=rows,
                **{k:original[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(study(read_archive(args.archive)),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
