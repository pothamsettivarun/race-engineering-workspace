"""Brush V17. Transfer the V16 longitudinal slopes to measured combined-slip sweeps."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

import numpy as np

from brush_load import Anchor
from brush_stiffness import CASES, fit
from brush_tire import forces
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from tire_bench import axis


def evaluate(test, pairs):
    """Use both pure repeats' input support. Never fit a combined measurement."""
    if test.kind!='COMB' or test.camber_deg or test.direction not in (-1,1) or len(pairs)!=2:
        raise ValueError('Require a zero-camber combined sweep and two pure fits.')
    pure = [s for pair in pairs for s in pair]
    if (len({s.run for s in [*pure,test]})!=5 or any(s.load_n!=test.load_n or s.camber_deg for s in pure)
            or any(x.kind!='LONG' or x.direction!=test.direction or y.kind!='SIDE' for x,y in pairs)):
        raise ValueError('Check pure sources, direction, camber and load.')
    trained = []
    for x,y in pairs:
        a,b = axis(x),axis(y)
        anchor = Anchor.fit(test.load_n,test.direction,a,b)
        slopes = {k:fit(a,test.direction,*v)['stiffness_n'] for k,v in CASES.items()}
        trained.append((anchor,slopes))
    k,t = test.slip,test.angle
    intended = test.direction*k>=0
    support = intended & (abs(k)<=min(a.longitudinal.end for a,_ in trained))
    support &= (t>=0)&(t<90)&(np.tan(np.deg2rad(t))<=min(a.lateral.end for a,_ in trained))
    rows = np.flatnonzero(support)
    low = (abs(k[rows])>0)&(abs(k[rows])<=.03)
    if not low.any():
        raise ValueError('No shared nonzero low-slip support.')
    observed = np.column_stack((test.fx,test.fy))[rows]
    if not np.isfinite(observed).all():
        raise ValueError('Nonfinite combined forces.')
    def score(err):
        return dict(rmse_n=np.sqrt(np.mean(err**2,axis=0)).tolist(),
                    vector_over_load=float(np.sqrt(np.mean(np.sum(err**2,axis=1)))/test.load_n))
    folds = []
    for (anchor,slopes),(x,y) in zip(trained,pairs):
        scores = {}
        for name,slope in slopes.items():
            brush = replace(anchor.brush,stiffness_x_n=slope)
            predicted = forces(brush,k[rows],t[rows],slip_direction=True,
                               tails=(anchor.longitudinal,anchor.lateral))['force_n']
            err = predicted-observed
            scores[name] = dict(stiffness_n=slope,full=score(err),low=score(err[low]))
        folds.append(dict(sources=[x.run,y.run],scores=scores))
    return dict(run=test.run,load_n=test.load_n,angle_deg=test.angle_deg,direction=test.direction,
                source_rows=rows.tolist(),low_rows=rows[low].tolist(),opposite=int((~intended).sum()),
                outside=int((intended & ~support).sum()),folds=folds)


def summarize(rows,band):
    """Each sweep counts once. Folds share targets and are not independent replicates."""
    def errors(key):
        return np.array([[f['scores'][key][band]['vector_over_load'] for f in row['folds']] for row in rows])
    baseline = errors('original')
    result = {}
    for key in CASES:
        v = errors(key)
        change = (v-baseline).mean(axis=1)
        result[key] = dict(mean=float(v.mean()),by_repeat=v.mean(axis=0).tolist(),
                           mean_delta=float(change.mean()),improved_sweeps=int((change<0).sum()),
                           improved_both=int((v<baseline).all(axis=1).sum()),sweeps=len(rows))
    return result


def study(sweeps):
    sweeps = sorted(sweeps,key=lambda x:x.run)
    rows = []
    for test in sweeps:
        if test.kind!='COMB' or test.camber_deg:
            continue
        def sources(kind,direction):
            return [s for s in sweeps if s.kind==kind and not s.camber_deg and s.load_n==test.load_n
                    and s.direction==direction]
        pairs = list(zip(sources('LONG',test.direction),sources('SIDE',0),strict=True))
        rows.append(evaluate(test,pairs))
    if not rows or len({r['run'] for r in rows})!=len(rows):
        raise ValueError('Need distinct combined sweeps.')
    groups = {'all':rows}
    for field in ('load_n','angle_deg','direction'):
        for value in sorted({r[field] for r in rows}):
            groups[f'{field}={value}'] = [r for r in rows if r[field]==value]
    return dict(version='brush-v17-1',source=DOI,license=LICENSE,sha256=SHA256,axes=['fx','fy'],
                attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                scope='Static transfer, slope only. Shared targets across two pure fits. No fit promotion.',
                summary={key:{b:summarize(group,b) for b in ('full','low')} for key,group in groups.items()},
                rows=rows)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(study(read_archive(args.archive)),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
