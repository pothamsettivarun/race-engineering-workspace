"""Brush V20. Smooth sliding direction changes with no combined-slip parameter fitting."""
import argparse
import json
from pathlib import Path

import numpy as np

from brush_residuals import summarize
from brush_sliding import CASES, compare_laws, predict as reference, sliding_force
from kit_tydex import read_archive


STARTS = {'smooth':0.,'late':.5,'lateral':.5}


def weight(fraction, start):
    """Maximum-work weight. The derivative vanishes at both transition endpoints."""
    s = np.asarray(fraction,float)
    if not 0<=start<1 or not np.isfinite(s).all() or np.any((s<0)|(s>1)):
        raise ValueError('Invalid sliding transition.')
    remaining = np.minimum(1.,(1-s)/(1-start))
    return remaining**2*(3-2*remaining)


def predict(anchor,k,angle,case):
    if case in CASES:
        return reference(anchor,k,angle,case)
    if case not in STARTS:
        raise ValueError('Unknown transition.')
    def transition(s):
        w = weight(s,STARTS[case])
        if case=='lateral':
            # Exploratory follow-up. Suppress rotation when longitudinal slip dominates.
            y = np.tan(np.deg2rad(angle))
            speed = np.hypot(k,y)
            share = np.divide(y,speed,out=np.zeros_like(speed),where=speed>0)**2
            w = w*share[:,None]
        return w
    return sliding_force(anchor,k,angle,'speed',transition)


def study(sweeps):
    cases = (*CASES,*STARTS)
    result = compare_laws(sweeps,cases,predict,'brush-v20-1')
    groups = {}
    # Preserve each fold so a single strong repeat cannot hide a reversal.
    for r in result['samples']:
        key = (r['run'],r['repeat'],r['region'])
        groups.setdefault(key,{}).setdefault(r['case'],[]).append(r)
    splits = []
    for (run,repeat,region),batch in groups.items():
        base = batch['speed']
        errors = {case:summarize(batch[case])['vector_rms_over_load'] for case in cases}
        if region=='saturated':
            for case in STARTS:
                if [r['force_n'] for r in batch[case]]!=[r['force_n'] for r in base]:
                    raise ArithmeticError('Full sliding must reproduce the speed law.')
        splits.append(dict(run=run,repeat=repeat,region=region,angle=base[0]['angle'],
                           load_n=base[0]['load_n'],direction=base[0]['direction'],rows=len(base),
                           vector_rms_over_load=errors))
    return dict(result,transition_starts=STARTS,exploratory=['lateral'],fold_regions=splits)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    report = study(read_archive(args.archive))
    encoded = json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
