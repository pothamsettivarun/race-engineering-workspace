"""T15. Does an independent second rim check detect failed calibration transfer?"""
import argparse
import json
from pathlib import Path

import numpy as np

from thermal_reference import PAIRS, SIGMA, corrections, reference
from thermal_drift import experiment as baseline, infer, marginal, OFF_GRID, SWITCH


# Two standard deviations of the difference of independent paired means.
LIMIT = 2 * SIGMA * (4 / PAIRS)**.5


def expired(first, check):
    """The first calibration is usable only with a finite, agreeing check."""
    first, check = np.asarray(first, float), np.asarray(check, float)
    if first.ndim != 1 or first.shape != check.shape or not len(first):
        raise ValueError('Expected aligned batches of two reference checks.')
    return ~np.isfinite(first) | ~np.isfinite(check) | (np.abs(first - check) > LIMIT)


def experiment(seed=23011, repeats=32):
    if type(repeats) != int or repeats < 1:
        raise ValueError('Require positive replicates.')
    sign = np.repeat([np.sign(1-row[0]) for row in OFF_GRID], repeats)
    shape = (len(sign), PAIRS, 2)
    errors = [np.random.default_rng([seed, i]).normal(0, SIGMA, shape) for i in (14, 15)]

    def calibrate(case, bank, readings, times, score):
        if case not in ('stable', 'drift'):
            return {}

        def forecast(value):
            logs, predictions = [], []
            for slope in corrections(value):
                inputs = readings.copy()
                inputs[:, :, 4] -= slope[:, None] * times / SWITCH
                ll, pred = zip(*(infer(m, inputs) for m in bank))
                logs.append(np.stack(ll))
                predictions.append(np.stack(pred))
            return marginal(np.stack(logs), np.stack(predictions))

        current = 1.5 * sign if case == 'drift' else np.zeros_like(sign)
        old = 1.5 * sign - current
        # Pair noise across challenges. Only the prescribed rig conditions change.
        fresh = reference(current, errors[1])
        biased = fresh + 1.
        fresh_fit, biased_fit = forecast(fresh), forecast(biased)
        trials = {}
        for label, rig in [('valid', current), ('partial', (current + old)/2),
                           ('stale', old), ('biased', current + 1.)]:
            first = reference(rig, errors[0])
            original = forecast(first)
            for shared in ([False, True] if label == 'biased' else [False]):
                check, replacement = (biased, biased_fit) if shared else (fresh, fresh_fit)
                reject = expired(first, check)
                # In these fixtures the new reference is complete. Never substitute a missing check.
                ll = np.where(reject[None, :], replacement[0], original[0])
                pred = np.where(reject[None, :, None], replacement[1], original[1])
                trials['shared_bias' if shared else label] = dict(
                    expired=int(reject.sum()), retain=score(*original, True),
                    refresh=score(ll, pred, True), latest=score(*replacement, True))
        return dict(transfer=trials)

    result = baseline(seed, repeats, calibration=calibrate)
    result.update(version='thermal-t15-1', pairs=PAIRS, reference_sd_k=SIGMA,
                  difference_limit_k=LIMIT, bias_k=1.,
                  policy='Refresh expired first reference from complete second check. Synthetic only.')
    return result


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--seed', type=int, default=23011)
    cli.add_argument('--repeats', type=int, default=32)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    report = experiment(args.seed, args.repeats)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(json.dumps(report, allow_nan=False, indent=2)+'\n')
