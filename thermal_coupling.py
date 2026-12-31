"""Thermal T10. Marginalize heat path, capacity and pressure uncertainty before forecasting."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np

from brake_observer import LINK, NOISE, SWITCH, Observer, signals, trajectory
from tire_cooling import NAMES, fit
from tire_pressure import demo, pressure_factor


# Multipliers for brake-rim conductance, skin and tread heat capacity and kPa/K.
GRID = tuple(product((.5,1.,1.5),(.85,1.,1.15),(.85,1.,1.15),(.99,1.,1.01)))
NOMINAL = (1.,)*4
FAMILIES = {
    'fixed':(),
    'link':(0,),
    'capacity':(1,2),
    'pressure':(3,),
    'joint':(0,1,2,3),
}


def properties(net,run,row):
    link,skin,tread,gain = row
    if not np.isfinite(row).all() or min(row)<=0:
        raise ValueError('Require finite positive physical scales.')
    capacity = np.array(net['capacities_j_k'],float)
    capacity[:3] *= skin
    capacity[3:6] *= tread
    p = run['pressure']
    return (dict(net,capacities_j_k=capacity),dict(run,pressure=dict(p,reference_abs_kpa=p['reference_abs_kpa']*gain)),
            LINK*link)


def average(models,observations):
    """All grid points have equal prior mass within each family."""
    if set(models)!=set(GRID) or len({m.mode for m in models.values()})!=1:
        raise ValueError('A complete grid for one sensor layout is required.')
    scores,states,forecasts = [],[],[]
    for row in GRID:
        state,p,loglike = models[row].estimate(observations,evidence=True)
        scores.append(loglike)
        states.append(state)
        forecasts.append(p['unchanged'])
    scores,states,forecasts = map(np.asarray,(scores,states,forecasts))
    results = {}
    for name,axes in FAMILIES.items():
        ids = [i for i,row in enumerate(GRID) if all(x==1. or j in axes for j,x in enumerate(row))]
        logs = scores[ids]
        w = np.exp(logs-logs.max(axis=0))
        w /= w.sum(axis=0)
        results[name] = dict(pressure_kpa=(w[:,:,None]*forecasts[ids]).sum(axis=0),
                             brake_k=(w*states[ids,:,6]).sum(axis=0),
                             link_w_k=LINK*(w.T@np.array(GRID)[ids,0]),
                             gain=w.T@np.array(GRID)[ids,3],
                             effective_models=1/(w*w).sum(axis=0))
    return results


def experiment(seed=22010,repeats=64):
    if type(repeats)!=int or repeats<1:
        raise ValueError('Require positive replicates.')
    data,known = demo()
    net,run = data['network'],data['evaluation'][0]
    fitted = fit(net,data['training'])
    if fitted['status']!='fitted':
        raise ValueError('Cooling fit failed.')
    scales = [fitted['scales'][k] for k in NAMES]
    time = np.array(run['time_s'])
    rng = np.random.default_rng(seed)
    # The off-grid cases use independent draws and both signs on every axis.
    offgrid = list(product((.75,1.25),(.9,1.1),(.9,1.1),(.993,1.007)))
    cases = [('nominal',NOMINAL),('half_link',(.5,1.,1.,1.)),('capacity_only',(1.,.9,1.1,1.)),
             ('gain_only',(1.,1.,1.,1.007))]+[('off_grid',r) for r in offgrid]
    batches = []
    for name,row in cases:
        network,capture,link = properties(net,run,row)
        x = np.r_[run['initial_skin_k'],known['hidden_initial_k']]
        start = np.r_[x,x[8]+100]
        truth = trajectory(network,capture,[1.2,.85,1.4],start,link=link)
        clean = signals(truth,pressure_factor(capture),0.)
        readings = clean+rng.normal(size=(repeats,len(time),6))*NOISE
        readings[:,:,3] += rng.normal(size=(repeats,1))
        batches.append((name,row,readings,start[-1]))
    # Stack observations for efficient batched solves. No update sees forecast readings.
    y = np.concatenate([b[2] for b in batches])
    output = {}
    for mode in ('latent','both'):
        grid = {}
        for row in GRID:
            network,capture,link = properties(net,run,row)
            grid[row] = Observer(network,capture,scales,mode,link=link)
        prediction = average(grid,y[:,time<=SWITCH])
        errors = {}
        for i,(name,row,_,brake) in enumerate(batches):
            ids = slice(i*repeats,(i+1)*repeats)
            truth = dict(pressure_kpa=y[ids][:,time>=360.,3],brake_k=brake,link_w_k=LINK*row[0],gain=row[3])
            for family,p in prediction.items():
                group = errors.setdefault(name,{}).setdefault(family,[])
                group.append({k:p[k][ids]-v for k,v in truth.items()} |
                             dict(effective_models=p['effective_models'][ids]))
        def summarize(parts):
            result = {}
            for key in parts[0]:
                e = np.concatenate([part[key] for part in parts])
                result[key] = float(e.mean()) if key=='effective_models' else dict(
                    rmse=float(np.sqrt(np.mean(e*e))),bias=float(e.mean()))
            return result
        output[mode] = {case:{name:summarize(parts) for name,parts in group.items()} for case,group in errors.items()}
    return dict(version='thermal-t10-1',synthetic=True,seed=seed,repeats=repeats,scales=scales,
                axes=['link','skin','tread','pressure_gain'],grid=GRID,cases=cases,results=output,
                observed_until_s=SWITCH,forecast_s=time[time>=360.].tolist(),
                scope='Synthetic hot cooling only. Conditional on a discrete grid and sensor assumptions.')


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed',type=int,default=22010)
    cli.add_argument('--repeats',type=int,default=64)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(experiment(args.seed,args.repeats),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
