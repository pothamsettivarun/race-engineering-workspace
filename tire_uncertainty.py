"""T5. Propagate weighted joint thermal and pressure-reference scenarios through T4."""
import argparse
import json
from pathlib import Path

import numpy as np

from tire_cooling import NAMES, check_captures, fit
from tire_heat import NODES, _array
from tire_pressure import demo as pressure_demo, observe

FACTORS = ('skin','tread','carcass','rim','volume_over_reference','reference_abs_kpa','reference_gas_k')


def _weights(weights):
    w = np.asarray(weights,float)
    if (w.ndim!=1 or not len(w) or not np.isfinite(w).all() or w.min()<=0
            or not np.isclose(w.sum(),1.,rtol=0,atol=1e-10)):
        raise ValueError('Need positive finite weights summing to one.')
    return w


def moments(weights,means,sds):
    """Total variance for a finite mixture, including dispersion of conditional means."""
    w = _weights(weights)
    x = np.asarray(means,float)
    sd = np.asarray(sds,float)
    if (not x.ndim or len(x)!=len(w) or sd.shape!=x.shape or not sd.size
            or not np.isfinite(x).all() or not np.isfinite(sd).all() or sd.min()<0):
        raise ValueError('Need finite aligned estimates, nonnegative SDs and positive weights summing to one.')
    average = lambda v: np.average(v,axis=0,weights=w)
    center = average(x)
    within = average(sd**2)
    between = average((x-center)**2)
    return dict(mean=center.tolist(),conditional_sd=np.sqrt(within).tolist(),
                scenario_sd=np.sqrt(between).tolist(),total_sd=np.sqrt(within+between).tolist())


def scenario(network,row):
    factors = row['multipliers']
    if set(factors)!=set(FACTORS) or min(_array([factors[k] for k in FACTORS],7))<=0:
        raise ValueError('Specify all seven positive physical multipliers.')
    c = _array(network['capacities_j_k'],9).copy()
    for key,idx in zip(FACTORS[:4],(slice(0,3),slice(3,6),6,8)):
        c[idx] *= factors[key]
    return dict(network,capacities_j_k=c.tolist())


def combine(rows,weights,run):
    def summary(key,sd):
        return moments(weights,[w[key] for w in rows],[w[sd] for w in rows])
    pressures = summary('forecast_sensor_kpa','predictive_sd_kpa')
    time = rows[0]['forecast_time_s']
    lookup = dict(zip(run['time_s'],run['pressure']['absolute_kpa']))
    errors = [y-lookup[t] for y,t in zip(pressures['mean'],time) if lookup[t] is not None]
    return dict(cutoff_s=rows[0]['cutoff_s'],first_pressure_s=rows[0]['first_pressure_s'],
                initial_k=summary('hidden_initial_k','hidden_sd_k'),bias_kpa=summary('bias_kpa','bias_sd_kpa'),
                forecast_time_s=time,forecast_sensor_kpa=pressures,observed_samples=len(errors),
                forecast_rmse_kpa=float(np.sqrt(np.mean(np.square(errors)))))


def study(data):
    train,test = check_captures(data)
    cuts = np.asarray(data['cutoffs_s'],float)
    if (cuts.ndim!=1 or not cuts.size or not np.isfinite(cuts).all() or cuts[0]<=0
            or np.any(np.diff(cuts)<=0) or not cuts[-1]<data['forecast_s']):
        raise ValueError('Use increasing observation cutoffs before the forecast.')
    cases = data['scenarios']
    weights = [r['weight'] for r in cases]
    names = [r['name'] for r in cases]
    if not cases or any(not isinstance(n,str) or not n.strip() for n in names) or len(set(names))!=len(names):
        raise ValueError('Use distinct scenario names.')
    _weights(weights)
    mode = data['capacity_scope']
    if mode not in ('shared','evaluation_only'):
        raise ValueError('Choose shared or evaluation_only capacity uncertainty.')
    prepared = []
    # Pressure-only variations share a cooling fit for these training traces.
    calibrations = {}
    for row in cases:
        net = scenario(data['network'],row)
        training_net = net if mode=='shared' else data['network']
        key = tuple(training_net['capacities_j_k'])
        if key not in calibrations:
            calibrations[key] = fit(training_net,train)
        calibration = calibrations[key]
        if calibration['status']!='fitted':
            return dict(status='unresolved',scenario=row['name'],reason=calibration['reason'])
        prepared.append((net,calibration))
    results = []
    for run in test:
        traces = []
        for row,(net,calibration) in zip(cases,prepared):
            p = run['pressure'].copy()
            for k in FACTORS[4:]:
                p[k] *= row['multipliers'][k]
            scales = [calibration['scales'][k] for k in NAMES]
            def solve(t):
                return observe(net,dict(run,pressure=p),scales,data['sensor_sd_k'],t,data['forecast_s'])
            last = solve(cuts[-1])
            windows = [solve(t) if t>=last['first_pressure_s'] else None for t in cuts[:-1]]+[last]
            traces.append(dict(name=row['name'],weight=row['weight'],windows=windows))
        merged = []
        for i,t in enumerate(cuts):
            values = [s['windows'][i] for s in traces]
            merged.append(dict(status='no_pressure',cutoff_s=float(t)) if values[0] is None
                          else combine(values,weights,run))
        results.append(dict(group=run['group'],windows=merged,scenarios=traces))
    return dict(status='estimated',calibrations={n:f for n,(_,f) in zip(names,prepared)},evaluation=results)


def demo():
    data,truth = pressure_demo()
    unit = dict.fromkeys(FACTORS,1.)
    rows = [dict(name='nominal',weight=.30,multipliers=unit)]
    for k,delta in zip(FACTORS,(.15,.15,.15,.15,.01,.002,.002)):
        for sign,label in [(-1,'low'),(1,'high')]:
            rows.append(dict(name=k+'_'+label,weight=.05,multipliers={**unit,k:1+sign*delta}))
    return dict(data,scenarios=rows,capacity_scope='shared'),truth


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo',action='store_true')
    mode.add_argument('--input',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    data,truth = demo() if args.demo else (json.loads(args.input.read_text(encoding='utf8')),None)
    report = dict(version='thermal-t5-1',hidden_nodes=NODES[3:],synthetic=args.demo,inputs=data,result=study(data),
                  scope='Fixed scenario weights. Marginal SDs, not calibrated coverage or posterior model weights.')
    if args.demo:
        report['synthetic_truth'] = truth
    encoded = json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
