"""T4. Pressure-assisted initial-state inference for closed, unpowered cooling captures."""
import argparse
import json
from pathlib import Path

import numpy as np

from tire_cooling import NAMES, _observed, response
from tire_heat import NODES, _array
from tire_observer import demo as skin_demo, estimate, study as skin_study


def pressure_factor(run):
    """kPa per kelvin at the fixed test volume. Reference is an independent fill measurement."""
    p = run['pressure']
    if p.get('sealed') is not True or p.get('constant_volume') is not True:
        raise ValueError('Require a sealed tire at constant test volume.')
    ref,temp,ratio,noise,bias = _array([p['reference_abs_kpa'],p['reference_gas_k'],p['volume_over_reference'],
                                       p['noise_sd_kpa'],p['bias_sd_kpa']],5)
    if min(ref,temp,ratio,noise,bias)<=0:
        raise ValueError('Use positive absolute pressure, temperature, volume ratio and uncertainties.')
    return ref/(temp*ratio)


def observe(network,run,scales,sensor_sd_k,cutoff_s,forecast_s,delay_s=0.):
    """Condition the T3 posterior on independent pressure readings with a shared sensor bias."""
    factor = pressure_factor(run)
    p = run['pressure']
    time = np.asarray(run['time_s'],float)
    readings = p['absolute_kpa']
    if not isinstance(readings,list) or len(readings)!=len(time) or not 0<=delay_s<np.inf:
        raise ValueError('Supply aligned absolute pressure or null and a nonnegative delay.')
    valid = np.array([x is not None for x in readings])
    values = np.asarray(readings,float)
    if values.shape!=time.shape or not np.all(np.isfinite(values[valid]) & (values[valid]>0)):
        raise ValueError('Pressure must be finite and absolute. Use null for missing samples.')
    use = valid & (time<=cutoff_s) & (time>=delay_s)
    held = time>=forecast_s
    if not use.any() or not valid[held].any():
        raise ValueError('Need pressure in both the observation and the separate forecast windows.')
    skin = estimate(network,run,scales,sensor_sd_k,cutoff_s,forecast_s)
    start = np.r_[run['initial_skin_k'],skin['hidden_initial_k']]
    def simulate(initial):
        return response(network,dict(run,initial_k=initial),scales)[0]
    base = simulate(start)
    jac = np.stack([simulate(start+step)-base for step in np.eye(9)[3:]],axis=-1)
    # Six correlated initial temperatures and one common, zero-mean instrument offset.
    root = np.zeros((7,7))
    root[:6,:6] = np.linalg.cholesky(skin['covariance_k2'])
    root[6,6] = p['bias_sd_kpa']
    h = np.column_stack((factor*jac[:,7],np.ones(len(time))))
    residual = values[use]-factor*base[use,7]
    design = h[use]@root/p['noise_sd_kpa']
    # Stack the unit prior to keep even a single pressure sample well posed.
    q,r = np.linalg.qr(np.vstack((design,np.eye(7))),mode='reduced')
    posterior_root = np.linalg.solve(r.T,root.T).T
    increment = posterior_root@(q[:use.sum()].T@(residual/p['noise_sd_kpa']))
    updated = start[3:]+increment[:6]
    if not np.isfinite(updated).all() or min(updated)<=0:
        raise ValueError('Invalid inferred initial temperatures.')
    actual = simulate(np.r_[start[:3],updated])
    prediction = factor*actual[held,7]+increment[6]
    pred_sd = np.sqrt(np.sum((h[held]@posterior_root)**2,axis=1)+p['noise_sd_kpa']**2)
    covariance = posterior_root@posterior_root.T
    def error(y):
        return float(np.sqrt(np.mean((y[valid[held]]-values[held & valid])**2)))
    return dict(cutoff_s=float(cutoff_s),pressure_samples=int(use.sum()),first_pressure_s=float(time[use][0]),
                skin_only_initial_gas_k=skin['hidden_initial_k'][4],skin_only_gas_sd_k=skin['hidden_sd_k'][4],
                hidden_initial_k=updated.tolist(),hidden_sd_k=np.sqrt(np.diag(covariance)[:6]).tolist(),
                bias_kpa=float(increment[6]),bias_sd_kpa=float(np.sqrt(covariance[6,6])),
                forecast_time_s=time[held].tolist(),forecast_sensor_kpa=prediction.tolist(),
                predictive_sd_kpa=pred_sd.tolist(),forecast_rmse_kpa=error(prediction),
                skin_only_rmse_kpa=error(factor*base[held,7]),skin_only_rmse_k=skin['forecast_rmse_k'],
                forecast_skin_rmse_k=np.sqrt(np.mean((actual[held,:3]-_observed(run)[held])**2,axis=0)).tolist())


def study(data):
    calibration = skin_study(data)
    if calibration['status']!='estimated':
        return calibration
    fit = calibration['calibration']
    scales = [fit['scales'][k] for k in NAMES]
    network = data['network']
    results = []
    for run in data['evaluation']:
        def solve(cut,net=network,capture=run,delay=0.):
            return observe(net,capture,scales,data['sensor_sd_k'],cut,data['forecast_s'],delay)
        cuts = data['cutoffs_s']
        # Validate the full capture first. Preserve earlier unsupported cutoffs as explicit gaps.
        last = solve(cuts[-1])
        windows = [solve(c) if c>=last['first_pressure_s'] else dict(cutoff_s=c,status='no_pressure')
                   for c in cuts[:-1]]+[last]
        probes = {}
        for name,indices in [('skin',slice(0,3)),('tread',slice(3,6)),('carcass',6),('rim',8)]:
            for factor in (.85,1.15):
                capacity = np.array(network['capacities_j_k'],float)
                capacity[indices] *= factor
                probes[f'{name}_capacity_x{factor}'] = solve(cuts[-1],dict(network,capacities_j_k=capacity))
        for factor in (.99,1.01):
            p = run['pressure']
            alt = dict(p,volume_over_reference=p['volume_over_reference']*factor)
            probes[f'volume_x{factor}'] = solve(cuts[-1],capture=dict(run,pressure=alt))
        for delay in (5.,30.):
            if any(delay<=t<=cuts[-1] and v is not None for t,v in zip(run['time_s'],run['pressure']['absolute_kpa'])):
                probes[f'first_after_{delay:g}s'] = solve(cuts[-1],delay=delay)
        results.append(dict(group=run['group'],windows=windows,probes=probes))
    return dict(status='estimated',calibration=fit,evaluation=results)


def demo():
    data,truth = skin_demo()
    run = data['evaluation'][0]
    gas = response(data['network'],dict(run,initial_k=run['initial_skin_k']+truth),[1.2,.85,1.4])[0][:,7]
    run['pressure'] = dict(reference_abs_kpa=270.,reference_gas_k=300.,volume_over_reference=1.,
                           sealed=True,constant_volume=True,noise_sd_kpa=.4,bias_sd_kpa=1.)
    rng = np.random.default_rng(16004)
    run['pressure']['absolute_kpa'] = (pressure_factor(run)*gas+.6+rng.normal(0,.4,len(gas))).tolist()
    return data,dict(hidden_initial_k=truth,bias_kpa=.6)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo',action='store_true')
    mode.add_argument('--input',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    data,truth = demo() if args.demo else (json.loads(args.input.read_text(encoding='utf8')),None)
    report = dict(version='thermal-t4-1',hidden_nodes=NODES[3:],synthetic=args.demo,inputs=data,result=study(data),
                  scope='Fixed gas mass and test volume. Conditional uncertainties. Probes are scenarios.')
    if args.demo:
        report['synthetic_truth'] = truth
    encoded = json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
