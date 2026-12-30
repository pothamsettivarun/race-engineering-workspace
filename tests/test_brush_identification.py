"""Inverse tests on generated force histories with no third-party curves."""
from dataclasses import asdict, replace
import json
import unittest

import numpy as np

from brush_dynamic import Bank
from brush_identification import identify, study
from brush_nonlinear import Carcass, replay
from test_brush_load import archive


class IdentificationTests(unittest.TestCase):
    truth = Carcass(.08, 300000., 180000., .01)
    start = Carcass(.1, 240000., 220000., .014)

    @classmethod
    def setUpClass(cls):
        cls.bank = Bank.from_sweeps(archive(), 1)[0]
        x = np.repeat([1., 0., -1., 0.], 3)

        def observe(k, y, speed):
            run = dict(dt_s=np.full(len(x), .002), speed_mps=np.full(len(x), speed),
                       load_n=np.full(len(x), 4000.), kappa=x*k, angle_deg=x*y)
            target = replay(cls.bank, cls.truth, run, refinement=4)[0]['force_n']
            return dict(run, fx_n=target[:, 0], fy_n=target[:, 1])
        cls.training = [observe(.02, 0., 15.), observe(0., 1.5, 30.)]
        cls.other = observe(.01, .8, 25.)

    def test_recovery_and_independent_sensitivity_check(self):
        result = study(self.bank, self.training, self.other, self.start)
        fit = result['fit']
        self.assertTrue(fit['interior_solution'])
        self.assertEqual(fit['sensitivity']['rank'], 4)
        self.assertEqual([d['rank'] for d in fit['per_run']], [3, 3])
        for k, v in asdict(self.truth).items():
            self.assertAlmostEqual(fit['parameters'][k]/v, 1., delta=2e-4)
        self.assertLess(result['evaluation']['scores']['force_n']['vector_rmse_n'], .01)
        self.assertTrue(np.all(np.diff(fit['training_vector_rmse_n']) < 0))
        json.dumps(result, allow_nan=False)

        # Verify local predictions against independent, one-sided 1% perturbations.
        for k, expected in fit['sensitivity']['rms_change_for_one_percent_n'].items():
            model = replace(self.truth, **{k: 1.01*getattr(self.truth, k)})
            errors = []
            for run in self.training:
                force = replay(self.bank, model, run, refinement=4)[0]['force_n']
                errors.extend(force-np.column_stack([run['fx_n'], run['fy_n']]))
            actual = np.sqrt(np.mean(np.sum(np.square(errors), axis=1)))
            self.assertAlmostEqual(actual/expected, 1., delta=.03)

    def test_unobservable_axis_and_constrained_optimum(self):
        result = identify(self.bank, self.training[:1], self.start)
        self.assertEqual(result['stop'], 'rank_deficient')
        self.assertFalse(result['interior_solution'])
        self.assertIsNone(result['sensitivity']['condition'])
        self.assertEqual(result['sensitivity']['rms_change_for_one_percent_n']['stiffness_y_n_m'], 0.)
        limited = identify(self.bank, self.training, self.start, factor=1.01)
        self.assertTrue(limited['at_bounds'])
        self.assertFalse(limited['interior_solution'])

    def test_holdout_isolation_and_invalid_experiments(self):
        def test(run):
            return study(self.bank, self.training, run, self.start, iterations=1)
        a = test(self.other)
        b = test(dict(self.other, fy_n=self.other['fy_n']+1000))
        self.assertEqual(a['fit'], b['fit'])
        self.assertEqual(a['evaluation']['candidate_force_n'], b['evaluation']['candidate_force_n'])
        self.assertNotEqual(a['evaluation']['scores'], b['evaluation']['scores'])
        self.assertFalse(a['fit']['interior_solution'])
        with self.assertRaises(ValueError):
            test(dict(self.training[0], fx_n=np.zeros(12)))
        for runs in ([], self.training*2, [dict(self.other, fy_n=[np.nan]*12)],
                     [{k:v for k,v in self.other.items() if k != 'fx_n'}]):
            with self.assertRaises(ValueError):
                identify(self.bank, runs, self.start)
        with self.assertRaises(ValueError):
            identify(self.bank, self.training, self.start, factor=1.)
