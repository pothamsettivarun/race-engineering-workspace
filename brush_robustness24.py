"""V24. Propagate force noise and common command errors through two-test designs."""
import argparse
from itertools import combinations
import json
from pathlib import Path

import numpy as np

from brush_braking import OFFSETS, support
from brush_direction import CASES, predict, study as baseline
from brush_load import Anchor
from brush_sensitivity23 import design, sensitivities
from kit_tydex import read_archive
from tire_bench import axis


STEPS = (.05,.02,.01,.005)
NOISE = ((.005,.005),(.005,.01))  # hypothetical independent Fx, Fy standard deviations / load


def propagate(j,delta,noise):
    """Weighted local inverse. Each leading entry maps four forces to two parameters."""
    sd = np.tile(np.asarray(noise,float),2)
    if sd.shape!=(4,) or not np.isfinite(sd).all() or np.any(sd<=0):
        raise ValueError('Require two positive force noise scales.')
    x = j/sd[:,None]
    u,s,vt = np.linalg.svd(x,full_matrices=False)
    good = s[...,1]>1e-10*s[...,0]
    inv = np.divide(1.,s,out=np.zeros_like(s),where=good[...,None])
    gain = (vt.swapaxes(-1,-2)*inv[...,None,:])@u.swapaxes(-1,-2)
    bias = (delta/sd)@gain.swapaxes(-1,-2)
    # E||error||² = ||bias||² + trace(G G^T) for whitened independent noise.
    variance = np.sum(inv**2,axis=-1)
    return np.where(good[...,None],np.sqrt(variance[...,None]+np.sum(bias**2,axis=-1)),np.inf)


def evaluate(anchors):
    ref = design(anchors)
    k,a = [v.ravel() for v in np.meshgrid(-np.arange(1,9)/100.,[2.,3.,4.])]
    keep = support(anchors,k,a)
    k,a = k[keep],a[keep]
    commands = [dict(slip=float(x),angle_deg=float(y)) for x,y in zip(k,a)]
    pairs = np.array(list(combinations(range(len(k)),2)))
    def pair(i):
        return [commands[n] for n in pairs[i]]
    original = next(i for i in range(len(pairs)) if pair(i)==ref['commands'])
    models = [(anchor,law) for anchor in anchors for law in CASES]
    def forces(anchor,law):
        f = np.stack([predict(anchor,k+dk,a+da,law) for dk,da in OFFSETS])/anchor.load_n
        return (f-f[0])[:,pairs].transpose(1,0,2,3).reshape(len(pairs),len(OFFSETS),4)
    shifts = np.stack([forces(*model) for model in models])
    results = []
    for step in STEPS:
        slopes = np.stack([sensitivities(b,k,a,law,step) for b,law in models])
        j = slopes[:,pairs].reshape(len(models),len(pairs),4,2)
        weakest = np.linalg.svd(j,compute_uv=False)[...,-1].min(axis=0)
        if step==.05 and not np.isclose(weakest[original],ref['min_singular'],atol=1e-12,rtol=0):
            raise ArithmeticError('V23 design replay mismatch.')
        for noise in NOISE:
            errors = propagate(j,shifts,noise)
            for mode,ids in [('noise',[0]),('angle',[i for i,(dk,_) in enumerate(OFFSETS) if dk==0]),
                             ('combined',list(range(len(OFFSETS))))]:
                subset = errors[:,:,ids]
                worst = subset.max(axis=(0,2))
                winner = int(worst.argmin())
                if not np.isfinite(worst[[winner,original]]).all():
                    raise ValueError('No identifiable comparison with V23.')
                m,d = np.unravel_index(subset[:,winner].argmax(),(len(models),len(ids)))
                results.append(dict(step=step,noise=noise,mode=mode,commands=pair(winner),
                                    worst_rms=float(worst[winner]),v23_rms=float(worst[original]),
                                    v23_rank=int(1+np.sum(worst<worst[original])),
                                    rejected=int((~np.isfinite(worst)).sum()),
                                    worst_case=dict(anchor=int(m)//len(CASES),law=models[m][1],offset=OFFSETS[ids[d]]),
                                    strongest_min_singular=pair(int(weakest.argmax()))))
    return dict(v23=ref,offsets=OFFSETS,results=results)


def study(sweeps):
    ref = baseline(sweeps)
    by_id = {s.run:s for s in sweeps}
    bank = {}
    for f in ref['folds']:
        ids = tuple(f['sources'])
        if ids not in bank:
            bank[ids] = Anchor.fit(f['load_n'],-1,*[axis(by_id[i]) for i in ids])
    return dict(version='brush-v24-1',sources=list(bank),**evaluate(list(bank.values())),
                scope='Virtual commands. Local fractional parameter error under assumed noise and common offsets.',
                **{k:ref[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(study(read_archive(args.archive)),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
