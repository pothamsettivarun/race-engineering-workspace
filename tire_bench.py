"""Local-only KIT tire bench experiment. Supply an original, separately obtained archive."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from statistics import median

import numpy as np

from brush_load import Anchor, predict_load, transfer
from brush_tire import fit_brush, fit_tail, forces
from combined_slip import Axis, predict
from kit_tydex import DOI, LICENSE, SHA256, read_archive


def axis(s):
    if s.camber_deg != 0 or s.kind not in ('LONG', 'SIDE'):
        raise ValueError('Only nominal zero-camber pure sweeps may set a curve.')
    if s.kind == 'SIDE':
        x, force = np.tan(np.deg2rad(s.angle)), s.fy
    else:
        x, force = s.direction*s.slip, s.fx
    use = x >= 0
    order = np.argsort(x[use])
    return Axis(x[use][order], force[use][order])


def compare_repeat(fit, check):
    first, second = axis(fit), axis(check)
    prediction = first.sample(second.coordinate)
    valid = np.isfinite(prediction)
    error = prediction[valid]-second.force[valid]
    return dict(fit=fit.run, check=check.run, load_n=fit.load_n, kind=fit.kind, direction=fit.direction,
                used=int(valid.sum()), excluded=int((~valid).sum()),
                rmse_n=float(np.sqrt(np.mean(error**2))) if len(error) else None)


MODELS = ('independent', 'ellipse', 'smooth', 'brush', 'brush_direction', 'brush_decay', 'brush_v2')


def resolve_errors(prediction, observed, reference):
    """Resolve residuals along and across the same V1 prediction for every variant."""
    norm = np.linalg.norm(reference, axis=1)
    valid = norm > 0
    result = dict(used=int(valid.sum()), along_rmse_n=None, across_rmse_n=None)
    if valid.any():
        ux, uy = (reference[valid]/norm[valid, None]).T
        ex, ey = (prediction-observed)[valid].T
        result.update(along_rmse_n=float(np.sqrt(np.mean((ux*ex+uy*ey)**2))),
                      across_rmse_n=float(np.sqrt(np.mean((ux*ey-uy*ex)**2))))
    return result


def evaluate(x, y, test, *, other=None):
    if (test.kind != 'COMB' or x.kind != 'LONG' or y.kind != 'SIDE' or test.camber_deg
            or x.load_n != test.load_n or y.load_n != test.load_n or test.direction != x.direction):
        raise ValueError('Mismatched test type, load, direction or camber.')
    # Omit the short opposite-direction portion before the zero crossing.
    mask = test.direction*test.slip >= 0
    if other is not None:
        # Hold both training repeats to identical test rows, using their input ranges only.
        other_x, other_y = map(axis, other)
        mask &= ((abs(test.slip) <= other_x.coordinate[-1])
                 & (np.tan(np.deg2rad(test.angle)) <= other_y.coordinate[-1]))
    longitudinal, lateral = axis(x), axis(y)
    valid, predictions = predict(longitudinal, lateral, abs(test.slip[mask]), test.angle[mask])
    brush = fit_brush(longitudinal, lateral, x.direction)
    slip, angle = test.slip[mask][valid], test.angle[mask][valid]
    response = forces(brush, slip, angle)
    predictions['brush'] = response['force_n']
    diagnostics = dict(parameters=asdict(brush), **{k: v.tolist() for k, v in response.items()})
    tails = fit_tail(longitudinal, x.direction), fit_tail(lateral, -1)
    predictions['brush_direction'] = forces(brush, slip, angle, slip_direction=True)['force_n']
    predictions['brush_decay'] = forces(brush, slip, angle, tails=tails)['force_n']
    v2 = forces(brush, slip, angle, slip_direction=True, tails=tails)
    predictions['brush_v2'] = v2['force_n']
    v2_diagnostics = dict(longitudinal=asdict(tails[0]), lateral=asdict(tails[1]),
                          **{k: v.tolist() for k, v in v2.items()})
    observed = np.column_stack((test.fx, test.fy))[mask][valid]
    errors = {}
    if len(observed):
        for name, prediction in predictions.items():
            mse = np.mean((prediction-observed)**2, axis=0)
            errors[name] = dict(fx_rmse_n=float(np.sqrt(mse[0])), fy_rmse_n=float(np.sqrt(mse[1])),
                                vector_rmse_over_load=float(np.sqrt(mse.sum())/test.load_n))
    residuals = {name: resolve_errors(predictions[name], observed, predictions['brush'])
                 for name in MODELS if name.startswith('brush')}
    opposite = int((test.direction*test.slip < 0).sum())
    return dict(run=test.run, fit=[x.run, y.run], load_n=test.load_n, nominal_angle_deg=test.angle_deg,
                direction='braking' if test.direction < 0 else 'traction', used=len(observed),
                opposite=opposite, outside_support=len(mask)-opposite-len(observed),
                source_rows=np.flatnonzero(mask)[valid].tolist(), errors=errors, brush=diagnostics,
                brush_v2=v2_diagnostics, residuals=residuals)


def summarize(rows):
    scored = [r for r in rows if r['errors']]
    result = {}
    for name in MODELS:
        values = [r['errors'][name]['vector_rmse_over_load'] for r in scored]
        result[name] = dict(median=median(values) if values else None,
                            beats_independent=sum(v < r['errors']['independent']['vector_rmse_over_load']
                                                  for v, r in zip(values, scored)))
    return dict(scored_sweeps=len(scored), used=sum(r['used'] for r in rows),
                outside_support=sum(r['outside_support'] for r in rows),
                opposite=sum(r['opposite'] for r in rows), vector_rmse_over_load=result)


def load_scores(rows):
    scored = [r for r in rows if r['errors']]
    return dict(sweeps=len(scored), used=sum(r['used'] for r in rows),
                excluded=sum(r['excluded'] for r in rows),
                median_rmse_over_load={name: median(r['errors'][name]['rmse_over_load'] for r in scored)
                                       for name in scored[0]['errors']} if scored else {})


def _score_transfer(test, models, anchor, limit):
    # Use commanded pure axes and score only the corresponding force component.
    k = np.zeros_like(test.slip) if test.kind == 'SIDE' else test.slip
    a = np.zeros_like(test.angle) if test.kind == 'LONG' else test.angle
    tangent = np.tan(np.deg2rad(a))
    mask = (test.direction*k >= 0) & (abs(k) <= limit[0]) & (tangent >= 0) & (tangent <= limit[1])
    predictions = predict_load(models, anchor, k[mask], a[mask])
    columns = {'SIDE': [1], 'LONG': [0], 'COMB': [0, 1]}[test.kind]
    observed = np.column_stack((test.fx, test.fy))[mask][:, columns]
    errors = {}
    if len(observed):
        for name, f in predictions.items():
            mse = np.mean((f[:, columns]-observed)**2, axis=0)
            errors[name] = dict(rmse_over_load=float(np.sqrt(mse.sum())/test.load_n),
                                component_rmse_n=np.sqrt(mse).tolist())
    return dict(run=test.run, kind=test.kind, direction=test.direction, angle_deg=test.angle_deg,
                used=len(observed), excluded=len(mask)-len(observed), source_rows=np.flatnonzero(mask).tolist(),
                components=[('Fx', 'Fy')[i] for i in columns], errors=errors,
                force_n={name: f.tolist() for name, f in predictions.items()})


def cross_load(groups, sweeps):
    """Leave each load out entirely. Never consult a held-out force for fitting or support."""
    loads = sorted({load for load, _ in groups})
    if len(loads) < 3:
        return []
    if len(loads) != 3 or any((load, d) not in groups for load in loads for d in (-1, 0, 1)):
        raise ValueError('This study requires three complete loads.')
    results = []
    for target in loads:
        training = [load for load in loads if load != target]
        tests = [s for s in sweeps if s.load_n == target and not s.camber_deg]
        folds = []
        for i in (0, 1):
            fits, rows = {}, []
            for d in (-1, 1):
                branches = [(groups[load, d][j], groups[load, 0][j])
                            for j in (0, 1) for load in training]
                curves = [(axis(x), axis(y)) for x, y in branches]
                limit = [float(min(pair[k].coordinate[-1] for pair in curves)) for k in (0, 1)]
                anchors = [Anchor.fit(load, d, *pair)
                           for load, pair in zip(training, curves[2*i:2*i+2])]
                cases, near, powers = transfer(*anchors, target, extrapolate=True)
                fits[str(d)] = dict(runs=[[x.run, y.run] for x, y in branches[2*i:2*i+2]],
                                    anchors=[asdict(obj) for obj in anchors], nearest_n=near.load_n,
                                    exponents=powers, slip_limit=limit[0], tangent_limit=limit[1],
                                    models={name: asdict(model) for name, model in cases.items()})
                # At zero kappa the choice of longitudinal branch cancels. Score SIDE once.
                rows.extend(_score_transfer(s, cases, near, limit) for s in tests
                            if s.direction == d or (s.kind == 'SIDE' and d == -1))
            rows.sort(key=lambda row: row['run'])
            folds.append(dict(fits=fits, rows=rows,
                              combined=load_scores([r for r in rows if r['kind'] == 'COMB']),
                              pure=load_scores([r for r in rows if r['kind'] != 'COMB'])))
        results.append(dict(target_n=target, training_n=training, folds=folds,
                            mode='interpolation' if target == loads[1] else 'extrapolation'))
    return results


def report(sweeps):
    groups = {}
    for s in sorted(sweeps, key=lambda r: r.run):
        if s.kind in ('LONG', 'SIDE') and s.camber_deg == 0:
            groups.setdefault((s.load_n, s.direction), []).append(s)
    if not groups or any(len(group) != 2 for group in groups.values()):
        raise ValueError('Expected paired pure sweeps for each condition.')
    tests = [s for s in sweeps if s.kind == 'COMB']
    folds = []
    for i in (0, 1):
        repeats = [compare_repeat(group[i], group[1-i]) for group in groups.values()]
        rows = []
        for test in tests:
            xs, ys = groups[test.load_n, test.direction], groups[test.load_n, 0]
            rows.append(evaluate(xs[i], ys[i], test, other=(xs[1-i], ys[1-i])))
        by_load = {str(load): summarize([row for row in rows if row['load_n'] == load])
                   for load in sorted({row['load_n'] for row in rows})}
        folds.append(dict(repeats=repeats, combined=rows, summary=summarize(rows), by_load=by_load))
    return dict(version='kit-h-4', source=DOI, sha256=SHA256, license=LICENSE,
                attribution='Philipp Bühler (2025), Karlsruhe Institute of Technology, dry asphalt tire tests.',
                scope='Derived local research metrics. Static summer tire curves only. No iRacing calibration.',
                exclusions=dict(camber_runs=[s.run for s in sweeps if s.camber_deg],
                                missing_combined_loads_n=sorted({s.load_n for s in sweeps}-{s.load_n for s in tests})),
                folds=folds, cross_load=cross_load(groups, sweeps))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error('Choose a new output path.')
    result = report(read_archive(args.archive))
    payload = json.dumps(result, indent=2, allow_nan=False, sort_keys=True)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(payload+'\n')
    for i, fold in enumerate(result['folds'], 1):
        print('Pure repeat', i, fold['summary'])
    for trial in result['cross_load']:
        for i, fold in enumerate(trial['folds'], 1):
            print(trial['target_n'], trial['mode'], i, fold['pure'], fold['combined'])


if __name__ == '__main__':
    main()
