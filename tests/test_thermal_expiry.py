import unittest

import numpy as np

from thermal_expiry import LIMIT, expired


class ExpiryTests(unittest.TestCase):
    def test_boundary_and_partial_transfer(self):
        self.assertAlmostEqual(LIMIT, np.sqrt(.5))
        np.testing.assert_array_equal(expired([0., 0., 0., 1.5], [LIMIT, -.75, .01, 0.]),
                                      [False, True, False, True])

    def test_missing_or_misaligned_is_unsupported(self):
        self.assertTrue(expired([np.nan, 1.], [0., np.inf]).all())
        for values in ([], [[0.]], [0., 1.]):
            with self.assertRaises(ValueError):
                expired(values, [0.])

    def test_shared_offset_cannot_be_seen_by_differencing(self):
        first = np.array([.1, .2, 1.5])
        check = np.array([0., 1., .1])
        np.testing.assert_array_equal(expired(first, check), expired(first+1, check+1))
