"""Brush V15. Isolate static curve effects on the paired V14 reference traces."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

import numpy as np

from brush_dynamic import Bank
from brush_nonlinear import replay
from brush_transfer import _instrument, maneuvers
from identification_study import TRUTH
from kit_tydex import DOI, LICENSE, SHA256, read_archive
from sensor_study import sensor_demo

GROUPS = ('stiffness_x', 'peak_tail_x', 'lateral')


def hybrid(first, second, groups, branch=None):
    """Replace fitted parameter families, optionally at a single signed load anchor."""
    if not set(groups) <= set(GROUPS) or (branch is not None and 'lateral' in groups):
        raise ValueError('Lateral fits must be shared by both directions.')
    keys = lambda bank: [(p.load_n,p.direction) for pair in bank.pairs for p in pair]
    if keys(first) != keys(second) or (branch is not None and branch not in keys(first)):
        raise ValueError('Expected matching load and direction anchors.')

    def swap(a,b):
        if branch is not None and branch != (a.load_n,a.direction):
            return a
        x = b if 'stiffness_x' in groups else a
        peak = b if 'peak_tail_x' in groups else a
        y = b if 'lateral' in groups else a
        brush = replace(y.brush, stiffness_x_n=x.brush.stiffness_x_n, peak_x_n=peak.brush.peak_x_n)
        return replace(y,brush=brush,longitudinal=peak.longitudinal)
    return Bank(tuple(tuple(swap(a,b) for a,b in zip(p,q)) for p,q in zip(first.pairs,second.pairs)))


def decompose(values):
    """Average marginal signed force increments over all six family orders."""
    terms = {}
    for i,key in enumerate(GROUPS):
        bit = 1 << i
        terms[key] = sum((values[m|bit]-values[m]) * (1/6 if m in (1,2,4) else 1/3)
                         for m in range(8) if not m & bit)
    return terms


def _rms(delta):
    return np.sqrt(np.mean(delta**2,axis=0)).tolist()


def diagnose(first, second, run, pair, epoch):
    logged = _instrument(run,pair,epoch)

    def trace(bank, data=logged, refinement=4):
        raw = replay(bank,TRUTH,data,refinement=refinement)[0]['force_n']
        return data['sensor'].observe(raw)[data['sample_rows']]

    values = [trace(hybrid(first,second,[k for i,k in enumerate(GROUPS) if mask & (1<<i)]))
              for mask in range(8)]
    parts = decompose(values)
    delta = values[-1]-values[0]
    if not np.allclose(sum(parts.values()),delta,rtol=1e-10,atol=1e-8):
        raise ArithmeticError('Signed effects did not reconstruct the reference change.')
    refined = trace(second,refinement=8)-trace(first,refinement=8)
    branches, fixed = [], []
    for anchors in first.pairs:
        load = anchors[0].load_n
        fixed_run = dict(run,load_n=np.full(len(run['dt_s']),load))
        data = _instrument(fixed_run,pair,epoch)
        fixed.append(dict(load_n=load,delta_rms_n=_rms(trace(second,data)-trace(first,data))))
        for a in anchors:
            key = (load,a.direction)
            one = trace(hybrid(first,second,['stiffness_x'],key))
            restored = trace(hybrid(second,first,['stiffness_x'],key))
            branches.append(dict(load_n=load,direction=a.direction,swap_only_rms_n=_rms(one-values[0]),
                                 remaining_after_restore_rms_n=_rms(restored-values[0])))
    omitted = []
    for i in range(1,len(first.pairs)-1):
        a,b = [trace(Bank(bank.pairs[:i]+bank.pairs[i+1:])) for bank in (first,second)]
        omitted.append(dict(load_n=first.pairs[i][0].load_n,delta_rms_n=_rms(b-a),
                            shift_first_rms_n=_rms(a-values[0]),shift_second_rms_n=_rms(b-values[-1])))
    return dict(omitted_anchor_controls=omitted,delta_n=delta.tolist(),delta_rms_n=_rms(delta),grid_change_rms_n=_rms(refined-delta),
                contributions_n={k:v.tolist() for k,v in parts.items()},
                contribution_rms_n={k:_rms(v) for k,v in parts.items()},
                stiffness_probes=branches,fixed_load_controls=fixed)


def study(sweeps):
    (first,ids1),(second,ids2) = [Bank.from_sweeps(sweeps,i) for i in (1,2)]
    _,reversal,starts,sensors = sensor_demo(first,0.)
    runs = dict(reversal={k:v for k,v in reversal.items() if k not in ('fx_n','fy_n')},**maneuvers())
    # Preserve the load, angle and speed history while suppressing direction changes.
    for sign,label in [(-1,'braking_only'),(1,'traction_only')]:
        runs[label] = dict(runs['reversal'],kappa=sign*np.abs(reversal['kappa']))
    anchors = [dict(load_n=a.load_n,direction=a.direction,
                    stiffness_x_n=[a.brush.stiffness_x_n,b.brush.stiffness_x_n])
               for p,q in zip(first.pairs,second.pairs) for a,b in zip(p,q)]
    return dict(version='brush-v15-1',axes=['fx','fy'],source=DOI,license=LICENSE,sha256=SHA256,
                attribution='Philipp Buehler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                scope='Synthetic paired reference differences, repeat 2 minus 1. RMS terms are not additive.',
                runs=[ids1,ids2],anchors=anchors,
                scores={k:diagnose(first,second,r,sensors['drifting'],starts[-1]) for k,r in runs.items()})


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    result = study(read_archive(args.archive))
    encoded = json.dumps(result,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
