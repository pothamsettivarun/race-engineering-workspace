"""Brush mechanics checked against independently integrated local bristles."""
from dataclasses import replace
import json
import unittest

import numpy as np

from brush_tire import Brush, fit_brush, forces
from combined_slip import Axis
from test_tire_bench import sweep
from tire_bench import evaluate


class BrushTests(unittest.TestCase):
    model = Brush(4300., 3750., 120000., 84000.)

    def test_local_bristles_and_first_moment(self):
        m = self.model
        # Midpoint quadrature integrates pointwise clipped traction without the
        # closed-form transition location or force integral from the solver.
        t = (np.arange(100000)+.5)/100000
        p = 6*t*(1-t)
        for k, a in [(0.,0.), (.02,0.), (-.01,-2.), (.05,3.), (-.2,7.), (.4,-5.)]:
            row = forces(m, [k], [a])
            elastic = (2*t[:, None])*np.array([m.stiffness_x_n*k,
                                               -m.stiffness_y_n*np.tan(np.deg2rad(a))])/(1+k)
            ratio = np.linalg.norm(elastic/[m.peak_x_n,m.peak_y_n], axis=1)/p
            density = elastic/np.maximum(1.,ratio[:, None])
            np.testing.assert_allclose(row['force_n'][0], density.mean(axis=0), atol=1e-5, rtol=0)
            np.testing.assert_allclose(row['adhesion_n'][0], np.where((ratio <= 1)[:, None],
                                      density, 0.).mean(axis=0), atol=.04, rtol=0)
            self.assertAlmostEqual(row['mz_per_length_n'][0], np.mean(density[:, 1]*(.5-t)), places=5)
            self.assertAlmostEqual(row['sliding_length_fraction'][0], np.mean(ratio > 1), delta=1e-5)

    def test_signed_forces_zero_small_slip_and_full_sliding(self):
        m = self.model
        k = np.array([0., 1e-9, 0., -.999, .5, -.9])
        a = np.array([0., 0., 1e-7, 0., 0., 20.])
        row = forces(m, k, a)
        f = row['force_n']
        np.testing.assert_array_equal(f[0], [0., 0.])
        np.testing.assert_allclose(f[1, 0]/k[1], m.stiffness_x_n, rtol=1e-6)
        np.testing.assert_allclose(f[2, 1]/np.deg2rad(a[2]), -m.stiffness_y_n, rtol=1e-6)
        np.testing.assert_allclose(f[3:5, 0], [-m.peak_x_n, m.peak_x_n])
        np.testing.assert_allclose(row['sliding_length_fraction'][3:], 1.)
        np.testing.assert_allclose(row['mz_per_length_n'][3:], 0.)
        np.testing.assert_allclose(f, row['adhesion_n']+row['sliding_n'])
        radius = np.linalg.norm(f/[m.peak_x_n,m.peak_y_n], axis=1)
        self.assertTrue(np.all(radius <= 1+1e-12))
        self.assertTrue(np.all(f[:,0]*k >= 0))
        self.assertTrue(np.all(f[:,1]*a <= 0))

    def test_noise_free_pure_fits_and_held_out_forces(self):
        m = self.model
        x = np.array([0., .005, .01, .02, .25])
        a = np.array([0., .5, 1., 3., 12.])
        y = Axis(np.tan(np.deg2rad(a)), forces(m, np.zeros_like(a), a)['force_n'][:,1])
        for sign in (-1, 1):
            curve = Axis(x, forces(m, sign*x, np.zeros_like(x))['force_n'][:,0])
            model = fit_brush(curve, y, sign)
            np.testing.assert_allclose(list(vars(model).values()), list(vars(m).values()))
        pure, side, test = sweep('LONG', 1), sweep('SIDE', 2), sweep('COMB', 3)
        before = evaluate(pure, side, test)
        after = evaluate(pure, side, replace(test, fx=test.fx-400, fy=test.fy+1000))
        self.assertEqual(before['brush'], after['brush'])
        self.assertNotEqual(before['errors']['brush'], after['errors']['brush'])
        json.dumps(before, allow_nan=False)

    def test_saturation_boundary_and_invalid_inputs(self):
        m = self.model
        k = 3*m.peak_x_n/(m.stiffness_x_n-3*m.peak_x_n)
        row = forces(m, [k-1e-6, k, k+1e-6], [0.]*3)
        np.testing.assert_allclose(row['force_n'][:,0], m.peak_x_n, atol=1e-6, rtol=0)
        self.assertLess(row['sliding_length_fraction'][0], 1.)
        for slip, a in [([-1.],[0.]), ([0.],[90.]), ([np.nan],[1.]), ([1.,2.],[1.])]:
            with self.assertRaises(ValueError):
                forces(m, slip, a)
        for value in [0., -1., np.inf]:
            with self.assertRaises(ValueError):
                replace(m, peak_y_n=value)
        short = Axis(np.array([0., .05, .1]), np.array([0., 400., 800.]))
        with self.assertRaises(ValueError):
            fit_brush(short, short, 1)
