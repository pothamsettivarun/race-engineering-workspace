"""T7. Stress frozen T6 bands under independent capacity and pressure dependence shifts."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from pathlib import Path

import numpy as np

from thermal_dependencies import TARGETS, calibrate, evaluate, trial


BOUND = .8
CORNERS = tuple(product((-BOUND,BOUND), repeat=2))
GRID = tuple(product((-BOUND,0.,BOUND), repeat=2))


def freeze(groups):
    """One simultaneous choice of multipliers, with a separate bound per target and mode."""
    if set(groups)!=set(CORNERS) or len({len(v) for v in groups.values()})!=1:
        raise ValueError('Need equal calibration batches from all four corners.')
    fits = {pair:calibrate(rows) for pair,rows in groups.items()}
    matched = fits[BOUND,BOUND]
    limits = {mode:{k:max(f['multipliers'][mode][k] for f in fits.values()) for k in TARGETS}
              for mode in matched['multipliers']}
    return dict(matched=matched,robust=dict(rank=matched['rank'],multipliers=limits))


def compare(rows, frozen):
    return {name:evaluate(rows,fit) for name,fit in frozen.items()}


def experiment(ncal, ntest, seed, workers):
    if ncal<9 or ntest<1 or workers<1:
        raise ValueError('Need at least nine calibration trials and positive test and worker counts.')
    streams = iter(np.random.SeedSequence(seed).spawn(len(CORNERS)+len(GRID)))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        def batch(pair,n):
            inputs = [(s,*pair) for s in next(streams).spawn(n)]
            return list(pool.map(trial,inputs))
        training = {pair:batch(pair,ncal) for pair in CORNERS}
        frozen = freeze(training)
        calibration = [dict(rho=list(pair),fit=calibrate(rows),trials=rows)
                       for pair,rows in training.items()]
        evaluation = []
        for pair in GRID:
            rows = batch(pair,ntest)
            evaluation.append(dict(rho=list(pair),summary=compare(rows,frozen),trials=rows))
    return dict(version='thermal-t7-1',synthetic=True,seed=seed,coverage_target=.9,
                axes=['skin_tread','volume_reference_pressure'],calibration=calibration,
                frozen=frozen,evaluation=evaluation,
                scope='Separate marginal targets within a synthetic mixture family. No joint guarantee.')


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--calibration',type=int,default=192)
    cli.add_argument('--evaluation',type=int,default=128)
    cli.add_argument('--seed',type=int,default=19007)
    cli.add_argument('--workers',type=int,default=1)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error('Choose a new output path.')
    result = experiment(args.calibration,args.evaluation,args.seed,args.workers)
    encoded = json.dumps(result,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
