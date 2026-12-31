"""V22. Test direction weighting against both braking loads on V21 common rows."""
import argparse
import json
from pathlib import Path

import numpy as np

from brush_braking import OFFSETS, study as baseline
from brush_load import Anchor
from brush_residuals import decompose
from brush_sliding import sliding_force
from brush_transition import predict as previous, weight
from kit_tydex import read_archive
from tire_bench import axis


CASES = ('speed','lateral','demand','gated')


def predict(anchor,k,angle,case):
    if case in ('speed','lateral'):
        return previous(anchor,k,angle,case)
    if case not in CASES:
        raise ValueError('Unknown direction weighting.')
    model = anchor.brush
    def transition(s):
        # Normalize the unconstrained brush demands by their respective peaks.
        x = model.stiffness_x_n*k/model.peak_x_n
        y = model.stiffness_y_n*np.tan(np.deg2rad(angle))/model.peak_y_n
        length = np.hypot(x,y)
        share = np.divide(y,length,out=np.zeros_like(length),where=length>0)**2
        if case=='gated':
            # Reach full weight when lateral demand alone would slide half the patch.
            u = np.clip(abs(y)/(1.5*(1+k)),0.,1.)
            share *= u*u*(3-2*u)
        return weight(s,.5)*share[:,None]
    return sliding_force(anchor,k,angle,'speed',transition)


def transfer(folds):
    loads = sorted({f['load_n'] for f in folds})
    if len(loads)!=2:
        raise ValueError('Require two distinct loads.')
    def average(load):
        group = [f for f in folds if f['load_n']==load]
        if sorted((f['angle'],f['repeat']) for f in group)!=[(1,1),(1,2),(5,1),(5,2)]:
            raise ValueError('Require both repeats of both angles at each load.')
        return {law:float(np.mean([s[law]['rms'] for f in group for s in f['scores']])) for law in CASES}
    means = {load:average(load) for load in loads}
    results = []
    for train,test in (loads,loads[::-1]):
        chosen = min(CASES,key=means[train].get)
        results.append(dict(train_n=train,test_n=test,selected=chosen,training=means[train],
                            evaluation=means[test],delta_vs_speed=means[test][chosen]-means[test]['speed']))
    return results


def study(sweeps):
    v21 = baseline(sweeps)
    by_id = {s.run:s for s in sweeps}
    folds = []
    for f in v21['folds']:
        test = by_id[f['run']]
        anchor = Anchor.fit(f['load_n'],-1,*[axis(by_id[i]) for i in f['sources']])
        ids = f['source_rows']
        observed = np.column_stack((test.fx[ids],test.fy[ids]))
        scores = []
        for (dk,da),old in zip(OFFSETS,f['scores'],strict=True):
            row = dict(slip_offset=dk,angle_offset_deg=da)
            for law in CASES:
                force = predict(anchor,test.slip[ids]+dk,test.angle[ids]+da,law)
                e = decompose(force,observed)
                rms = float(np.sqrt(e['total_n2'].mean())/anchor.load_n)
                if law in ('speed','lateral') and not np.isclose(rms,old[law]['vector_rms_over_load'],atol=1e-12,rtol=0):
                    raise ArithmeticError('V21 baseline mismatch.')
                angles = e['angle_deg'][e['valid']]
                row[law] = dict(rms=rms,direction_rms=float(np.sqrt(e['direction_n2'].mean())/anchor.load_n),
                                magnitude_bias_n=float(e['signed_magnitude_n'].mean()),
                                angle_bias_deg=float(angles.mean()) if angles.size else None)
            scores.append(row)
        folds.append(dict(f,scores=scores))
        for key in ('better','worse','reversal'):
            folds[-1].pop(key)
    summary = {}
    for angle in (1,5):
        rows = [s for f in folds if f['angle']==angle for s in f['scores']]
        summary[str(angle)] = {law:dict(mean_rms=float(np.mean([s[law]['rms'] for s in rows])),
            wins=sum(s[law]['rms']<s['speed']['rms'] for s in rows),
            worst_delta=max(s[law]['rms']-s['speed']['rms'] for s in rows)) for law in CASES}
    return dict(version='brush-v22-1',summary=summary,transfer=transfer(folds),folds=folds,
                scope='Retrospective offset grid. Pure fits at the target load are supplied. No independent tire validation.',
                **{k:v21[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    report = study(read_archive(args.archive))
    encoded = json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
