"""Analytic, causal and numerical checks for the longitudinal wheel experiment."""
from dataclasses import replace
import json
import unittest

import numpy as np

from brake_channels import apply_alignment, fit_alignment, fit_channels, prepare_channels
from test_brake_channels import measured
from test_maneuver_replay import car
from wheel_dynamics import G, Parameters, axle_forces, friction, simulate
from wheel_study import evaluate, score


class WheelTests(unittest.TestCase):
    def test_roll_and_impulse_balance(self):
        t = np.linspace(0., 1., 61)
        free = simulate(t, np.zeros(60), 40., 20.)
        np.testing.assert_allclose(free['states'][:, :3], 40.)
        self.assertAlmostEqual(free['states'][-1, 3], 40.)
        self.assertEqual(free['work_j_kg'], 0.)
        result = simulate(t, np.full(60, .3), 40., 20., controller=False)
        v, f, r = result['states'][-1, :3]
        q = Parameters().axle_inertia_ratio
        # Internal tire forces cancel when combining linear and scaled wheel momentum.
        self.assertAlmostEqual(v+q*(f+r), 40*(1+2*q)-6., places=8)
        self.assertLess(v, 40.)
        self.assertGreater(result['work_j_kg'], 0.)

    def test_sign_load_transfer_and_aero(self):
        p = Parameters()
        self.assertEqual(friction(0., p), 0.)
        self.assertAlmostEqual(friction(-1., p), -p.peak_mu*p.sliding_fraction)
        self.assertAlmostEqual(friction(p.peak_slip, p), p.peak_mu)
        for load in (0., .3):
            model = replace(p, downforce_at_60_g=load)
            f, r, front_load = axle_forces(-p.peak_slip, -p.peak_slip, model, 60.)
            self.assertAlmostEqual(f+r, -p.peak_mu*G*(1+load))
            self.assertAlmostEqual(front_load, G*(p.front_static+p.aero_front*load)-p.height_over_wheelbase*(f+r))
        f, r, load = axle_forces(-.025, -.07, p, 60.)
        self.assertAlmostEqual(load, G*p.front_static-p.height_over_wheelbase*(f+r))

    def test_lock_release_controller_and_step_refinement(self):
        t = np.arange(181)/60
        u = np.r_[np.ones(120), np.zeros(60)]
        off = simulate(t, u, 65., 22., controller=False)
        on = simulate(t, u, 65., 22., max_step_s=.00025)
        fine = simulate(t, u, 65., 22., max_step_s=.000125)
        for key in ('front_lock_s','rear_lock_s'):
            self.assertGreater(off[key], 1.)
            self.assertEqual(on[key], 0.)
        self.assertGreater(on['reduction_s'], 0.)
        self.assertTrue(np.all(off['states'][:, 1:3] >= 0))
        self.assertLess(on['states'][-1, 0], off['states'][-1, 0])
        np.testing.assert_allclose(off['states'][-1, 1:3], off['states'][-1, 0], atol=.001)
        np.testing.assert_allclose(on['states'][-1, :4], fine['states'][-1, :4], atol=.02)
        self.assertLess(abs(fine['energy_residual_j_kg']), abs(on['energy_residual_j_kg']))
        self.assertLess(abs(fine['energy_residual_j_kg'])/fine['work_j_kg'], .0001)

    def test_missing_or_unsupported_input(self):
        for bad in (dict(peak_mu=np.nan), dict(front_brake=-1), dict(height_over_wheelbase=.8),
                    dict(axle_inertia_ratio=0.), dict(downforce_at_60_g=-.1)):
            with self.assertRaises(ValueError):
                Parameters(**bad)
        for t, u in [([0, 0], [.1]), ([0, .1], [np.nan]), ([0, .1], [.5, .5]), ([0, 1], [.2])]:
            with self.assertRaises(ValueError):
                simulate(t, u, 20., 19.)
        with self.assertRaisesRegex(ValueError, 'speed range'):
            simulate([0, .5], [1.], 11., 22.)

    def test_measurements_only_affect_scores_and_all_cases_share_rejections(self):
        rows = prepare_channels([measured(p) for p in (.5, .7, .9)], [])
        alignment = fit_alignment(rows)
        apply_alignment(rows, alignment)
        model = fit_channels(rows, car(), None)['aligned_pedal']
        a, b = measured(), measured()
        b['speed'][1:] -= 3.
        b['samples']['LFspeed'] *= .7
        b['samples']['RFbrakeLinePress'] *= .6
        b['samples']['BrakeABSactive'][:] = True
        b['samples']['BrakeABScutPct'][:] = .8
        test = prepare_channels([a,b], [])
        apply_alignment(test, alignment)
        x, y = [score(row, car(), model, Parameters(), True, .00025) for row in test]
        for key in ('predicted_end_m_s', 'front_lock_s', 'rear_lock_s', 'reduction_s', 'work_j_kg'):
            self.assertEqual(x[key], y[key])
        for key in ('speed_rmse_m_s', 'front_speed_rmse_m_s', 'abs_observed'):
            self.assertNotEqual(x[key], y[key])
        test[1]['speed'][0] = 10.1
        report = evaluate(test, car(), model, Parameters(), [])
        self.assertEqual(len(report['rejected']), 1)
        self.assertEqual(len(report['aligned_pedal']), 1)
        self.assertTrue(all(c['summary']['count'] == 1 for c in report['cases'].values()))
        json.dumps(report, allow_nan=False)
