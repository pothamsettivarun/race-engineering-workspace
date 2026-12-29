"""Independent analytic and causal checks for the brake-response experiment."""
import json
import math
import unittest

import numpy as np

from brake_response import fit_response, phase_summary, prepare, pressure, replay
from maneuver_replay import paired_errors
from test_maneuver_replay import car


def step(pedal=.6, tau=.035):
    t = np.arange(161)/100
    s = 50
    elapsed = np.maximum(t-.5, 0)
    # Analytic response to a step, including its integrated loss of speed.
    loss = 15*pedal*(elapsed-tau*(1-np.exp(-elapsed/tau)))
    data = dict(SessionTime=t, Speed=40-loss, Brake=np.where(t>=.5, pedal, 0.),
                Gear=np.full(len(t), 3), Throttle=np.zeros_like(t))
    window = dict(id=1, kind='brake', start=s, stop=len(t), lap=2, fuel_l=15)
    return data, [window], [dict(id=1, sample_start=0)]


def prepared(args):
    result, rejected = prepare(*args, None)
    assert not rejected, rejected
    return result[0]


class BrakeTests(unittest.TestCase):
    def test_step_integral_and_one_tick_alternative(self):
        t = [0, .05, .1, .2]
        u = [0, 1, 1, 0]
        np.testing.assert_equal(pressure(t, u, 0), [0,1,1])
        np.testing.assert_equal(pressure(t, u, 0, 1), [0,0,1])
        actual = pressure(t, u, 50) @ np.diff(t)
        self.assertAlmostEqual(actual, .15-.05*(1-math.exp(-3)))
        for bad in ([0, np.nan, 1, 0], [0, 1.2, 1, 0], [0,1,1]):
            with self.assertRaises(ValueError):
                pressure(t, bad, 0)

    def test_fit_recovers_time_constant_and_gain_from_independent_solution(self):
        training = [prepared(step(p)) for p in (.3,.45,.7)]
        grid = fit_response(training, car(), None)
        best = min(grid, key=lambda g:g['fit_rmse_m_s'])
        self.assertEqual(best['tau_ms'], 35)
        self.assertAlmostEqual(best['brake_m_s2'], 15)
        result = replay(prepared(step(.8)), car(), None, best)
        self.assertAlmostEqual(result['end_speed_error_m_s'], 0.)
        self.assertAlmostEqual(result['drop_error_m'], 0.)
        self.assertIsNone(replay(prepared(step(.3)), car(), None, best)['drop_error_m'])
        with self.assertRaises(ValueError):
            fit_response(training[:2], car(), None)

    def test_history_does_not_cross_lap_or_clock_gap(self):
        for issue in ('lap', 'gap', 'duplicate', 'missing'):
            data, windows, laps = step()
            if issue == 'lap':
                laps[0]['sample_start'] = 10
            elif issue == 'gap':
                data['SessionTime'][:10] -= 1
            elif issue == 'duplicate':
                data['SessionTime'][20] = data['SessionTime'][19]
            else:
                data['Brake'][45] = np.nan
            accepted, rejected = prepare(data, windows, laps, None)
            self.assertFalse(accepted)
            self.assertTrue(rejected[0]['reason'])

    def test_measurements_and_abs_do_not_feed_back_into_prediction(self):
        args = step()
        model = dict(tau_ms=35, brake_m_s2=15., delay_ticks=0)
        a = replay(prepared(args), car(), None, model)
        self.assertFalse(a['abs_known'])
        data = args[0]
        data['Speed'][51:] -= 2.
        data['BrakeABSactive'] = np.zeros_like(data['Speed'])
        data['BrakeABSactive'][61] = 1
        data['Throttle'][51:56] = .75
        data['Gear'][51:54] = 0
        b = replay(prepared(args), car(), None, model)
        self.assertEqual(b['in_gear_throttle_samples'], 2)
        self.assertEqual(b['neutral_throttle_samples'], 3)
        self.assertEqual(a['predicted_end_m_s'], b['predicted_end_m_s'])
        self.assertEqual(a['predicted_distance_m'], b['predicted_distance_m'])
        self.assertNotEqual(a['end_speed_error_m_s'], b['end_speed_error_m_s'])
        phases = phase_summary([a, b])
        self.assertEqual(phases[0]['no_abs_yet'], 1)
        self.assertEqual(phases[1]['no_abs_yet'], 0)
        paired = paired_errors([a], [b], names=('original', 'candidate'))
        self.assertEqual(paired['candidate_count'], 1)
        self.assertAlmostEqual(paired['by_kind']['brake']['end_speed_error_m_s']['candidate_median_abs'], 2.)
        json.dumps([a,b,phases,paired], allow_nan=False)
