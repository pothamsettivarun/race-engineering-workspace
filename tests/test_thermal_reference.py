import unittest

import numpy as np

from thermal_reference import PAIRS, SIGMA, corrections, reference


class ReferenceTests(unittest.TestCase):
    def test_common_offsets_cancel_and_readings_are_paired(self):
        errors = np.ones((2,PAIRS,2))
        errors[0,0,1] += 1.
        obs = reference(np.array([1.5,-1.5]),errors)
        np.testing.assert_allclose(obs,[1.5+1/PAIRS,-1.5])

    def test_hypotheses_reproduce_reference_variance(self):
        values = np.array([0.,1.2,3.])
        x = corrections(values)
        np.testing.assert_allclose(x.mean(axis=0),values,atol=1e-15)
        np.testing.assert_allclose(x.var(axis=0),2*SIGMA**2/PAIRS)

    def test_reject_partial_or_invalid_reference(self):
        with self.assertRaises(ValueError):
            reference(np.array([0.]),np.zeros((1,PAIRS-1,2)))
        with self.assertRaises(ValueError):
            reference(np.array([np.nan]),np.zeros((1,PAIRS,2)))
