"""Brush V11. Propagate independent bench measurement errors through paired tire refits."""
from dataclasses import replace
import math

import numpy as np

from brush_identification import NAMES, _jacobian, _predict, identify
from brush_nonlinear import Carcass
from brush_sensor import Channel, instrument, schedule


def directions(record, channel, marker_sd_us, step_sd):
    """Columns of a covariance factor for [delay ms, drift ppm, filter ms]."""
    if not (0 <= marker_sd_us < math.inf and 0 <= step_sd < math.inf):
        raise ValueError('Supply finite nonnegative bench standard deviations.')
    t = np.asarray(record['clock_fit'], float)[:, 0]
    x = np.asarray(record['step_fit'], float)[:, 0]
    # The mean offset and slope about the mean epoch are uncorrelated for iid jitter.
    # Moving the origin back to zero induces a joint slope/intercept perturbation.
    tilt = marker_sd_us / np.linalg.norm(t-t.mean())
    tau = channel.filter_ms
    derivative = x*np.exp(-x/tau)/tau**2
    return dict(offset=(marker_sd_us*.001/math.sqrt(len(t)), 0., 0.),
                drift=(-t.mean()*tilt*.001, tilt, 0.),
                response=(0., 0., step_sd/np.linalg.norm(derivative)))


def _variants(bench, pair, marker_sd_us, step_sd):
    for i, axis in enumerate(('fx', 'fy')):
        c = pair[i]
        for label, delta in directions(bench[axis], c, marker_sd_us, step_sd).items():
            if not any(delta):
                continue
            sides = []
            for sign in (-1., 1.):
                delay, drift, tau = (float(value*sign) for value in delta)
                if not c.filter_ms+tau > 0:
                    raise ValueError('Response perturbation reaches a nonpositive time constant.')
                updated = replace(c, delay_ms=c.delay_ms+delay, drift_ppm=c.drift_ppm+drift,
                                  filter_ms=c.filter_ms+tau)
                side = list(pair)
                side[i] = updated
                sides.append(tuple(side))
            yield axis+'_'+label, list(map(float, delta)), sides


def _common(pair, shared_us, shared_ppm):
    """One bench time reference error moves both axes together."""
    if not all(0 <= x < math.inf for x in (shared_us, shared_ppm)):
        raise ValueError('Supply finite nonnegative common clock standard deviations.')
    for label, delay, drift in [('shared_offset', shared_us*.001, 0.), ('shared_rate', 0., shared_ppm)]:
        if delay or drift:
            sides = [tuple(replace(c, delay_ms=c.delay_ms+s*delay, drift_ppm=c.drift_ppm+s*drift)
                           for c in pair) for s in (-1., 1.)]
            yield label, [delay, drift, 0.], sides


def _aligned(runs, starts, pair, rows):
    for run, start, keep in zip(runs, starts, rows):
        ends, times, valid = schedule(run, start, {'sensor': pair})
        if not np.isin(keep, valid).all():
            raise ValueError('Perturbation loses nominal observation rows.')
        yield instrument(run, ends, times['sensor'], np.asarray(keep), pair)


def _budget(conditional, calibration):
    return dict(force_noise=np.sqrt(conditional).tolist(), calibration=np.sqrt(calibration).tolist(),
                combined=np.sqrt(conditional+calibration).tolist())


def propagate(bank, training, evaluation, starts, bench, result, initial, marker_sd_us, step_sd, *, factor=2., shared_us=0., shared_ppm=0.):
    """Local standard uncertainties for a calibrated prediction, excluding future readout noise."""
    comp = result.get('comparison')
    if not comp or not comp['trials']['calibrated']['conditional']:
        return dict(status='unavailable', reason='No interior calibrated fit.')
    nominal = comp['trials']['calibrated']
    pair = tuple(Channel(**c) for c in nominal['channels'])
    model = Carcass(**nominal['fit']['parameters'])
    base = np.array([getattr(model, k) for k in NAMES])
    runs = [*training, evaluation]
    rows = [*comp['training_rows'], comp['evaluation_rows']]
    conditional = nominal['conditional']
    sd = np.array([conditional['log_standard_error'][k] for k in NAMES])
    cov = np.outer(sd, sd)*np.asarray(conditional['log_correlation'])
    held = next(_aligned([evaluation], starts[-1:], pair, rows[-1:]))
    force, steps = _predict(bank, model, held)
    jac = _jacobian(bank, model, held, steps)
    noise = np.maximum(0., np.sum((jac @ cov)*jac, axis=1)).reshape(force.shape)
    pcov, fvar = np.zeros_like(cov), np.zeros_like(force)
    effects = {}
    try:
        perturbations = [*_variants(bench, pair, marker_sd_us, step_sd), *_common(pair, shared_us, shared_ppm)]
        for name, delta, variants in perturbations:
            parameters, predictions = [], []
            for variant in variants:
                *aligned, other = _aligned(runs, starts, variant, rows)
                fit = identify(bank, aligned, initial, factor=factor, pooled=True)
                if not fit['interior_solution']:
                    raise ValueError(f'{name} refit unresolved ({fit["stop"]}).')
                parameters.append(np.array([fit['parameters'][k] for k in NAMES]))
                predictions.append(_predict(bank, Carcass(**fit['parameters']), other)[0])
            dp = (parameters[1]-parameters[0])/2
            df = (predictions[1]-predictions[0])/2
            pcov += np.outer(dp, dp)
            fvar += df**2
            effects[name] = dict(channel_step=delta, parameter_shift=dp.tolist(),
                                 parameter_midpoint_shift=((parameters[0]+parameters[1])/2-base).tolist(),
                                 prediction_shift_n=df.tolist(),
                                 max_midpoint_shift_n=float(np.max(abs((predictions[0]+predictions[1])/2-force))))
    except ValueError as error:
        return dict(status='unavailable', reason=str(error))
    return dict(status='local_estimate', parameter_order=list(NAMES), evaluation_rows=rows[-1],
                step_order=['delay_ms', 'drift_ppm', 'filter_ms'], effects=effects,
                calibration_parameter_covariance=pcov.tolist(),
                parameter_sd=_budget((base*sd)**2, np.diag(pcov)),
                prediction_sd_n=_budget(noise, fvar))
