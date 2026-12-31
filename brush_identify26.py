"""V26. Select a third command on one load and test law recovery on another."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np

from brush_recovery25 import CASES, COMMANDS, GRID, HELD, OFFSETS, PAIRS, TRUTH, bank
from brush_braking import support
from brush_direction import study as baseline
from brush_load import Anchor
from kit_tydex import read_archive
from tire_bench import axis


BASE = COMMANDS[PAIRS['v24_equal']]
TEST = COMMANDS[HELD]
POOL = np.array([[-k/100,a] for a,k in product((2,3,4),range(1,9))
                 if [-k/100,a] not in np.vstack([BASE,TEST]).tolist()])
ALL = np.vstack([BASE,POOL,TEST])


def identify(table,readings,sd):
    """Profile out the two tire parameters under each law before comparing laws."""
    if (table.ndim!=4 or readings.ndim!=3 or table.shape[2:]!=readings.shape[1:] or
            readings.shape[1:] not in ((2,2),(3,2)) or np.shape(sd)!=(2,) or
            not np.isfinite(sd).all() or min(sd)<=0 or
            not np.isfinite(table).all() or not np.isfinite(readings).all()):
        raise ValueError('Expected two or three commands, two noise scales and finite forces.')
    x = (table/sd).reshape(*table.shape[:2],-1)
    y = (readings/sd).reshape(len(readings),-1)
    loss = (x*x).sum(axis=2)[:,None,:]-2*y@x.swapaxes(-2,-1)
    ix = loss.argmin(axis=2)
    best = np.take_along_axis(loss,ix[:,:,None],axis=2)[:,:,0]
    law = best.argmin(axis=0)
    tied = (best<=best.min(axis=0)+1e-8).sum(axis=0)>1
    return law,ix[law,np.arange(len(y))],tied


def evaluate(anchor,rng,repeats):
    if not support([anchor],*ALL.T).all():
        raise ValueError('Unsupported command.')
    tables = np.stack([bank(anchor,l,GRID,[(0,0)],commands=ALL)[:,0] for l in CASES])
    clean = np.stack([bank(anchor,l,TRUTH,OFFSETS,commands=ALL) for l in CASES])
    shape = (*clean.shape[:3],repeats)
    law,prop = [np.broadcast_to(x,shape).ravel() for x in
                (np.arange(len(CASES))[:,None,None,None],np.arange(len(TRUTH))[None,:,None,None])]
    noise = rng.normal(size=(*shape,len(ALL),2))
    target = clean[law,prop,0,-len(TEST):]
    results = {}
    for label,sd in [('equal',(.005,.005)),('lateral',(.005,.01))]:
        observed = (clean[:,:,:,None]+noise*sd).reshape(-1,len(ALL),2)
        rows = []
        for i in range(len(POOL)+1):
            ids = [0,1] if not i else [0,1,i+1]
            pred,ix,tie = identify(tables[:,:,ids],observed[:,ids],sd)
            e = GRID[ix]-TRUTH[prop]
            held = tables[pred,ix,-len(TEST):]-target
            rows.append(dict(correct=float(((pred==law)&~tie).mean()),ambiguous=float(tie.mean()),
                             by_law=[float(((pred==l)&~tie)[law==l].mean()) for l in range(len(CASES))],
                             param_mse=float(np.mean(np.sum(e**2,axis=1))),
                             force_mse=float(np.mean(np.sum(held**2,axis=2))),trials=len(law)))
        results[label] = rows
    return results


def select(training):
    """Maximize worst noise-profile accuracy, breaking ties by parameter error."""
    a = np.array([[r['correct'] for r in rows] for rows in training.values()])
    b = np.array([[r['param_mse'] for r in rows] for rows in training.values()])
    return max(range(1,a.shape[1]),key=lambda i:(a[:,i].min(),-b[:,i].mean()))


def study(sweeps,seed=2601,repeats=8):
    if type(repeats)!=int or repeats<1:
        raise ValueError('Require positive repeats.')
    ref = baseline(sweeps)
    by_id = {s.run:s for s in sweeps}
    anchors = {}
    for f in ref['folds']:
        ids = tuple(f['sources'])
        if ids not in anchors:
            anchors[ids] = Anchor.fit(f['load_n'],-1,*[axis(by_id[i]) for i in ids])
    loads = sorted({a.load_n for a in anchors.values()})
    if len(loads)!=2 or any(sum(a.load_n==g for a in anchors.values())!=2 for g in loads):
        raise ValueError('Require two independent pure fits per load.')
    rng = np.random.default_rng(seed)
    grouped = {}
    for load in loads:
        fits = [evaluate(a,rng,repeats) for a in anchors.values() if a.load_n==load]
        grouped[load] = {}
        for label in fits[0]:
            rows = []
            for a,b in zip(*(f[label] for f in fits),strict=True):
                row = {k:np.mean([a[k],b[k]],axis=0).tolist() for k in a}
                row['trials'] = a['trials']+b['trials']
                rows.append(row)
            grouped[load][label] = rows
    folds = []
    for train,test in (loads,loads[::-1]):
        i = select(grouped[train])
        folds.append(dict(train=train,test=test,third=POOL[i-1].tolist(),index=i,
                          scores={k:dict(pair=v[0],triple=v[i]) for k,v in grouped[test].items()}))
    return dict(version='brush-v26-1',sources=list(anchors),seed=seed,repeats=repeats,laws=CASES,
                base=BASE.tolist(),held=TEST.tolist(),pool=POOL.tolist(),folds=folds,profiles=grouped,
                scope='Virtual law identification with same pure axes. Index 0 denotes the pair.',
                **{k:ref[k] for k in ('source','attribution','license','sha256')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--seed',type=int,default=2601)
    cli.add_argument('--repeats',type=int,default=8)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    report = study(read_archive(args.archive),args.seed,args.repeats)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(json.dumps(report,allow_nan=False,indent=2)+'\n')
