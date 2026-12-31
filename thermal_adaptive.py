"""T12. Test whether early cooling evidence supports reusing a previous heat path."""
import argparse
import json
from pathlib import Path

import numpy as np

from brake_observer import LINK
from thermal_multirun import experiment as multirun, forecast, weights


def redraw(grid,history):
    """Redraw only conductance, preserving the joint capacity and gain marginal."""
    rows = np.asarray(grid,float)
    if rows.ndim!=2 or rows.shape[1]!=4 or not np.isfinite(rows).all() or np.any(rows<=0):
        raise ValueError('Invalid physical grid.')
    _,group = np.unique(rows[:,1:],axis=0,return_inverse=True)
    group = group.ravel()
    size = len(np.unique(rows[:,0]))
    if len(np.unique(rows,axis=0))!=len(rows) or np.any(np.bincount(group)!=size):
        raise ValueError('Require a complete link grid at every property combination.')
    mass = np.zeros((group.max()+1,history.shape[1]))
    np.add.at(mass,group,history)
    return mass[group]/size


def update(grid,training,target,chance):
    """Mix the two priors before observing the target. Sum the posterior redraw mass."""
    if not 0<chance<1 or training.ndim!=3 or training.shape[1:]!=target.shape or len(grid)!=len(target):
        raise ValueError('Invalid redraw probability or evidence layout.')
    history = weights(training)
    reset = redraw(grid,history)
    with np.errstate(divide='ignore'):
        prior = np.concatenate([np.log1p(-chance)+np.log(history),np.log(chance)+np.log(reset)])
    joint = weights([prior,np.concatenate([target,target])])
    keep,fresh = np.split(joint,2)
    return keep+fresh,fresh.sum(axis=0)


def protocols(grid,logs,pressure,brake):
    result = forecast(grid,logs,pressure,brake)
    for chance in (.1,.5):
        w,p = update(grid,logs[:2],logs[4],chance)
        result[f'adaptive_{chance}'] = dict(
            pressure_kpa=(w[:,:,None]*pressure).sum(axis=0),brake_k=(w*brake).sum(axis=0),
            link_w_k=LINK*(w.T@np.asarray(grid)[:,0]),effective_models=1/(w*w).sum(axis=0),
            diagnostics=dict(mean_redraw=float(p.mean()),above_half=float((p>.5).mean()),
                             trials=len(p)))
    return result


def experiment(seed=23011,repeats=32):
    result = multirun(seed,repeats,protocols=protocols)
    result.update(version='thermal-t12-1',redraw_priors=[.1,.5],
                  rule='Redraw conductance uniformly. Keep other properties joint. Early target only.')
    return result


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed',type=int,default=23011)
    cli.add_argument('--repeats',type=int,default=32)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(experiment(args.seed,args.repeats),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
