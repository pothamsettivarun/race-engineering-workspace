"""T8. Paired synthetic stress tests for omitted wheel heat and changed air cooling."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path

import numpy as np

from thermal_dependencies import capture, evaluate
from thermal_robustness import GRID, freeze
from tire_cooling import response


# Illustrative stress levels only. The inference network never sees this extra node.
CAPACITY, LINK, AIR = 3000., 3., 6.  # J/K, W/K, W/K
SWITCH = 300.
CASES = {'control':(None,1.),'warm':(40.,1.),'hot':(100.,1.),
         'air':(None,.75),'combined':(100.,.75)}


def truth(network, run, scales, *, case):
    """Propagate a passive reservoir and carry all states across an airflow change."""
    rise,flow = CASES[case]
    reservoir = None if rise is None else (CAPACITY,run['initial_k'][8]+rise,LINK,AIR)
    return propagate(network,run,scales,reservoir,flow)


def propagate(network,run,scales,reservoir,flow):
    if not np.isfinite(flow) or flow<=0:
        raise ValueError('Require a positive cooling multiplier.')
    if flow==1.:
        return response(network,run,scales,reservoir=reservoir)
    times = np.asarray(run['time_s'],float)
    if times.ndim!=1 or not np.isfinite(times).all() or np.any(np.diff(times)<=0):
        raise ValueError('Expected ordered times.')
    cut = np.searchsorted(times,SWITCH)
    first = dict(run,time_s=np.r_[times[:cut],SWITCH])
    early,_ = response(network,first,scales,reservoir=reservoir)
    late = times[cut:]-SWITCH
    if not late.size:
        return early[:-1],None
    second = dict(run,time_s=late,initial_k=early[-1,:9],air_w_k=np.asarray(run['air_w_k'])*flow)
    if reservoir is not None:
        capacity,_,link,air = reservoir
        reservoir = (capacity,early[-1,9],link,air*flow)
    tail,_ = response(network,second,scales,reservoir=reservoir)
    return np.vstack((early[:-1],tail)),None


def paired(args):
    # Reinitialize the RNG from the same seed for every counterfactual.
    cases = {key:capture(args,evaluation_response=partial(truth,case=key)) for key in CASES}
    if len({r['actual'] for r in cases.values()})!=1:
        raise ValueError('Unpaired thermal scenarios.')
    return cases


def summarize(rows, fit):
    results = {}
    for key in CASES:
        batch = [r[key] for r in rows]
        scores = evaluate(batch,fit)
        for mode,metrics in scores.items():
            errors = np.array([r[mode]['pressure_error_kpa'] for r in batch])
            if not np.isfinite(errors).all():
                raise ValueError('Nonfinite pressure error.')
            limit = fit['multipliers'][mode]['pressure_trace_kpa']
            def covered(case):
                return np.array([r[case][mode]['pressure_trace_kpa']['score']<=limit for r in rows])
            before,after = covered('control'),covered(key)
            metrics['diagnostics'] = dict(lost=int((before & ~after).sum()),gained=int((~before & after).sum()),
                                         pressure_rmse_kpa=float(np.mean(errors**2)**.5),
                                         mean_error_kpa=errors.mean(axis=0).tolist())
        results[key] = scores
    return results


def experiment(prior, n, seed, workers):
    if n<1 or workers<1 or prior['version']!='thermal-t7-1' or prior['synthetic'] is not True:
        raise ValueError('Need a synthetic T7 report, positive trial count and workers.')
    groups = {tuple(g['rho']):g['trials'] for g in prior['calibration']}
    if len(prior['calibration'])!=4 or freeze(groups)!=prior['frozen']:
        raise ValueError('T7 calibration does not match the frozen limits.')
    fit = prior['frozen']['robust']
    # Domain separation from T7 draws, including when the caller reuses its seed.
    streams = np.random.SeedSequence(seed,spawn_key=(8,)).spawn(len(GRID))
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for pair,stream in zip(GRID,streams,strict=True):
            batch = list(pool.map(paired,[(s,*pair) for s in stream.spawn(n)]))
            rows.append(dict(rho=list(pair),summary=summarize(batch,fit),pairs=batch))
    return dict(version='thermal-t8-1',synthetic=True,seed=seed,t7_seed=prior['seed'],frozen=fit,
                cases=CASES,switch_s=SWITCH,reservoir=dict(capacity_j_k=CAPACITY,rim_w_k=LINK,air_w_k=AIR),
                summary=summarize([r for g in rows for r in g['pairs']],fit),evaluation=rows,
                scope='Paired synthetic responses with shared noise. No recalibration or physical accuracy claim.')


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('t7',type=Path)
    cli.add_argument('--evaluation',type=int,default=32)
    cli.add_argument('--seed',type=int,default=20008)
    cli.add_argument('--workers',type=int,default=1)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error('Choose a new output path.')
    report = experiment(json.loads(args.t7.read_text(encoding='utf8')),args.evaluation,args.seed,args.workers)
    encoded = json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
