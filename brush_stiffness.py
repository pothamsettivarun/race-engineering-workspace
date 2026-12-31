"""Brush V16. Low-slip sensitivity and two-way repeat checks on pure longitudinal sweeps."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

import numpy as np

from brush_dynamic import Bank
from brush_transfer import maneuvers, reference
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from sensor_study import sensor_demo
from tire_bench import axis

# Windows refer to recorded magnitudes so shifting the origin never changes the sample set.
CASES = dict(original=(.02,False,0.), narrow=(.012,False,0.), wide=(.03,False,0.),
             force_zero=(.02,True,0.), earlier_origin=(.02,False,-.001), later_origin=(.02,False,.001))


def fit(curve, direction, window=.02, zero=False, origin=0.):
    """Raw-force offset is signed. Origin is in the positive branch coordinate."""
    if direction not in (-1,1) or not np.isfinite([window,origin]).all() or not 0<window<=.03:
        raise ValueError('Invalid branch or low-slip window.')
    offset = float(curve.force[0]) if zero else 0.
    force = direction*(curve.force-offset)
    peak = float(force.max())
    take = (curve.coordinate>0)&(curve.coordinate<=window)
    x = curve.coordinate[take]-origin
    y = force[take]
    if (len(x)<2 or min(x)<=0 or max(x)>=1 or min(y)<=0 or max(y)>=peak):
        raise ValueError('Need at least two positive, unsaturated, same-branch samples.')
    sigma = x/(1+direction*x)
    demand = 3*peak*(1-np.cbrt(1-y/peak))
    slope = lambda s,d: float((s@d)/(s@s))
    full = slope(sigma,demand)
    drops = []
    for i,k in enumerate(curve.coordinate[take]):
        mask = np.arange(len(x))!=i
        drops.append(dict(recorded_slip=float(k),leverage=float(sigma[i]**2/(sigma@sigma)),
                          remaining_stiffness_n=slope(sigma[mask],demand[mask]) if len(x)>2 else None))
    return dict(stiffness_n=full,peak_n=peak,offset_n=offset,origin=origin,window=window,
                direction=direction,points=drops)


def check(model, other):
    """Evaluate in recorded coordinates without re-zeroing or refitting from the target."""
    use = (other.coordinate>0)&(other.coordinate<=.03)
    x = other.coordinate[use]-model['origin']
    sign = model['direction']
    if not len(x) or min(x)<=0 or max(x)>=1:
        raise ValueError('Unsupported repeat slip coordinates.')
    demand = model['stiffness_n']*x/(1+sign*x)
    peak = model['peak_n']
    predicted = model['offset_n']+sign*peak*(1-np.maximum(0,1-demand/(3*peak))**3)
    err = predicted-other.force[use]
    return dict(samples=len(x),rmse_n=float(np.sqrt(np.mean(err**2))),bias_n=float(err.mean()))


def study(sweeps):
    pure = sorted((s for s in sweeps if s.kind=='LONG' and not s.camber_deg),key=lambda s:s.run)
    banks = [Bank.from_sweeps(sweeps,i)[0] for i in (1,2)]
    _,_,starts,sensors = sensor_demo(banks[0],0.)
    rows = []
    for load,sign in sorted({(s.load_n,s.direction) for s in pure}):
        pair = [s for s in pure if (s.load_n,s.direction)==(load,sign)]
        if len(pair)!=2 or pair[0].run==pair[1].run:
            raise ValueError('Need distinct repeat runs at every signed anchor.')
        curves = [axis(s) for s in pair]
        cases = {}
        for label,settings in CASES.items():
            models = [fit(c,sign,*settings) for c in curves]
            scores = [check(m,c) for m,c in zip(models,curves[::-1])]
            cases[label] = dict(fits=models,opposite_repeat=scores,
                                stiffness_gap_n=models[1]['stiffness_n']-models[0]['stiffness_n'])
        rows.append(dict(load_n=load,direction=sign,runs=[s.run for s in pair],cases=cases))

    # Replay the V15 corner exit while changing only the 4 kN traction slope in each bank.
    target = next(row for row in rows if row['load_n']==4000 and row['direction']==1)
    def substitute(bank,model):
        def swap(a):
            if a.load_n!=4000 or a.direction!=1:
                return a
            return replace(a,brush=replace(a.brush,stiffness_x_n=model['stiffness_n']))
        return Bank(tuple(tuple(swap(a) for a in pair) for pair in bank.pairs))
    for case in target['cases'].values():
        a,b = [reference(substitute(bank,m),maneuvers()['corner_exit'],sensors['drifting'],starts[-1])
               for bank,m in zip(banks,case['fits'])]
        case['corner_exit_fx_gap_rms_n'] = float(np.sqrt(np.mean((a[:,0]-b[:,0])**2)))
    def scores(label):
        return np.array([x['rmse_n']/row['load_n'] for row in rows for x in row['cases'][label]['opposite_repeat']])
    original = scores('original')
    summary = {label:dict(mean_rmse_over_load=float(scores(label).mean()),
                          improved=int((scores(label)<original).sum()),checks=len(original)) for label in CASES}
    return dict(version='brush-v16-1',summary=summary,source=DOI,license=LICENSE,sha256=SHA256,
                attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                scope='Exploratory static repeat checks and synthetic corner exit. No model selection.',rows=rows)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    encoded = json.dumps(study(read_archive(args.archive)),allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
