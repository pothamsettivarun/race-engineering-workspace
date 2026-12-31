"""Pool T8 paired captures using each split's own frozen T7 limits."""
import argparse
import json
from pathlib import Path

import numpy as np

from thermal_dependencies import TARGETS
from thermal_mismatch import AIR, CAPACITY, CASES, LINK, SWITCH
from thermal_robustness import GRID
from tire_uncertainty import demo


def pool(reports):
    if not reports or any(len({r[key] for r in reports})!=len(reports) for key in ('seed','t7_seed')):
        raise ValueError('Supply separate T8 draws and calibration splits.')
    data,_ = demo()
    time = [t for t in data['evaluation'][0]['time_s'] if t>=data['forecast_s']]
    size = None
    observations = []
    for r in reports:
        if (r['version']!='thermal-t8-1' or r['synthetic'] is not True or r['switch_s']!=SWITCH
                or r['reservoir']!=dict(capacity_j_k=CAPACITY,rim_w_k=LINK,air_w_k=AIR)
                or {k:tuple(v) for k,v in r['cases'].items()}!=CASES
                or tuple(tuple(g['rho']) for g in r['evaluation'])!=GRID):
            raise ValueError('Mismatched T8 protocol or grid.')
        for group in r['evaluation']:
            if size is None:
                size = len(group['pairs'])
            if not size or len(group['pairs'])!=size:
                raise ValueError('Need balanced nonempty evaluation groups.')
            for row in group['pairs']:
                if set(row)!=set(CASES) or len({v['actual'] for v in row.values()})!=1:
                    raise ValueError('Missing case or unpaired capture.')
                observations.append((row,r['frozen']['multipliers']))

    def result(mode):
        table = {}
        hits = {}
        for case in CASES:
            table[case] = {}
            for target in TARGETS:
                values = np.array([(row[case][mode][target]['score'],row[case][mode][target]['mean_sd'],
                                    limit[mode][target]) for row,limit in observations])
                if not np.isfinite(values).all() or values.min()<0 or values[:,1].min()<=0:
                    raise ValueError('Invalid T8 scores, scales or multipliers.')
                score,sd,q = values.T
                covered = score<=q
                if target=='pressure_trace_kpa':
                    hits[case] = covered
                table[case][target] = dict(covered=int(covered.sum()),coverage=float(covered.mean()),
                                           mean_half_width=float(np.mean(sd*q)))
        for case in CASES:
            errors = np.asarray([row[case][mode]['pressure_error_kpa'] for row,_ in observations])
            if errors.shape!=(len(observations),len(time)) or not np.isfinite(errors).all():
                raise ValueError('Need all signed errors on the forecast grid.')
            table[case]['diagnostics'] = dict(
                lost=int((hits['control'] & ~hits[case]).sum()),gained=int((~hits['control'] & hits[case]).sum()),
                pressure_rmse_kpa=float(np.mean(errors**2)**.5),mean_error_kpa=errors.mean(axis=0).tolist())
        return table

    return dict(version='thermal-t8-summary-1',synthetic=True,forecast_time_s=time,
                seeds=[[r['seed'],r['t7_seed']] for r in reports],pairs=len(observations),
                results={mode:result(mode) for mode in ('independent','dependent')})


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('reports',type=Path,nargs='+')
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    result = pool([json.loads(p.read_text(encoding='utf8')) for p in args.reports])
    encoded = json.dumps(result,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
