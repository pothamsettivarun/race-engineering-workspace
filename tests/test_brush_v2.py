"""Synthetic checks for sliding direction and declining kinetic force limits."""
from dataclasses import replace
import json
import unittest

import numpy as np

from brush_tire import Brush, Tail, fit_tail, forces
from combined_slip import Axis
from test_tire_bench import sweep
from tire_bench import evaluate, resolve_errors


class SlidingBrushTests(unittest.TestCase):
    model = Brush(4600., 3600., 155000., 69000.)
    tails = Tail(.06, .4, .2, 4), Tail(.08, .25, .1, 3)

    def test_integrals_against_local_sliding_traction(self):
        m = self.model
        t = (np.arange(200000)+.5)/200000
        p = 6*t*(1-t)
        for k, a in [(.03, 2.), (-.05, -3.), (.08, 5.), (.3, -7.), (-.2, 9.)]:
            v = np.array([k, -np.tan(np.deg2rad(a))])
            elastic = 2*t[:, None]*[m.stiffness_x_n, m.stiffness_y_n]*v/(1+k)
            slip = np.linalg.norm(elastic/[4600., 3600.], axis=1) > p
            kinetic = np.array([4600., 3600.])*(1-np.array([.2, .1])
                       *np.maximum(0., abs(v)-[.06, .08])/[.34, .17])
            density = np.where(slip[:, None], p[:, None]*v/np.linalg.norm(v/kinetic), elastic)
            row = forces(m, [k], [a], slip_direction=True, tails=self.tails)
            np.testing.assert_allclose(row['force_n'][0], density.mean(axis=0), atol=.03, rtol=0)
            self.assertAlmostEqual(row['mz_per_length_n'][0], np.mean(density[:, 1]*(.5-t)), delta=.012)
            np.testing.assert_allclose(row['force_n'], row['adhesion_n']+row['sliding_n'])
            self.assertLessEqual(np.linalg.norm(row['force_n'][0]/[4600., 3600.]), 1+1e-12)

    def test_fit_boundaries_sparse_tails_and_direction(self):
        for sign in [-1, 1]:
            curve = Axis(np.array([0., .05, .10, .15]), sign*np.array([0., 100., 90., 80.]))
            t = fit_tail(curve, sign)
            np.testing.assert_allclose(t.scale(np.array([0., .05, .1, .15])), [1., 1., .9, .8])
            with self.assertRaises(ValueError):
                t.scale(np.array([.16]))
            with self.assertRaises(ValueError):
                fit_tail(curve, -sign)
            for end in [80., 110.]:
                short = Axis(np.array([0., .05, .1]), sign*np.array([0., 100., end]))
                self.assertEqual(fit_tail(short, sign).loss, 0.)
        with self.assertRaises(ValueError):
            Tail(.05, .2, 1., 4)

    def test_pure_axes_zero_slip_and_direction_ablation(self):
        k, a = [0., .01, -.02, 0., .4], [0., 0., 0., 3., 0.]
        old = forces(self.model, k, a)
        changed = forces(self.model, k, a, slip_direction=True)
        for key in old:
            np.testing.assert_allclose(old[key], changed[key], atol=1e-10)
        new = forces(self.model, k, a, slip_direction=True, tails=self.tails)
        np.testing.assert_allclose(new['force_n'][:-1], old['force_n'][:-1], atol=1e-10)
        self.assertAlmostEqual(new['force_n'][-1, 0], .8*self.model.peak_x_n)
        self.assertEqual(new['mz_per_length_n'][-1], 0.)
        with self.assertRaises(ValueError):
            forces(self.model, [.401], [0.], tails=self.tails)

    def test_same_frame_components_and_combined_holdout(self):
        x, y, test = sweep('LONG', 1), sweep('SIDE', 2), sweep('COMB', 3)
        a = evaluate(x, y, test)
        b = evaluate(x, y, replace(test, fx=test.fx+1000, fy=test.fy-500))
        self.assertEqual(a['brush_v2'], b['brush_v2'])
        self.assertEqual(a['source_rows'], b['source_rows'])
        self.assertNotEqual(a['residuals'], b['residuals'])
        for name, residual in a['residuals'].items():
            self.assertEqual(residual['used'], a['used'])
            self.assertAlmostEqual(np.hypot(residual['along_rmse_n'], residual['across_rmse_n']),
                                   test.load_n*a['errors'][name]['vector_rmse_over_load'])
        z = np.zeros((2, 2))
        empty = resolve_errors(z, z, z)
        self.assertEqual(empty, dict(used=0, along_rmse_n=None, across_rmse_n=None))
        json.dumps(a, allow_nan=False)
