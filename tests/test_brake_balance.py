"""Check the static force calculation, training evidence and matched replay cases."""
from dataclasses import replace
import json
import unittest

import numpy as np

from brake_balance import axle_demand, distribution, pressure_study
from brake_channels import apply_alignment, fit_alignment, fit_channels, measured_lines, prepare_channels
from test_brake_channels import measured
from test_maneuver_replay import car
from wheel_dynamics import G, Parameters, axle_forces
from wheel_study import evaluate


class BalanceTests(unittest.TestCase):
    def test_force_split_and_static_load_transfer(self):
        front, rear, share = axle_demand(80, 60, 1.5, 1.)
        self.assertEqual((front, rear, share), (120, 60, 2/3))
        p = Parameters(peak_mu=1., front_brake=share, height_over_wheelbase=.1)
        result = distribution(p, 40., .75*G)
        self.assertAlmostEqual(result['front_load_m_s2'], .575*G)
        self.assertAlmostEqual(result['rear_load_m_s2'], .425*G)
        self.assertAlmostEqual(result['front_mu_required'], .5/.575)
        self.assertAlmostEqual(result['rear_mu_required'], .25/.425)
        self.assertEqual(result['first_axle'], 'front')
        self.assertAlmostEqual(result['first_limit_m_s2'], .5*G/(share-.1))
        self.assertIsNone(distribution(p, 40., 1.1*G)['feasible_front_share'])
        for beta, first in [(0., 'rear'), (.6, 'both'), (1., 'front')]:
            out = distribution(replace(p, front_brake=beta), 40., G)
            self.assertEqual(out['first_axle'], first)
            np.testing.assert_allclose(out['feasible_front_share'], [.6, .6])

    def test_peak_matches_independent_wheel_solver_with_aero(self):
        p = Parameters(downforce_at_60_g=.3)
        for v in (20., 60., 78.):
            f, r, load = axle_forces(-p.peak_slip, -p.peak_slip, p, v)
            a = -(f+r)
            out = distribution(replace(p, front_brake=-f/a), v, a)
            self.assertAlmostEqual(out['first_limit_m_s2'], a)
            self.assertEqual(out['first_axle'], 'both')
            self.assertAlmostEqual(out['front_load_m_s2'], load)
            self.assertAlmostEqual(out['rear_mu_required'], p.peak_mu)

    def test_pressure_independence_and_limits(self):
        gains = dict(LF=80., RF=80., LR=60., RR=60.)
        proportional = [[40,40,30,30], [80,80,60,60]]
        study = pressure_study(proportional, gains)
        self.assertLess(study['normalized_singular_ratio'], 1e-12)
        self.assertAlmostEqual(study['scenarios']['gain_1.50']['front_brake'], 2/3)
        independent = [[80,80,0,0], [0,0,60,60]]
        self.assertAlmostEqual(pressure_study(independent, gains)['normalized_singular_ratio'], 1.)
        for lines in ([], [[0,0,0,0]]*3, [[1,1,np.nan,1]]*3, [[1,1,-1,1]]*3):
            with self.assertRaises(ValueError):
                pressure_study(lines, gains)
        with self.assertRaises(ValueError):
            axle_demand(0, 0, 1, 1)
        with self.assertRaises(ValueError):
            distribution(Parameters(), 60., 10*G)

    def test_fixed_scenarios_share_inputs_and_account_for_abs_disagreement(self):
        rows = prepare_channels([measured(p) for p in (.5, .7, .9)], [])
        alignment = fit_alignment(rows)
        apply_alignment(rows, alignment)
        model = fit_channels(rows, car(), None)['aligned_pedal']
        study = pressure_study(np.concatenate([measured_lines(w) for w in rows]),
                               alignment['selected']['bar_per_unit'])
        a, b = measured(), measured()
        b['samples']['RFbrakeLinePress'] *= .5
        b['samples']['BrakeABSactive'][:] = True
        test = prepare_channels([a, b], [])
        apply_alignment(test, alignment)
        result = evaluate(test, car(), model, Parameters(), [], study['scenarios'])
        self.assertEqual(len(result['aligned_pedal']), 2)
        for key in study['scenarios']:
            for prefix in ['', 'aero_']:
                case = result['cases'][prefix+key]
                x, y = case['windows']
                self.assertEqual(x['predicted_end_m_s'], y['predicted_end_m_s'])
                self.assertEqual(x['abs_observed'], 0)
                self.assertEqual(y['abs_observed'], y['samples'])
                s = case['summary']
                self.assertEqual(s['flag_without_reduction']+s['both'], s['abs_observed'])
                self.assertEqual(s['reduction_without_flag']+s['both'], s['reduced'])
                self.assertEqual(case['parameters']['front_brake'], study['scenarios'][key]['front_brake'])
        json.dumps(result, allow_nan=False)
