"""T9. Estimate initial brake-side heat from partial, synthetic cooling observations."""
import argparse
import json
from pathlib import Path

import numpy as np

from thermal_dependencies import scenarios
from thermal_mismatch import AIR, CAPACITY, LINK, SWITCH, propagate
from tire_cooling import NAMES, fit
from tire_pressure import demo, pressure_factor
from tire_uncertainty import scenario


# Skin L/M/R, pressure, rim and brake-side temperature. Sensor SDs are illustrative.
NOISE = np.array([.15,.15,.15,.4,.5,2.])
MODES = ('nine','latent','rim','brake','both')


def trajectory(network,run,scales,start,*,air_change=False,link=LINK):
    """The last state, if present, is an absolute brake-side temperature."""
    capture = dict(run,initial_k=start[:9])
    if len(start) not in (9,10):
        raise ValueError('Expected nine or ten thermal states.')
    reservoir = None if len(start)==9 else (CAPACITY,start[9],link,AIR)
    return propagate(network,capture,scales,reservoir,.75 if air_change else 1.)[0]


def signals(y, factor, bias):
    return np.column_stack([y[:,:3],factor*y[:,7]+bias,y[:,8:]])


class Observer:
    """Exact affine response about the prior. Factorize once for each sensor layout."""
    def __init__(self,network,run,scales,mode,cutoff=SWITCH,forecast=360.,*,link=LINK):
        if mode not in MODES or not 0<cutoff<=SWITCH<forecast or run.get('unpowered') is not True:
            raise ValueError('Check sensor mode and cooling window.')
        times = np.asarray(run['time_s'])
        use,held = times<=cutoff,times>=forecast
        if use.sum()<2 or not held.any():
            raise ValueError('Need separate observations and future samples.')
        self.mode = mode
        self.columns = [0,1,2,3]+([4] if mode in ('rim','both') else [])+([5] if mode in ('brake','both') else [])
        self.prior = np.r_[run['hidden_mean_k'],[] if mode=='nine' else [360.],0.]
        widths = np.r_[run['hidden_sd_k'],[] if mode=='nine' else [60.],run['pressure']['bias_sd_kpa']]
        if (len(widths)!=(7 if mode=='nine' else 8) or widths.shape!=self.prior.shape
                or np.any(widths<=0) or not np.isfinite(widths).all()
                or not np.isfinite(self.prior).all() or min(self.prior[:-1])<=0):
            raise ValueError('Invalid initial state or prior widths.')
        factor = pressure_factor(run)
        def curve(x,change):
            y = trajectory(network,run,scales,np.r_[run['initial_skin_k'],x[:-1]],air_change=change,link=link)
            return signals(y,factor,x[-1])
        def linear(change):
            base = curve(self.prior,change)
            jac = np.stack([curve(self.prior+d,change)-base for d in np.eye(len(widths))],axis=-1)
            return base,jac
        base,jac = linear(False)
        self.center = base[use][:,self.columns]
        self.sigma = NOISE[self.columns]
        h = jac[use][:,self.columns,:]*widths/self.sigma[:,None]
        h = h.reshape(-1,len(widths))
        u,s,vh = np.linalg.svd(h,full_matrices=False)
        self.design = h
        self.widths = widths
        self.logdet = np.log1p(s*s).sum()
        self.gain = widths[:,None]*(vh.T*(s/(1+s*s)))@u.T
        root = widths[:,None]*vh.T/np.sqrt(1+s*s)
        self.sd = np.linalg.norm(root,axis=1)
        self.forward = {}
        for name,(b,j) in [('unchanged',(base,jac)),('scheduled',linear(True))]:
            self.forward[name] = (b[held,3],j[held,3])

    def _update(self,observations):
        y = np.asarray(observations,float)
        if y.ndim!=3 or y.shape[1]!=len(self.center) or y.shape[2]<=max(self.columns) or not len(y):
            raise ValueError('Pass only the complete observation window.')
        residual = (y[:,:,self.columns]-self.center)/self.sigma
        if not np.isfinite(residual).all():
            raise ValueError('Missing selected sensor data.')
        delta = residual.reshape(len(y),-1)@self.gain.T
        initial = self.prior+delta
        return initial,delta,residual

    def admissible(self,observations):
        """Check temperature support separately for each independent observation."""
        initial,_,_ = self._update(observations)
        if not np.isfinite(initial).all():
            raise ValueError('Nonfinite inferred state.')
        return (initial[:,:-1]>0).all(axis=1)

    def estimate(self,observations,*,evidence=False):
        initial,delta,residual = self._update(observations)
        if not np.isfinite(initial).all() or initial[:,:-1].min()<=0:
            raise ValueError('Unphysical inferred temperatures.')
        forecasts = {key:b+delta@j.T for key,(b,j) in self.forward.items()}
        if not evidence:
            return initial,forecasts
        # Marginal log density up to a constant shared by equal sensor layouts.
        # Evaluate the ridge objective directly to avoid subtracting large terms.
        z = delta/self.widths
        err = residual.reshape(len(initial),-1)-z@self.design.T
        return initial,forecasts,-.5*((err*err).sum(axis=1)+(z*z).sum(axis=1)+self.logdet)


def experiment(seed=21009,repeats=32):
    if repeats<1:
        raise ValueError('Need positive replicates.')
    data,known = demo()
    net,run = data['network'],data['evaluation'][0]
    fit_result = fit(net,data['training'])
    if fit_result['status']!='fitted':
        raise ValueError('T2 training failed.')
    scales = [fit_result['scales'][key] for key in NAMES]
    observers = {m:Observer(net,run,scales,m) for m in MODES}
    times = np.asarray(run['time_s'])
    early,held = times<=SWITCH,times>=360.
    rng = np.random.default_rng(seed)
    modes = {}
    for m,o in observers.items():
        modes[m] = dict(conditional_sd=o.sd.tolist(),sensors=o.columns)
    results = {}
    for population,rows in [('nominal',[None]),('varied',scenarios(0.))]:
        cases = {}
        for row in rows:
            network = scenario(net,row) if row else net
            factors = row['multipliers'] if row else {}
            factor = pressure_factor(run)*factors.get('reference_abs_kpa',1.)/factors.get('volume_over_reference',1.)
            noise = rng.normal(size=(repeats,len(times),6))*NOISE
            bias = rng.normal(size=repeats)
            for case,rise in [('absent',None),('warm',40.),('hot',100.),('reduced_link',100.),('combined',100.)]:
                start = np.r_[run['initial_skin_k'],known['hidden_initial_k']]
                if rise is not None:
                    start = np.r_[start,start[8]+rise]
                y = trajectory(network,run,[1.2,.85,1.4],start,air_change=case=='combined',
                               link=LINK/2 if case=='reduced_link' else LINK)
                clean = signals(y,factor,0.)
                samples = clean+noise[:,:,:clean.shape[1]]
                samples[:,:,3] += bias[:,None]
                for mode,model in observers.items():
                    if rise is None and mode in ('brake','both'):
                        continue
                    state,pred = model.estimate(samples[:,early])
                    errors = dict(gas_k=state[:,4]-start[7],rim_k=state[:,5]-start[8],
                                  bias_kpa=state[:,-1]-bias,pressure_kpa=pred['unchanged']-samples[:,held,3])
                    if case=='combined':
                        errors['scheduled_kpa'] = pred['scheduled']-samples[:,held,3]
                    if rise is not None and mode!='nine':
                        errors['brake_k'] = state[:,6]-start[9]
                    cases.setdefault(case,{}).setdefault(mode,[]).append(errors)
        def metrics(parts):
            def stat(key):
                e = np.concatenate([r[key] for r in parts])
                return dict(rmse=float(np.mean(e**2)**.5),mean=float(e.mean()))
            return {key:stat(key) for key in parts[0]}
        results[population] = dict(captures_per_case=repeats*len(rows),
                                   errors={c:{m:metrics(parts) for m,parts in v.items()} for c,v in cases.items()})
    return dict(version='thermal-t9-1',synthetic=True,seed=seed,repeats=repeats,scales=scales,modes=modes,
                noise_sd=NOISE.tolist(),forecast_time_s=times[held].tolist(),results=results,
                scope='Fixed T2 training and assumed properties. Scheduled airflow is a supplied future scenario.')


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed',type=int,default=21009)
    cli.add_argument('--repeats',type=int,default=32)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(experiment(args.seed,args.repeats),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
