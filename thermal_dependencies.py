"""T6. Synthetic dependency stress test and split calibration of T5 uncertainty bands."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from pathlib import Path

import numpy as np

from tire_cooling import response
from tire_uncertainty import FACTORS, combine, demo, scenario, study

TARGETS = ('gas_k','bias_kpa','pressure_trace_kpa')


def scenarios(rho, pressure_rho=None):
    """Two binary pairs with identical symmetric marginals for every correlation."""
    if pressure_rho is None:
        pressure_rho = rho
    if not (-1 < rho < 1 and -1 < pressure_rho < 1):
        raise ValueError('Use an interior correlation.')
    rows = []
    for s,t,v,p in product((-1,1),repeat=4):
        m = dict.fromkeys(FACTORS,1.)
        m.update(skin=1+.15*s,tread=1+.15*t,volume_over_reference=1+.01*v,
                 reference_abs_kpa=1+.01*p)
        rows.append(dict(name=f'{s}/{t}/{v}/{p}',weight=(1+rho*s*t)*(1+pressure_rho*v*p)/16,multipliers=m))
    return rows


def trial(args):
    return capture(args)


def capture(args, *, evaluation_response=None):
    """Change the synthetic holdout physics only. Inference always uses the nominal model."""
    seed,*correlations = args
    rng = np.random.default_rng(seed)
    data,truth = demo()
    data.update(cutoffs_s=[300],scenarios=scenarios(.8))
    population = scenarios(*correlations)
    actual = rng.choice(population,p=[s['weight'] for s in population])
    network = scenario(data['network'],actual)
    if len(data['evaluation'])!=1:
        raise ValueError('Need exactly one evaluation capture.')
    for run in data['training']+data['evaluation']:
        initial = run['initial_k'] if 'initial_k' in run else run['initial_skin_k']+truth['hidden_initial_k']
        holdout = run is data['evaluation'][0]
        generate = evaluation_response if holdout and evaluation_response is not None else response
        temps = generate(network,dict(run,initial_k=initial),[1.2,.85,1.4])[0]
        run['skin_k'] = (temps[:,:3]+rng.normal(0,.15,temps[:,:3].shape)).tolist()
    bias = rng.normal()
    m = actual['multipliers']
    pressure = (.9*m['reference_abs_kpa']/m['volume_over_reference']*temps[:,7]
                +bias+rng.normal(0,.4,len(temps)))
    run['pressure']['absolute_kpa'] = pressure.tolist()
    held = pressure[np.asarray(run['time_s'])>=data['forecast_s']]
    result = study(data)
    if result['status']!='estimated':
        raise ValueError('Unresolved scenario. No trial may be dropped.')
    traces = [s['windows'][0] for s in result['evaluation'][0]['scenarios']]
    row = dict(actual=actual['name'])
    for name,r in [('independent',0.),('dependent',.8)]:
        mixture = combine(traces,[s['weight'] for s in scenarios(r)],run)
        gas,b,forecast = (mixture[k] for k in ('initial_k','bias_kpa','forecast_sensor_kpa'))
        def measure(target,dist,index=None):
            mean,sd = [np.asarray(dist[k]) for k in ('mean','total_sd')]
            if index is not None:
                mean,sd = mean[index],sd[index]
            if not np.isfinite(sd).all() or np.any(sd<=0):
                raise ValueError('Unresolved scale.')
            return dict(score=float(np.max(abs(target-mean)/sd)),mean_sd=float(np.mean(sd)))
        row[name] = dict(gas_k=measure(truth['hidden_initial_k'][4],gas,4),bias_kpa=measure(bias,b),
                         pressure_trace_kpa=measure(held,forecast))
        if evaluation_response is not None:
            error = np.asarray(forecast['mean'])-held
            row[name]['pressure_error_kpa'] = error.tolist()
    return row


def calibrate(rows):
    """90% split-conformal multiplier. One nonconformity score per complete capture."""
    rank = (9*(len(rows)+1)+9)//10
    if rank>len(rows):
        raise ValueError('At least nine calibration captures required.')
    result = {}
    for mode in ('independent','dependent'):
        result[mode] = {}
        for k in TARGETS:
            x = np.asarray([r[mode][k]['score'] for r in rows],float)
            if not np.isfinite(x).all() or min(x)<0:
                raise ValueError('Need finite nonnegative scores.')
            result[mode][k] = float(np.sort(x)[rank-1])
    return dict(rank=rank,multipliers=result)


def evaluate(rows,frozen):
    result = {}
    for mode,limits in frozen['multipliers'].items():
        result[mode] = {}
        for k,q in limits.items():
            scores = np.asarray([r[mode][k]['score'] for r in rows])
            sd = np.array([r[mode][k]['mean_sd'] for r in rows])
            if not len(rows) or not np.isfinite([scores,sd]).all() or min(sd)<=0 or min(scores)<0:
                raise ValueError('Invalid evaluation captures.')
            result[mode][k] = dict(n=len(rows),covered=int((scores<=q).sum()),
                                   coverage=float(np.mean(scores<=q)),mean_sd=float(sd.mean()),
                                   mean_half_width=float(q*sd.mean()))
    return result


def experiment(ncal,ntest,seed,workers):
    if ncal<9 or ntest<1 or workers<1:
        raise ValueError('Need at least nine calibration trials and positive test and worker counts.')
    streams = np.random.SeedSequence(seed).spawn(3)
    report = dict(version='thermal-t6-1',seed=seed,synthetic=True,coverage_target=.90,
                  scope='Separate target bands. Whole pressure trace per capture. No guarantee under shift.',
                  scenarios=scenarios(.8))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        def batch(i,n,rho):
            return list(pool.map(trial,[(s,rho) for s in streams[i].spawn(n)]))
        calibration = batch(0,ncal,.8)
        frozen = calibrate(calibration)
        report.update(calibration=calibration,frozen=frozen)
        for i,key,rho in [(1,'matched',.8),(2,'shifted',-.8)]:
            rows = batch(i,ntest,rho)
            report[key] = dict(rho=rho,summary=evaluate(rows,frozen),trials=rows)
    return report


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--calibration',type=int,default=96)
    cli.add_argument('--evaluation',type=int,default=128)
    cli.add_argument('--seed',type=int,default=18006)
    cli.add_argument('--workers',type=int,default=1)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error('Choose a new output path.')
    result = experiment(args.calibration,args.evaluation,args.seed,args.workers)
    encoded = json.dumps(result,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
