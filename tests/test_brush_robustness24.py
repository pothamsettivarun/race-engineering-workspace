import unittest

import numpy as np

from brush_robustness24 import evaluate,propagate
from brush_load import Anchor
from brush_tire import Brush,Tail


class RobustnessTests(unittest.TestCase):
    def test_two_identical_readings_and_common_bias(self):
        j = np.vstack([np.eye(2)]*2)
        delta = np.array([[0,0,0,0],[3,4,3,4]])
        np.testing.assert_allclose(propagate(j,delta,[1,2]),np.sqrt([2.5,27.5]))
        with self.assertRaises(ValueError):
            propagate(j,delta,[0,1])
        j[:,0] = j[:,1]
        self.assertTrue(np.isinf(propagate(j,delta,[1,1])).all())

    def test_covariance_matches_enumerated_noise(self):
        from itertools import product
        j = np.array([[1.,3],[2,0],[1,-1],[4,2]])
        sd = np.tile([.03,.09],2)
        shift = np.array([.02,-.07,0.,.03])
        errors = np.array(list(product((-1,1),repeat=4)))+shift/sd
        samples = np.linalg.lstsq(j/sd[:,None],errors.T,rcond=None)[0]
        expected = np.sqrt(np.mean(np.sum(samples**2,axis=0)))
        self.assertAlmostEqual(propagate(j,shift[None],sd[:2])[0],expected)

    def test_offset_sets_are_nested(self):
        a = Anchor(4000,-1,Brush(4600,3600,150000,110000),
                   Tail(.06,.2,.15,4),Tail(.07,.16,.1,4))
        rows = evaluate([a])['results']
        self.assertEqual(len(rows),24)
        for i in range(0,len(rows),3):
            values = [r['worst_rms'] for r in rows[i:i+3]]
            self.assertEqual(values,sorted(values))
            self.assertTrue(all(r['worst_rms']<=r['v23_rms'] for r in rows[i:i+3]))
