"""Independent signed bands and numerical diagnostics on synthetic curves."""
import json
import unittest

import numpy as np

from brush_convergence import assess, bands, compare_bands
from brush_identification import _predict, identify
import test_brush_identification as fixture


class ConvergenceTests(unittest.TestCase):
    def test_central_ranks_and_frozen_limits(self):
        errors = np.arange(93.)[:, None]-40
        lo, hi, rank = bands(errors[::-1])
        self.assertEqual((lo[0],hi[0],rank),(-39,51,2))
        result = assess(np.array([[-40.],[-39.],[51.],[52.]]), lo, hi)
        self.assertEqual(result['fraction'], [.5])
        self.assertEqual(result['mean_width'], [90.])
        with self.assertRaises(ValueError):
            bands(errors[:38])
        with self.assertRaises(ValueError):
            assess(errors, hi, lo)
        self.assertEqual(compare_bands([dict(blocked='stalled')]*96, [], None, None)['status'],'insufficient')

    def test_temporal_samples_share_one_draw(self):
        x = np.array([[[0.,3.]]*5, [[3.,3.]]*5])
        out = assess(x,np.zeros((5,2)),np.ones((5,2)))
        self.assertEqual(out['mc_se'], [.5,0.])
        with self.assertRaises(ValueError):
            assess(x, np.zeros(2), np.ones(2))

    def test_fixed_grid_and_optional_trace(self):
        f = fixture.IdentificationTests
        f.setUpClass()
        runs = [dict(r, fit_steps=2*_predict(f.bank,f.truth,r)[1]) for r in f.training]
        trace = []
        fit = identify(f.bank,runs,f.start,trace=trace,probe=1e-4)
        self.assertTrue(fit['interior_solution'])
        self.assertGreater(trace[0]['scaled_gradient'],0)
        json.dumps(trace,allow_nan=False)
        with self.assertRaises(ValueError):
            identify(f.bank,runs,f.start,probe=0)
        with self.assertRaisesRegex(ValueError,'insufficient'):
            _predict(f.bank,f.truth,dict(runs[0],fit_steps=np.ones_like(runs[0]['fit_steps'])))
