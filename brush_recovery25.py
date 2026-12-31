"""V25. Nonlinear recovery and held-command error under direction-law mismatch."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np

from brush_braking import OFFSETS, support
from brush_direction import CASES, predict, study as baseline
from brush_load import Anchor
from brush_sensitivity23 import perturb
from kit_tydex import read_archive
from tire_bench import axis


# Signed slip and degrees. Freeze V23 and V24 proposals before seeing synthetic data.
COMMANDS = np.array([[-.01,2],[-.06,4],[-.01,3],[-.07,4],[-.05,4],
                     [-.04,2],[-.05,3],[-.02,4]])
PAIRS = {'v23':[0,1],'v24_equal':[2,3],'v24_lateral':[2,4]}
HELD = [5,6,7]
GRID = np.array(list(product(np.arange(-10,11)*.02,repeat=2)))
TRUTH = np.array(list(product([-.05,.05],[-.03,.03])))


def bank(anchor,law,parameters,offsets,*,commands=COMMANDS):
    shifted = commands[None,:,:]+np.asarray(offsets)[:,None,:]
    k,a = shifted.reshape(-1,2).T
    return np.stack([predict(perturb(anchor,1+s,1+p),k,a,law).reshape(*shifted.shape)/anchor.load_n
                     for s,p in parameters])


def recover(table,observed,sd):
    """Discrete global weighted least squares using training commands only."""
    sd = np.asarray(sd,float)
    if sd.shape!=(2,) or not np.isfinite(sd).all() or np.any(sd<=0):
        raise ValueError('Require two positive noise scales.')
    if table.ndim!=3 or table.shape[1:]!=(2,2) or observed.shape[-2:]!=(2,2):
        raise ValueError('Expect exactly two commands with Fx and Fy.')
    if not np.isfinite(table).all() or not np.isfinite(observed).all():
        raise ValueError('Require finite forces.')
    x = (table/sd).reshape(len(table),4)
    y = (observed/sd).reshape(-1,4)
    # Drop the data-only squared norm, identical for every trial parameter.
    loss = (x*x).sum(axis=1)-2*y@x.T
    return loss.argmin(axis=1).reshape(observed.shape[:-2])


def evaluate(anchors,seed=2501,repeats=16):
    if type(repeats)!=int or repeats<1 or not support(anchors,*COMMANDS.T).all():
        raise ValueError('Require positive repeats and supported commands.')
    rng = np.random.default_rng(seed)
    blocks = {}
    for anchor in anchors:
        tables = {law:bank(anchor,law,GRID,[(0,0)])[:,0] for law in CASES}
        noise = rng.standard_normal((len(TRUTH),len(OFFSETS),repeats,len(COMMANDS),2))
        for generating in CASES:
            clean = bank(anchor,generating,TRUTH,OFFSETS)
            target = clean[:,0,HELD][:,None,None,:,:]
            for label,sd in [('equal',(.005,.005)),('lateral',(.005,.01))]:
                trials = clean[:,:,None]+noise*sd
                for name,ids in PAIRS.items():
                    for fitting,table in tables.items():
                        ix = recover(table[:,ids],trials[:,:,:,ids],sd)
                        estimates = GRID[ix]
                        error = estimates-TRUTH[:,None,None,:]
                        held = table[ix][:,:,:,HELD]-target
                        hit = (abs(estimates)>=.20).any(axis=-1)
                        blocks.setdefault((label,name,generating,fitting),[]).append(
                            (np.sum(error**2,axis=-1),np.mean(np.sum(held**2,axis=-1),axis=-1),hit))
    def metrics(groups):
        e,h,b = np.concatenate(groups,axis=1)
        return dict(trials=e.size,parameter_rms=float(e.mean()**.5),
                    held_force_rms=float(h.mean()**.5),boundary_rate=float(b.mean()),
                    worst_offset_parameter_rms=float(e.mean(axis=(0,2)).max()**.5))
    details = [dict(noise=l,pair=p,generating=g,fitting=f,**metrics(v))
               for (l,p,g,f),v in blocks.items()]
    summary = []
    for l,p,same in product(('equal','lateral'),PAIRS,(True,False)):
        subset = [row for (noise,pair,g,f),rows in blocks.items()
                  if (noise,pair,g==f)==(l,p,same) for row in rows]
        summary.append(dict(noise=l,pair=p,matched=same,**metrics(subset)))
    return dict(seed=seed,repeats=repeats,commands=COMMANDS.tolist(),pairs=PAIRS,held=HELD,
                truth=TRUTH.tolist(),offsets=OFFSETS,summary=summary,details=details)


def study(sweeps,seed,repeats):
    ref = baseline(sweeps)
    by_id = {s.run:s for s in sweeps}
    bank_ = {}
    for f in ref['folds']:
        ids = tuple(f['sources'])
        if ids not in bank_:
            bank_[ids] = Anchor.fit(f['load_n'],-1,*[axis(by_id[i]) for i in ids])
    return dict(version='brush-v25-1',sources=list(bank_),**evaluate(list(bank_.values()),seed,repeats),
                scope='Virtual parameter recovery and unshifted held commands. Same fitted pure axes.',
                **{k:ref[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--seed',type=int,default=2501)
    cli.add_argument('--repeats',type=int,default=16)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(study(read_archive(args.archive),args.seed,args.repeats),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
