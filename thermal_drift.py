"""T13. Paired cooling ramps, capacity shifts and drift-aware target inference."""
import argparse
import json
from pathlib import Path

import numpy as np

from brake_observer import LINK, NOISE, SWITCH, Observer, signals, trajectory
from thermal_adaptive import update
from thermal_multirun import FINE, OFF_GRID, STARTS, captures, weights
from thermal_coupling import NOMINAL, properties
from tire_cooling import NAMES, fit
from tire_pressure import demo, pressure_factor


def ramp(net,run,start,link,end,steps=20):
    """Piecewise midpoint conductance until SWITCH, carrying all ten states."""
    if type(steps)!=int or steps<1 or min(link,end)<=0 or not np.isfinite([link,end]).all():
        raise ValueError('Invalid ramp.')
    times = np.asarray(run['time_s'])
    if times.ndim!=1 or not np.isfinite(times).all() or times[0]<=0 or (np.diff(times)<=0).any():
        raise ValueError('Expected positive ordered timestamps.')
    state = start
    out = []
    for i in range(steps+1):
        left = SWITCH*i/steps
        right = SWITCH*(i+1)/steps if i<steps else max(times[-1],SWITCH)
        t = times[(times>left)&(times<=right)]
        if right<=left:
            continue
        period = dict(run,time_s=np.unique(np.r_[t,right])-left)
        g = link+(end-link)*min(1.,(i+.5)/steps)
        y = trajectory(net,period,[1.2,.85,1.4],state,link=g)
        out.extend(y[:len(t)])
        state = y[-1]
    return np.array(out)


def scenarios(net,run,start,row,noise):
    readings,link = captures(net,run,start,row,noise)
    network,capture,_ = properties(net,run,row)
    direction = np.sign(1-row[0])
    small = link+direction*.1*LINK
    state = np.r_[start,start[8]+STARTS[2]]
    frac = np.minimum(1.,np.asarray(run['time_s'])/SWITCH)
    def measure(y):
        return signals(y,pressure_factor(capture),0.)+noise[2]
    base = readings[4]
    drift = base.copy()
    drift[:,:,4] += direction*1.5*frac
    changed,_,_ = properties(net,run,(row[0],row[1],row[2]*1.1,row[3]))
    return readings[:2],dict(
        stable=(base,link),
        step=(measure(trajectory(network,capture,[1.2,.85,1.4],state,link=small)),small),
        ramp=(measure(ramp(network,capture,state,link,small)),small),
        drift=(drift,link),
        capacity=(measure(trajectory(changed,capture,[1.2,.85,1.4],state,link=link)),link))


def infer(model,inputs):
    ok = model.admissible(inputs)
    evidence = np.full(len(ok),-np.inf)
    p = np.zeros((len(ok),len(model.forward['unchanged'][0])))
    if ok.any():
        _,forecasts,evidence[ok] = model.estimate(inputs[ok],evidence=True)
        p[ok] = forecasts['unchanged']
    return evidence,p


def marginal(logs,forecast):
    """Integrate equal prior drift hypotheses separately within each physical model."""
    z = np.logaddexp.reduce(logs,axis=0)
    w = np.exp(logs-np.where(np.isfinite(z),z,0.))
    return z-np.log(len(logs)),(w[...,None]*forecast).sum(axis=0)


def experiment(seed=23011,repeats=32,*,calibration=None):
    if type(repeats)!=int or repeats<1:
        raise ValueError('Expected positive replicate count.')
    data,known = demo()
    net,run = data['network'],data['evaluation'][0]
    fitted = fit(net,data['training'])
    scales = [fitted['scales'][k] for k in NAMES]
    times = np.asarray(run['time_s'])
    early = times<=SWITCH
    start = np.r_[run['initial_skin_k'],known['hidden_initial_k']]
    rng = np.random.default_rng(seed)
    batches = []
    for row in (NOMINAL,*OFF_GRID):
        noise = rng.normal(size=(3,repeats,len(times),6))*NOISE
        noise[:,:,:,3] += rng.normal(size=(3,repeats,1))
        if row!=NOMINAL:
            batches.append(scenarios(net,run,start,row,noise))
    training = np.concatenate([h for h,_ in batches],axis=1)[:,:,early,:]
    result = {}
    for mode in ('latent','both'):
        bank,history = [],[]
        for row in FINE:
            n,c,g = properties(net,run,row)
            model = Observer(n,c,scales,mode,link=g)
            bank.append(model)
            history.append(infer(model,training.reshape(-1,*training.shape[2:]))[0].reshape(2,-1))
        history = np.stack(history,axis=1)
        result[mode] = {}
        for key in batches[0][1]:
            captures_,truth = zip(*(cases[key] for _,cases in batches))
            y = np.concatenate(captures_)
            true_link = np.repeat(truth,repeats)
            held = y[:,times>=360.,3]
            def score(logs,pressure,adaptive):
                if adaptive:
                    w,p = update(FINE,history,logs,.1)
                else:
                    w = weights([logs])
                link = LINK*(w.T@np.array(FINE)[:,0])
                pred = (w[...,None]*pressure).sum(axis=0)
                return dict(link_rmse=float(np.mean((link-true_link)**2)**.5),
                            pressure_rmse=float(np.mean((pred-held)**2)**.5),
                            above_half=int((p>.5).sum()) if adaptive else None)
            logs,forecasts = [],[]
            for drift in ([0.,-2.,2.] if mode=='both' else [0.]):
                inputs = y[:,early,:].copy()
                inputs[:,:,4] -= drift*times[early]/SWITCH
                ll,pred = zip(*(infer(m,inputs) for m in bank))
                logs.append(np.stack(ll))
                forecasts.append(np.stack(pred))
            out = dict(target=score(logs[0],forecasts[0],False),
                       adaptive=score(logs[0],forecasts[0],True))
            if mode=='both':
                out['drift_aware'] = score(*marginal(np.asarray(logs),np.asarray(forecasts)),True)
                if calibration is not None:
                    out.update(calibration(key,bank,y[:,early,:],times[early],score))
            result[mode][key] = out
    return dict(version='thermal-t13-1',synthetic=True,seed=seed,repeats=repeats,
                cases_per_group=len(batches)*repeats,observed_until_s=SWITCH,forecast_s=times[times>=360].tolist(),
                drift_candidates_k=[0,-2,2],results=result,
                scope='Endpoint conductance RMSE in W/K, held pressure RMSE in kPa. Synthetic only.')


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed',type=int,default=23011)
    cli.add_argument('--repeats',type=int,default=32)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(experiment(args.seed,args.repeats),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
