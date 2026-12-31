"""V23. Separate lateral stiffness and peak sensitivity on V22 braking rows."""
import argparse
from dataclasses import replace
from itertools import combinations, product
import json
from pathlib import Path

import numpy as np

from brush_braking import support
from brush_direction import CASES, predict, study as baseline
from brush_load import Anchor
from kit_tydex import read_archive
from tire_bench import axis


STEP = .05
LEVELS = (1.,1.-STEP,1.+STEP)
GRID = tuple(product(LEVELS,repeat=2))


def perturb(a,stiffness,peak):
    """Keep longitudinal scales and both dimensionless tail curves fixed."""
    b = a.brush
    return replace(a,brush=replace(b,stiffness_y_n=b.stiffness_y_n*stiffness,peak_y_n=b.peak_y_n*peak))


def sensitivities(a,k,angle,law,step=STEP):
    """Force change per unit fractional parameter change, normalized by load."""
    def force(s,p):
        return predict(perturb(a,s,p),k,angle,law)/a.load_n
    if not 0<step<1:
        raise ValueError('Require a fractional step between zero and one.')
    return np.stack([(force(1+step,1)-force(1-step,1))/(2*step),
                     (force(1,1+step)-force(1,1-step))/(2*step)],axis=-1)


def design(anchors):
    """Maximize the weakest normalized sensitivity across fits, loads and laws."""
    k,angle = [v.ravel() for v in np.meshgrid(-np.arange(1,9)/100.,[2.,3.,4.])]
    keep = support(anchors,k,angle)
    k,angle = k[keep],angle[keep]
    if len(k)<2:
        raise ValueError('Need two supported commands.')
    matrices = np.stack([sensitivities(a,k,angle,law) for a in anchors for law in CASES])
    pairs = np.array(list(combinations(range(len(k)),2)))
    # Shape per candidate pair and model is (two commands times Fx/Fy) by two parameters.
    both = matrices[:,pairs].reshape(len(matrices),len(pairs),4,2)
    sigma = np.linalg.svd(both,compute_uv=False)[...,-1]
    worst = sigma.min(axis=0)
    best = int(worst.argmax())
    return dict(commands=[dict(slip=float(k[i]),angle_deg=float(angle[i])) for i in pairs[best]],
                pairs=len(pairs),min_singular=float(worst[best]),median_pair_min=float(np.median(worst)),
                supported_commands=len(k),loads_n=sorted({a.load_n for a in anchors}))


def study(sweeps):
    ref = baseline(sweeps)
    by_id = {s.run:s for s in sweeps}
    bank,folds = {},[]
    for f in ref['folds']:
        test = by_id[f['run']]
        a = Anchor.fit(f['load_n'],-1,*[axis(by_id[i]) for i in f['sources']])
        bank[tuple(f['sources'])] = a
        ids = f['source_rows']
        observed = np.column_stack((test.fx[ids],test.fy[ids]))
        # Retain group membership even when a perturbation changes the adhesion boundary.
        k = test.slip[ids]+np.array([s['slip_offset'] for s in f['scores']])[:,None]
        angle = test.angle[ids]+np.array([s['angle_offset_deg'] for s in f['scores']])[:,None]
        results = []
        for stiffness,peak in GRID:
            candidate = perturb(a,stiffness,peak)
            scores = {}
            for law in CASES:
                pred = predict(candidate,k.ravel(),angle.ravel(),law).reshape(*k.shape,2)
                rms = np.sqrt(np.mean(np.sum((pred-observed)**2,axis=2),axis=1))/a.load_n
                if stiffness==peak==1 and not np.allclose(rms,[s[law]['rms'] for s in f['scores']],rtol=0,atol=1e-12):
                    raise ArithmeticError('V22 replay mismatch.')
                scores[law] = rms.tolist()
            results.append(dict(stiffness=stiffness,peak=peak,scores=scores))
        folds.append(dict(f,scores=results))
    summary = {}
    for angle in (1,5):
        group = [f for f in folds if f['angle']==angle]
        rows = []
        for i,(stiffness,peak) in enumerate(GRID):
            errors = {law:np.array([f['scores'][i]['scores'][law] for f in group]) for law in CASES}
            means = {law:float(e.mean()) for law,e in errors.items()}
            delta = errors['gated']-errors['speed']
            rows.append(dict(stiffness=stiffness,peak=peak,mean_rms=means,winner=min(means,key=means.get),
                             gated_wins=int((delta<0).sum()),worst_gated_delta=float(delta.max())))
        summary[str(angle)] = rows
    return dict(version='brush-v23-1',step=STEP,summary=summary,folds=folds,virtual_design=design(list(bank.values())),
                scope='Fixed V22 rows and offsets. Parameter scenarios and virtual commands are uncalibrated.',
                **{k:ref[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(study(read_archive(args.archive)),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
