"""T14. Stress-test independent rim reference calibration and failed transfer."""
import argparse
import json
from pathlib import Path

import numpy as np

from thermal_drift import experiment as baseline, infer, marginal, OFF_GRID, SWITCH


SIGMA = .5
PAIRS = 8


def reference(change,errors):
    """Independent before/after readings against an isothermal reference."""
    if errors.shape!=(len(change),PAIRS,2) or not np.isfinite(errors).all() or not np.isfinite(change).all():
        raise ValueError('Require finite paired reference errors per trial.')
    return change+(errors[:,:,1]-errors[:,:,0]).mean(axis=1)


def corrections(measured):
    # Three equal masses with the same mean and variance as the reference error.
    sigma = SIGMA*(2/PAIRS)**.5
    return measured[None,:]+np.array([0.,-1.,1.])[:,None]*sigma*1.5**.5


def experiment(seed=23011,repeats=32):
    if type(repeats)!=int or repeats<1:
        raise ValueError('Require positive replicates.')
    sign = np.repeat([np.sign(1-row[0]) for row in OFF_GRID],repeats)
    rng = np.random.default_rng([seed,14])
    errors = rng.normal(0,SIGMA,(len(sign),PAIRS,2))
    def calibrate(case,bank,readings,times,score):
        def apply(rig):
            ll,forecasts = [],[]
            for change in corrections(reference(rig,errors)):
                inputs = readings.copy()
                inputs[:,:,4] -= change[:,None]*times/SWITCH
                logs,pred = zip(*(infer(m,inputs) for m in bank))
                ll.append(np.stack(logs))
                forecasts.append(np.stack(pred))
            return dict(point=score(ll[0],forecasts[0],True),
                        constrained=score(*marginal(np.asarray(ll),np.asarray(forecasts)),True))
        # The simulated reference shares only a known test condition with the run.
        # No run observations or held-out temperatures enter the reference.
        drift = 1.5*sign if case=='drift' else np.zeros_like(sign)
        result = apply(drift)
        if case in ('stable','drift'):
            result['stale'] = apply(1.5*sign-drift)['constrained']
        return result
    result = baseline(seed,repeats,calibration=calibrate)
    result.update(version='thermal-t14-1',pairs=PAIRS,reference_sd_k=SIGMA,
                  slope_sd_k=SIGMA*(2/PAIRS)**.5,
                  transfer='Synthetic independent paired calibration. Stale swaps stable and drift rig settings.')
    return result


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed',type=int,default=23011)
    cli.add_argument('--repeats',type=int,default=32)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(json.dumps(experiment(args.seed,args.repeats),allow_nan=False,indent=2)+'\n')
