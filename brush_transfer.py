"""Brush V14. Freeze reversal error limits before checking unseen commands and static curves."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path

import numpy as np

from brush_coverage import trial
from brush_dynamic import Bank
from brush_identification import _predict, _unique
from brush_nonlinear import replay
from brush_sensor import schedule
from brush_uncertainty import _aligned
from identification_study import TRUTH
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from sensor_study import sensor_demo


def maneuvers():
    """Twelve samples on each trace, all commands held for a positive interval."""
    u = np.arange(12)/11
    pulse = np.sin(np.pi*u)
    def run(k, angle, speed, load):
        return dict(dt_s=np.full(12,.012), kappa=k, angle_deg=angle, speed_mps=speed, load_n=load)
    return dict(trail_brake=run(-.04*pulse*(1-u), 3*pulse*u, 32-12*u, 3100+800*pulse),
                slalom=run(.012*pulse, 2.6*np.sin(4*np.pi*u), 26+0*u, 3200+500*np.cos(4*np.pi*u)),
                corner_exit=run(.035*pulse*u, -2.8*pulse*(1-u), 16+14*u, 3000+900*u))


def _instrument(run, pair, epoch):
    rows = schedule(run, epoch, {'actual':pair})[-1]
    if len(rows) != len(run['dt_s']):
        raise ValueError('A held maneuver lacks full observation support.')
    return next(_aligned([run], [epoch], pair, [rows]))


def reference(bank, commands, pair, epoch):
    logged = _instrument(commands, pair, epoch)
    raw = replay(bank, TRUTH, logged, refinement=4)[0]['force_n']
    return logged['sensor'].observe(raw)[logged['sample_rows']]


def predict(bank, model, channels, evaluation, *, commands, epoch):
    values = dict(reversal=_predict(bank, model, evaluation)[0])
    for key, run in commands.items():
        try:
            held = _instrument(run, channels, epoch)
            values[key] = _predict(bank, model, held)[0]
        except ValueError as exc:
            return dict(blocked=key+': '+str(exc))
    return values


def limits(errors):
    """95% order statistic of per-trial peak errors, one threshold per axis."""
    rank = (95*(len(errors)+1)+99)//100
    if (errors.ndim != 3 or errors.shape[-1] != 2 or not errors.shape[1] or rank > len(errors)
            or not np.isfinite(errors).all()):
        raise ValueError('Need at least 19 complete finite two-axis calibration trials.')
    return np.sort(np.max(np.abs(errors),axis=1),axis=0)[rank-1], rank


def metrics(predictions, truth, threshold):
    if (predictions.ndim != 3 or predictions.shape[1:] != truth.shape or truth.shape[-1] != 2
            or len(predictions)<2 or not np.isfinite(predictions).all() or not np.isfinite(truth).all()):
        raise ValueError('Need aligned, finite prediction and reference arrays.')
    errors = predictions-truth
    bias = errors.mean(axis=0)
    rms = lambda x: np.sqrt(np.mean(x*x,axis=0)).tolist()
    return dict(rmse_n=rms(errors.reshape(-1,2)), systematic_rms_n=rms(bias),
                scatter_rms_n=rms((errors-bias).reshape(-1,2)), mean_residual_n=bias.tolist(),
                peak_coverage=(np.max(abs(errors),axis=1)<=threshold).mean(axis=0).tolist())


def study(banks, count, seed, workers):
    train, reversal, starts, sensors = sensor_demo(banks[0],0.)
    pair, epoch = sensors['drifting'], starts[-1]
    cmd = maneuvers()
    _unique([*train,reversal,*cmd.values()])
    blind = {k:v for k,v in reversal.items() if k not in ('fx_n','fy_n')}
    rows = [schedule(r,t,{'true':pair})[-1].tolist() for r,t in zip([*train,blind], starts)]
    context = (banks[0], train, blind, starts, pair, rows)
    shared = (50.,3.)
    work = partial(trial, context=context, shared=shared)
    seeds = np.random.SeedSequence(seed).spawn(2*count)
    report = dict(seed=seed, shared_us_ppm=shared, attempted_per_batch=count, axes=['fx','fy'],
                  source=DOI, license=LICENSE, sha256=SHA256, version='brush-v14-1',
                  attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                  scope='Synthetic. Per-axis whole-trace coverage. Fit and reversal calibration on repeat 1 only.')
    def accepted(draws,label):
        rows = list(draws)
        good = [r for r in rows if 'blocked' not in r]
        report[label] = dict(accepted=len(good),blocked=dict(Counter(r['blocked'] for r in rows if 'blocked' in r)))
        print(label,report[label],flush=True)
        return good
    with ProcessPoolExecutor(max_workers=workers) as pool:
        calibration = accepted(pool.map(work,seeds[:count]),'calibration')
        if len(calibration)<19:
            return dict(report,status='insufficient_calibration')
        ref = reference(banks[0],blind,pair,epoch)
        threshold,rank = limits(np.array([r['force'] for r in calibration])-ref)
        report.update(rank=rank,limit_n=threshold.tolist())
        evaluate = partial(work,predict=partial(predict,commands=cmd,epoch=epoch))
        tests = accepted(pool.map(evaluate,seeds[count:]),'evaluation')
    if len(tests)<2:
        return dict(report,status='insufficient_evaluation')
    scores = {}
    for name, run in dict(reversal=blind, **cmd).items():
        estimates = np.array([r[name] for r in tests])
        first, second = [reference(bank,run,pair,epoch) for bank in banks]
        scores[name] = dict(matched=metrics(estimates,first,threshold),
                            alternative=metrics(estimates,second,threshold),
                            reference_delta_rms_n=np.sqrt(np.mean((first-second)**2,axis=0)).tolist())
    return dict(report,status='scored',scores=scores)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--workers',type=int,default=1)
    cli.add_argument('--trials',type=int,default=96)
    cli.add_argument('--seed',type=int,default=14001)
    cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args()
    if args.output.exists() or args.workers<1 or args.trials<19 or args.seed<0:
        cli.error('Supply a new filename, positive workers, nonnegative seed and at least 19 trials.')
    sweeps=read_archive(args.archive)
    result=study([Bank.from_sweeps(sweeps,i)[0] for i in (1,2)],args.trials,args.seed,args.workers)
    encoded=json.dumps(result,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')


if __name__=='__main__':
    main()
