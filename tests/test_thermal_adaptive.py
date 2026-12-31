import unittest

import numpy as np

from thermal_adaptive import redraw,update,protocols


class AdaptiveTests(unittest.TestCase):
    grid = [(1,1,1,1),(2,1,1,1),(2,1,2,1),(1,1,2,1)]

    def test_reset_preserves_other_properties_even_with_permuted_rows(self):
        history = np.array([[.6],[.1],[.1],[.2]])
        np.testing.assert_allclose(redraw(self.grid,history)[:,0],[.35,.35,.15,.15])
        with self.assertRaises(ValueError):
            redraw(self.grid[:-1],history[:-1])

    def test_early_evidence_used_once_and_extreme_shift(self):
        training = np.array([[[0.],[-np.inf]]])
        target = np.log([[1.],[4.]])
        w,p = update(self.grid[:2],training,target,.2)
        np.testing.assert_allclose(w[:,0],[9/13,4/13])
        self.assertAlmostEqual(p[0],5/13)
        w,p = update(self.grid[:2],training,target-10000,.2)
        self.assertAlmostEqual(p[0],5/13)
        target[0] = -np.inf
        w,p = update(self.grid[:2],training,target,.2)
        np.testing.assert_array_equal(w[:,0],[0.,1.])
        self.assertEqual(p[0],1.)
        with self.assertRaises(ValueError):
            update(self.grid[:2],training,np.full_like(target,-np.inf),.2)

    def test_history_cannot_leak_repeated_runs_or_forecasts(self):
        logs = np.zeros((5,4,2))
        pressure = np.ones((4,2,3))
        brake = np.ones((4,2))
        a = protocols(self.grid,logs,pressure,brake)['adaptive_0.1']
        logs[2:4,0] = -500
        b = protocols(self.grid,logs,pressure*7,brake+30)['adaptive_0.1']
        self.assertAlmostEqual(a['diagnostics']['mean_redraw'],.1)
        np.testing.assert_allclose(a['link_w_k'],b['link_w_k'])
        np.testing.assert_allclose(b['pressure_kpa'],7.)
