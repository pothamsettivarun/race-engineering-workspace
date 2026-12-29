"""Check speed-dependent braking against known trajectories and simpler controls."""
import json
import unittest

import numpy as np

from brake_response import fit_limits, range_comparison, replay
from maneuver_replay import predict
from test_brake_response import prepared, step
from test_maneuver_replay import car


INSTANT = dict(tau_ms=0, delay_ticks=0)


def sample(lap, speed, pedal, extra=3.):
    args = step(pedal)
    v = args[0]['Speed']
    v[:51] = speed
    for i in range(50, len(v)-1):
        v[i+1] = v[i] - .01*min(20.*pedal, 12.+extra*(v[i]/60.)**2)
    row = prepared(args)
    row['window']['id'] = lap
    return row


class BrakeLimitTests(unittest.TestCase):
    def test_cap_only_restricts_braking_and_uses_current_predicted_speed(self):
        vehicle = car(brake_m_s2=20., brake_limit=dict(base_m_s2=10., extra_at_60_m_s2=4.),
                      roll_m_s2=1.)
        zeros = np.zeros(4)
        v, _ = predict(vehicle, 60., [0., .1, .2, .3], zeros, zeros, [1., 1., .2, 0.])
        self.assertAlmostEqual(v[1], 58.5)
        self.assertAlmostEqual(v[2], 58.5-.1*(11.+4.*(58.5/60.)**2))
        self.assertAlmostEqual(v[3], v[2]-.5)

    def test_rejects_invalid_limits(self):
        for base, extra in [(0., 2.), (12., -1.), (np.nan, 0.), (12., np.inf)]:
            vehicle = car(brake_limit=dict(base_m_s2=base, extra_at_60_m_s2=extra))
            with self.assertRaisesRegex(ValueError, 'brake ceiling'):
                predict(vehicle, 60., [0., .1], [0, 0], [0., 0.], [1., 1.])

    def test_recovers_known_curve_and_omits_whole_laps(self):
        rows = [sample(i, speed, p) for i, speed in enumerate((40., 52., 65.)) for p in (.3, .95)]
        models, settings = fit_limits(rows, car(), None, INSTANT)
        model = models['speed_limit']
        self.assertEqual(model['brake_m_s2'], 20.)
        self.assertEqual(model['brake_limit'], dict(base_m_s2=12., extra_at_60_m_s2=3.))
        self.assertLess(model['fit_rmse_m_s'], 1e-10)
        self.assertGreater(models['constant_limit']['fit_rmse_m_s'], .01)
        self.assertFalse(model['at_grid_edge'])
        self.assertEqual([f['lap_id'] for f in settings['leave_one_lap_out']], [0, 1, 2])
        for fold in settings['leave_one_lap_out']:
            self.assertEqual(fold['model']['brake_limit'], model['brake_limit'])
        json.dumps([models, settings], allow_nan=False)
        with self.assertRaises(ValueError):
            fit_limits(rows[:2], car(), None, INSTANT)

    def test_simplest_explanation_wins_ties(self):
        rows = [sample(i, speed, .3) for i, speed in enumerate((40., 52., 65.))]
        models, settings = fit_limits(rows, car(), None, INSTANT)
        self.assertIsNone(models['speed_limit']['brake_limit'])
        self.assertFalse(settings['leave_one_lap_out'])
        rows.append(sample(4, 63., .95, extra=0.))
        models, _ = fit_limits(rows, car(), None, INSTANT)
        self.assertEqual(models['speed_limit']['brake_limit'], dict(base_m_s2=12., extra_at_60_m_s2=0.))

    def test_speed_band_is_diagnostic_only(self):
        row = sample(1, 60., .95)
        model = dict(**INSTANT, brake_m_s2=20., brake_limit=dict(base_m_s2=12., extra_at_60_m_s2=3.))
        first = replay(row, car(), None, model)
        self.assertAlmostEqual(first['limited_s'], 1.1)
        self.assertLess(first['speed_rmse_m_s'], 1e-10)
        row['speed'][1:] -= 8.
        second = replay(row, car(), None, model)
        for key in ('predicted_end_m_s', 'predicted_distance_m', 'limited_s', 'predicted_10m_s_drop_m'):
            self.assertEqual(first[key], second[key])
        constant = replay(row, car(), None, dict(model, brake_limit=None))
        self.assertEqual(constant['limited_s'], 0.)
        groups = range_comparison([row], [constant], [second], 40., 60.)
        self.assertEqual(groups['inside']['common_count'], 0)
        self.assertEqual(groups['outside']['common_count'], 1)
        stats = groups['outside']['by_kind']['brake']['speed_rmse_m_s']
        self.assertEqual(stats['speed_limit_median_abs'], second['speed_rmse_m_s'])
