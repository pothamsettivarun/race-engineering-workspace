"""Clock sign, irregular held commands, guarded profiles and local noise propagation."""
from dataclasses import asdict
import json
import unittest

import numpy as np

from brush_dynamic import Bank
from brush_nonlinear import Carcass, replay
from brush_timing import align, common_rows, profile, uncertainty
from test_brush_load import archive


class TimingTests(unittest.TestCase):
    truth = Carcass(.08, 300000., 180000., .01)
    grid = [-2., 0., 2., 4.]

    @classmethod
    def setUpClass(cls):
        cls.bank = Bank.from_sweeps(archive(), 1)[0]

        def delayed(k, y, speed):
            x = np.repeat([0., 1., 0., -1., 0.], 3)
            run = dict(dt_s=np.full(len(x), .002), speed_mps=np.full(len(x), speed),
                       load_n=np.full(len(x), 4000.), kappa=x*k, angle_deg=x*y)
            forces = replay(cls.bank, cls.truth, run, refinement=4)[0]['force_n']
            # Shift observations independently of the offset sampler.
            return dict(run, fx_n=np.r_[0., forces[:-1, 0]], fy_n=np.r_[0., forces[:-1, 1]])
        cls.training = [delayed(.02, 0., 15.), delayed(0., 1.5, 30.)]
        cls.other = delayed(.01, .8, 25.)

    def test_irregular_fractional_both_signs_and_exact_boundaries(self):
        x = dict(dt_s=[.001, .003, .002, .002, .004], kappa=[0, .01, .02, .03, .04],
                 angle_deg=[0]*5, load_n=[4000]*5, speed_mps=[20]*5,
                 fx_n=[1, 2, 3, 4, 5], fy_n=[0]*5)
        rows = common_rows(x, [-1, 0, 1])
        np.testing.assert_array_equal(rows, [1, 2, 3])
        for ms, expected in [(1, [.01, .02, .03]), (-1, [.02, .03, .04]), (0, [.01, .02, .03])]:
            a = align(x, rows, ms)
            np.testing.assert_array_equal(a['fx_n'], [2, 3, 4])
            np.testing.assert_array_equal(a['kappa'][a['sample_rows']], expected)
            np.testing.assert_allclose(a['dt_s'].cumsum()[a['sample_rows']], np.array([.004, .006, .008])-ms/1000)
            self.assertEqual(a['kappa'][0], 0.)
        with self.assertRaises(ValueError):
            common_rows(x, [-10, 0, 10])

    def test_clock_recovery_holdout_isolation_and_noise_scale(self):
        result = profile(self.bank, self.training, self.other, self.truth, self.grid, 5.)
        self.assertEqual(result['selected_ms'], 2.)
        self.assertEqual(result['training_rows'][0], list(range(2, 14)))
        best = result['trials'][2]
        self.assertTrue(best['fit']['interior_solution'])
        for k, v in asdict(self.truth).items():
            self.assertAlmostEqual(best['fit']['parameters'][k]/v, 1., delta=.0003)
        aligned = [align(x, np.arange(2,14), 2.) for x in self.training]
        bigger = uncertainty(self.bank, aligned, best['fit'], 10.)
        for key, sd in best['conditional']['standard_error'].items():
            self.assertGreater(sd, 0.)
            self.assertAlmostEqual(bigger['standard_error'][key], 2*sd)
        np.testing.assert_allclose(np.diag(bigger['log_correlation']), 1.)
        scores = result['evaluation']
        self.assertLess(scores['candidate']['vector_rmse_n'], .01)
        self.assertGreater(scores['zero_offset']['vector_rmse_n'], 1.)
        other = dict(self.other, fy_n=self.other['fy_n']+500)
        changed = profile(self.bank, self.training, other, self.truth, self.grid, 5.)
        self.assertEqual(result['trials'], changed['trials'])
        self.assertEqual(changed['evaluation']['candidate']['force_n'], scores['candidate']['force_n'])
        self.assertAlmostEqual(changed['evaluation']['candidate']['vector_rmse_n'], 500., delta=.01)
        json.dumps(result, allow_nan=False)

    def test_ambiguous_rank_and_boundary_cannot_select(self):
        result = profile(self.bank, self.training[:1], self.other, self.truth, [-2,0,2], 1e6)
        self.assertIsNone(result['selected_ms'])
        self.assertEqual(set(result['flags']), {'near_tie', 'grid_edge', 'unresolved_fit'})
        self.assertTrue(all(t['conditional'] is None for t in result['trials']))
        for grid, sigma in [([-1, 0, 1], 0), ([0,1,1], 1), ([1,2,3], 1), ([0, np.nan, 1], 1)]:
            with self.assertRaises(ValueError):
                profile(self.bank, self.training, self.other, self.truth, grid, sigma)
        with self.assertRaises(ValueError):
            profile(self.bank, self.training, self.training[0], self.truth, self.grid, 1)
