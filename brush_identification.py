"""Brush V7. Fit positive V6 parameters and diagnose local sensitivity in log space."""
from dataclasses import asdict, fields
import math

import numpy as np

from brush_dynamic import COLUMNS
from brush_nonlinear import Carcass, replay
from transient_study import FORCES, score


NAMES = tuple(f.name for f in fields(Carcass))
PROBE = .001
RANK_TOL = 1e-6


def _predict(bank, model, run, steps=None):
    locked = run.get('fit_steps')
    if steps is None and locked is not None:
        steps = locked
    trace, _ = replay(bank, model, run, refinement=2 if steps is None else 1, minimum_steps=steps)
    if locked is not None and not np.array_equal(trace['substeps'], locked):
        raise ValueError('Fixed fit grid is insufficient for a candidate.')
    # Timing studies can split intervals at observation instants. Integrate
    # the entire lead-in and score only those designated interval ends.
    force = trace['force_n']
    if 'sensor' in run:
        force = run['sensor'].observe(force)
    return force[run.get('sample_rows', slice(None))], trace['substeps']


def _observed(run):
    if not all(k in run for k in FORCES):
        raise ValueError('Training requires both measured force columns.')
    force = np.column_stack([run[k] for k in FORCES])
    if (force.shape != (len(run.get('sample_rows', run['dt_s'])), 2) or len(force) < 3
            or not np.isfinite(force).all() or not np.any(np.ptp(force, axis=0))):
        raise ValueError('Need at least three intervals with finite varying forces.')
    return force


def _jacobian(bank, model, run, steps, probe=PROBE):
    # Use the same finer RK grid on either side of the central difference.
    # A finite-difference column is d(Fx,Fy) / d(log parameter).
    values = np.array(list(asdict(model).values()), float)
    columns = []
    for delta in np.eye(len(values))*probe:
        sides = []
        for direction in (-1, 1):
            perturbed = Carcass(*(values*np.exp(direction*delta)))
            force, used = _predict(bank, perturbed, run, steps)
            if not np.array_equal(used, steps):
                raise ValueError('Inconsistent integrator grids in sensitivity probe.')
            sides.append(force)
        columns.append(((sides[1]-sides[0])/(2*probe)).ravel())
    return np.column_stack(columns)


def _diagnostics(jac):
    # Rows are scaled so the squared norm is the mean vector squared error.
    _, singular, vt = np.linalg.svd(jac, full_matrices=False)
    rank = int(np.sum(singular > singular[0]*RANK_TOL))
    return dict(rank=rank, singular_values_n=singular.tolist(),
                condition=float(singular[0]/singular[-1]) if rank == len(NAMES) else None,
                rms_change_for_one_percent_n=dict(zip(NAMES, (.01*np.linalg.norm(jac, axis=0)).tolist())),
                weakest_log_direction=dict(zip(NAMES, vt[-1].tolist())))


def _linearize(bank, model, runs, observations, *, pooled=False, probe=PROBE):
    errors, blocks = [], []
    for run, observed in zip(runs, observations):
        force, steps = _predict(bank, model, run)
        scale = math.sqrt(sum(map(len, observations)) if pooled else len(force)*len(runs))
        errors.append((force-observed).ravel()/scale)
        blocks.append(_jacobian(bank, model, run, steps, probe)/scale)
    return np.concatenate(errors), np.vstack(blocks), blocks


def _unique(runs):
    for i, run in enumerate(runs):
        for other in runs[:i]:
            if all(np.array_equal(run[key], other[key]) for key in COLUMNS):
                raise ValueError('Repeated command trace. Use independent maneuvers.')


def identify(bank, training, initial, *, factor=2., iterations=20, pooled=False, probe=PROBE, trace=None):
    """Bounded damped least squares in log ratios, equal run weights unless pooled."""
    if (not training or not 1 < factor < math.inf or type(iterations) is not int or iterations < 1):
        raise ValueError('Supply training runs, a bound factor above one and a positive iteration limit.')
    if not 0 < probe < 1:
        raise ValueError('Supply a finite positive log sensitivity step below one.')
    _unique(training)
    observations = [_observed(run) for run in training]
    weights = np.asarray([len(x) if pooled else 1 for x in observations], float)
    weights /= weights.sum()
    base = np.array(list(asdict(initial).values()), float)
    bound = math.log(factor)
    z = np.zeros(len(base))
    damping = 1e-3
    model = initial
    history = []
    stop = 'iteration_limit'
    rejected = 0
    for iteration in range(iterations+1):
        r, jac, blocks = _linearize(bank, model, training, observations, pooled=pooled, probe=probe)
        diag = _diagnostics(jac)
        error = float(np.linalg.norm(r))
        history.append(error)
        if diag['rank'] < len(NAMES):
            stop = 'rank_deficient'
            break
        if error < 1e-8:
            stop = 'residual'
            break
        if iteration == iterations:
            break
        scale = np.linalg.norm(jac, axis=0)
        for _ in range(10):
            design = np.vstack((jac, np.diag(scale*math.sqrt(damping))))
            step = np.linalg.lstsq(design, np.r_[-r, np.zeros(len(base))], rcond=None)[0]
            trial = np.clip(z+step, -bound, bound)
            if trace is not None:
                trace.append(dict(iteration=iteration, rmse_n=error, damping=float(damping),
                                  step=float(np.max(np.abs(trial-z))),
                                  scaled_gradient=float(np.max(np.abs(jac.T@r)/scale))))
            if np.max(np.abs(trial-z)) < 1e-7:
                stop = 'stationary' if damping <= 1 else 'stalled'
                break
            candidate = Carcass(*(base*np.exp(trial)))
            try:
                loss = sum(w*np.mean(np.sum((_predict(bank, candidate, run)[0]-truth)**2, axis=1))
                           for w, run, truth in zip(weights, training, observations))
            except ValueError:
                # A trial may leave brush support. Never clip the commanded slips.
                loss = math.inf
                rejected += 1
            if trace is not None:
                trace[-1]['trial_rmse_n'] = math.sqrt(loss) if math.isfinite(loss) else None
            if loss < error**2:
                z, model = trial, candidate
                damping = max(damping/3, 1e-10)
                break
            damping *= 10
        else:
            stop = 'stalled'
        if stop != 'iteration_limit':
            break
    boundaries = [name for name, v in zip(NAMES, z) if abs(v) >= bound-1e-8]
    return dict(parameters=asdict(model), stop=stop, at_bounds=boundaries,
                interior_solution=stop in ('stationary', 'residual') and not boundaries,
                invalid_trials=rejected, training_vector_rmse_n=history,
                sensitivity=diag, per_run=[_diagnostics(block/math.sqrt(w)) for block, w in zip(blocks, weights)])


def study(bank, training, evaluation, initial, **options):
    """Keep the evaluation trajectory and all its observations out of fitting."""
    _unique([*training, evaluation])
    fit = identify(bank, training, initial, **options)
    if any(k in evaluation for k in FORCES):
        if not all(k in evaluation and np.shape(evaluation[k]) == np.shape(evaluation['dt_s'])
                   and np.isfinite(evaluation[k]).all() for k in FORCES):
            raise ValueError('Supply complete finite evaluation forces or neither column.')
    fitted = Carcass(**fit['parameters'])
    before, _ = _predict(bank, initial, evaluation)
    after, _ = _predict(bank, fitted, evaluation)
    coarse, _ = replay(bank, fitted, evaluation)
    scores = score(evaluation, dict(force_n=after, steady_force_n=coarse['steady_force_n']))
    if scores:
        scores['initial_force_n'] = score(evaluation, dict(force_n=before,
                                            steady_force_n=coarse['steady_force_n']))['force_n']
    return dict(fit=fit, evaluation=dict(scores=scores, initial_force_n=before.tolist(),
                candidate_force_n=after.tolist(),
                max_step_halving_delta_n=float(np.linalg.norm(coarse['force_n']-after, axis=1).max())))
