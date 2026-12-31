"""T3. Estimate hidden initial temperatures and forecast an untouched cooling interval."""
import argparse
import json
from pathlib import Path

import numpy as np

from tire_cooling import NAMES, _observed, check_captures, demo as t2_demo, fit, response
from tire_heat import NODES, _array


def estimate(network, run, scales, sensor_sd_k, cutoff_s, forecast_s):
    """Linear Gaussian inverse problem with independent priors on six hidden nodes."""
    if 'initial_k' in run or run.get('unpowered') is not True:
        raise ValueError('Use an unpowered capture without hidden ground truth.')
    prior = _array(run['hidden_mean_k'],6)
    width = _array(run['hidden_sd_k'],6)
    skin = _array(run['initial_skin_k'],3)
    sigma,cut,start = _array([sensor_sd_k,cutoff_s,forecast_s],3)
    if min(width.min(),sigma)<=0 or not 0 < cut < start:
        raise ValueError('Use positive uncertainties and end observation before the forecast.')
    initial = np.r_[skin,prior]
    def simulate(x):
        return response(network,dict(run,initial_k=x),scales)[0][:,:3]
    base = simulate(initial)
    obs = _observed(run)
    times = np.asarray(run['time_s'],float)
    use = times<=cut
    held = times>=start
    if use.sum()<2 or not held.any():
        raise ValueError('Need at least two initial readings and separate forecast samples.')

    # Affine dynamics make a unit perturbation an exact sensitivity, not a local approximation.
    jac = np.stack([simulate(initial+step)-base for step in np.eye(9)[3:]],axis=-1)
    design = jac[use].reshape(-1,6)*width/sigma
    target = (obs[use]-base[use]).ravel()/sigma
    u,s,vh = np.linalg.svd(design,full_matrices=False)
    gain = s/(1+s*s)
    mean = prior+width*(vh.T@(gain*(u.T@target)))
    if np.any(mean<=0) or not np.isfinite(mean).all():
        raise ValueError('Inferred temperatures outside the physical domain.')
    root = width[:,None]*vh.T/np.sqrt(1+s*s)
    covariance = root@root.T
    prediction = base[held]+jac[held]@(mean-prior)
    pred_sd = np.sqrt(np.sum((jac[held]@root)**2,axis=-1)+sigma**2)
    def error(values):
        return np.sqrt(np.mean((values-obs[held])**2,axis=0)).tolist()
    return dict(cutoff_s=float(cut),used=int(use.sum()),forecast_samples=int(held.sum()),
                sensitivity_singular=s.tolist(),hidden_initial_k=mean.tolist(),
                hidden_sd_k=np.sqrt(np.diag(covariance)).tolist(),covariance_k2=covariance.tolist(),
                prior_rmse_k=error(base[held]),forecast_rmse_k=error(prediction),
                forecast_time_s=times[held].tolist(),forecast_skin_k=prediction.tolist(),
                predictive_sd_k=pred_sd.tolist())


def study(data):
    train,test = check_captures(data)
    cuts = np.asarray(data['cutoffs_s'],float)
    if cuts.ndim!=1 or not cuts.size or np.any(np.diff(cuts)<=0):
        raise ValueError('Use an increasing list of observation cutoff times.')
    network = data['network']
    calibration = fit(network,train)
    if calibration['status']!='fitted':
        return calibration
    scales = [calibration['scales'][k] for k in NAMES]
    rows = []
    for run in test:
        windows = [estimate(network,run,scales,data['sensor_sd_k'],t,data['forecast_s']) for t in cuts]
        rows.append(dict(group=run['group'],windows=windows))
    return dict(status='estimated',calibration=calibration,evaluation=rows)


def demo():
    data = t2_demo()
    run = data['evaluation'][0]
    truth = run.pop('initial_k')
    run.update(initial_skin_k=truth[:3],hidden_mean_k=[330.]*6,hidden_sd_k=[15.]*6)
    data.update(cutoffs_s=[5,30,120,300],forecast_s=360,sensor_sd_k=.15)
    return data,truth[3:]


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo',action='store_true')
    mode.add_argument('--input',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    data,truth = demo() if args.demo else (json.loads(args.input.read_text(encoding='utf8')),None)
    result = study(data)
    report = dict(version='thermal-t3-1',synthetic=args.demo,hidden_nodes=NODES[3:],inputs=data,result=result,
                  scope='Conditional on fixed capacities, fitted scales, boundaries, skin start and independent noise.')
    if args.demo:
        report['synthetic_hidden_truth_k'] = truth
    encoded = json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
    print(result['status'])
