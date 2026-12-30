"""Shared calibration reference, paired coverage and rejection accounting."""
import unittest

import numpy as np

from brush_calibration import calibrate
from brush_coverage import bench, coverage, summarize, widths
from brush_sensor import Channel
from brush_uncertainty import _common


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.pair = (Channel(1, 1.5, 40), Channel(2, 3, 20))

    def test_hidden_bias_passes_marker_checks(self):
        clean = calibrate(bench(self.pair), 15., .01)
        shifted = calibrate(bench(self.pair, common=(50., 3.)), 15., .01)
        for axis in ('fx', 'fy'):
            self.assertFalse(shifted[axis]['flags'])
            for k, step in [('delay_ms', .05), ('drift_ppm', 3.), ('filter_ms', 0.)]:
                self.assertAlmostEqual(shifted[axis]['channel'][k]-clean[axis]['channel'][k], step)

    def test_clock_moves_both_axes(self):
        modes = list(_common(self.pair, 50, 3))
        self.assertEqual(len(modes), 2)
        for i, c in enumerate(self.pair):
            self.assertAlmostEqual(modes[0][2][0][i].delay_ms, c.delay_ms-.05)
            self.assertAlmostEqual(modes[1][2][1][i].drift_ppm, c.drift_ppm+3.)
        self.assertFalse(list(_common(self.pair, 0, 0)))
        with self.assertRaises(ValueError):
            list(_common(self.pair, -1, 0))

    def test_coverage_uses_whole_trials_and_inclusive_boundary(self):
        errors = np.array([[[1.,0.]]*10, [[2.,1.96]]*10])
        c = coverage(errors, np.ones((10,2)))
        np.testing.assert_allclose(c['1.0']['fraction'], [.5,.5])
        np.testing.assert_allclose(c['1.0']['mc_se'], [.5,.5])
        self.assertEqual(c['1.96']['fraction'], [.5,1.])
        blocked = summarize([dict(blocked='lost'),dict(blocked='lost')], None, None)
        self.assertEqual(blocked['status'], 'insufficient')
        self.assertEqual(blocked['blocked'], {'lost':2})

    def test_independent_and_shared_widths(self):
        budget = dict(parameter_sd=dict(force_noise=[3.],combined=[13.]),
                      effects=dict(fx_offset=dict(parameter_shift=[4.]),shared_rate=dict(parameter_shift=[12.])))
        self.assertEqual(widths(budget, 'parameter_sd')['independent'][0], 5.)
        self.assertEqual(widths(budget, 'parameter_sd')['joint'][0], 13.)
