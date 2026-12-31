"""T11. Share physical parameters across independent synthetic brake cooling runs."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np

from brake_observer import LINK, NOISE, SWITCH, Observer, signals, trajectory
from thermal_coupling import GRID, NOMINAL, properties
from tire_cooling import NAMES, fit
from tire_pressure import demo, pressure_factor


# Nested candidate grids. Equal mass per candidate within each grid.
FINE = tuple(product((.5,.75,1.,1.25,1.5),(.85,1.,1.15),(.85,1.,1.15),(.99,1.,1.01)))
OFF_GRID = tuple(product((.8,1.2),(.9,1.1),(.9,1.1),(.993,1.007)))
STARTS = (10.,130.,70.)  # Initial brake minus rim, kelvin


def weights(logs):
    """Normalize independent per-run log evidence over candidate physical models."""
    x = np.asarray(logs,float)
    if x.ndim!=3 or not x.size or np.isnan(x).any() or np.isposinf(x).any():
        raise ValueError('Expected run by model by replicate log evidence.')
    score = x.sum(axis=0)
    if not np.isfinite(score).any(axis=0).all():
        raise ValueError('No admissible candidate for a capture.')
    w = np.exp(score-score.max(axis=0))
    return w/w.sum(axis=0)


def forecast(grid,logs,pressure,brake):
    """Keep the target state and pressure offset local, including with frozen weights."""
    # Run order: two varied, two repeated, then one independent target.
    if logs.ndim!=3 or logs.shape[:2]!=(5,len(grid)) or len(set(grid))!=len(grid):
        raise ValueError('Require five captures and distinct physical candidates.')
    if pressure.ndim!=3 or pressure.shape[:2]!=logs.shape[1:] or brake.shape!=logs.shape[1:]:
        raise ValueError('Incorrect target prediction layout.')
    result = {}
    for name,ids in [('target',[4]),('repeat',[2,3,4]),('frozen',[0,1]),('varied',[0,1,4])]:
        # The frozen family keeps training weights except that a nonphysical
        # target state cannot contribute a forecast under any protocol.
        target_mask = np.where(np.isfinite(logs[-1]),0.,-np.inf)
        w = weights(np.concatenate([logs[ids],target_mask[None]]))
        result[name] = dict(pressure_kpa=(w[:,:,None]*pressure).sum(axis=0),
                            brake_k=(w*brake).sum(axis=0),
                            link_w_k=LINK*(w.T@np.asarray(grid)[:,0]),
                            effective_models=1/(w*w).sum(axis=0))
    return result


def captures(net,run,start,row,noise,*,shift=False):
    """Change only the target conductance in the shifted comparison."""
    network,capture,link = properties(net,run,row)
    def clean(rise,g):
        x = np.r_[start,start[8]+rise]
        y = trajectory(network,capture,[1.2,.85,1.4],x,link=g)
        return signals(y,pressure_factor(capture),0.)
    low,high,warm = [clean(rise,link) for rise in STARTS]
    target_link = LINK*(2-row[0]) if shift else link
    target = clean(STARTS[2],target_link) if shift else warm
    # Reuse noise for paired training protocols, never between training and target.
    readings = np.stack([low,high,warm,warm,target])[:,None]+noise[[0,1,0,1,2]]
    return readings,target_link


def experiment(seed=23011,repeats=32,*,protocols=forecast):
    if type(repeats)!=int or repeats<1:
        raise ValueError('Require positive replicates.')
    data,known = demo()
    net,run = data['network'],data['evaluation'][0]
    fitted = fit(net,data['training'])
    if fitted['status']!='fitted':
        raise ValueError('Cooling fit failed.')
    scales = [fitted['scales'][k] for k in NAMES]
    time = np.array(run['time_s'])
    start = np.r_[run['initial_skin_k'],known['hidden_initial_k']]
    rng = np.random.default_rng(seed)
    groups = {'nominal':[], 'shared':[], 'shift':[]}
    for row in (NOMINAL,*OFF_GRID):
        noise = rng.normal(size=(3,repeats,len(time),6))*NOISE
        noise[:,:,:,3] += rng.normal(size=(3,repeats,1))
        if row==NOMINAL:
            groups['nominal'].append(captures(net,run,start,row,noise))
        else:
            for group in ('shared','shift'):
                groups[group].append(captures(net,run,start,row,noise,shift=group=='shift'))
    results = {}
    for mode in ('latent','both'):
        bank = {}
        for row in FINE:
            network,capture,link = properties(net,run,row)
            bank[row] = Observer(network,capture,scales,mode,link=link)
        results[mode] = {}
        for group,parts in groups.items():
            readings = np.concatenate([y for y,_ in parts],axis=1)
            truth = dict(link_w_k=np.repeat([g for _,g in parts],repeats),
                         pressure_kpa=readings[-1][:,time>=360.,3],brake_k=start[8]+STARTS[2])
            early = readings[:,:,time<=SWITCH,:]
            inputs = early.reshape(-1,*early.shape[2:])
            logs,pressure,brake = [],[],[]
            for model in bank.values():
                valid = model.admissible(inputs)
                e = np.full(len(inputs),-np.inf)
                forecasts = np.zeros((len(inputs),int((time>=360.).sum())))
                initial = np.zeros(len(inputs))
                if valid.any():
                    states,p,e[valid] = model.estimate(inputs[valid],evidence=True)
                    forecasts[valid] = p['unchanged']
                    initial[valid] = states[:,6]
                logs.append(e.reshape(5,-1))
                pressure.append(forecasts[-early.shape[1]:])
                brake.append(initial[-early.shape[1]:])
            out = {}
            for label,grid in [('coarse',GRID),('fine',FINE)]:
                ix = [FINE.index(row) for row in grid]
                log_grid = np.stack(logs,axis=1)[:,ix]
                estimates = protocols(grid,log_grid,np.asarray(pressure)[ix],np.asarray(brake)[ix])
                def metrics(pred):
                    def score(k):
                        e = pred[k]-truth[k]
                        return dict(rmse=float(np.sqrt(np.mean(e*e))),bias=float(e.mean()))
                    return dict(**pred.get('diagnostics',{}),effective_models=float(pred['effective_models'].mean()),
                                **{k:score(k) for k in truth})
                out[label] = {name:metrics(pred) for name,pred in estimates.items()}
                out[label]['screen'] = dict(rejected_by_run=np.isneginf(log_grid).sum(axis=(1,2)).tolist(),
                                           candidates_per_run=len(grid)*early.shape[1])
            results[mode][group] = out
    return dict(version='thermal-t11-1',synthetic=True,seed=seed,repeats=repeats,scales=scales,
                starts_k=STARTS,observed_until_s=SWITCH,forecast_s=time[time>=360.].tolist(),
                off_grid=OFF_GRID,coarse=GRID,fine=FINE,results=results,
                scope='Synthetic cooling. Fixed skin start, per-run nuisance states. Shift reflects link about nominal.')


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed',type=int,default=23011)
    cli.add_argument('--repeats',type=int,default=32)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(experiment(args.seed,args.repeats),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
