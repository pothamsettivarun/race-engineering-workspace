import unittest

import numpy as np

from brush_residuals import decompose, study, summarize
from test_brush_combined import fixtures


class ResidualTests(unittest.TestCase):
    def test_exact_split_rotation_opposition_and_zero(self):
        r=decompose([[3,0],[0,2],[0,-2],[-3,0],[0,0]],[[1,0]]*5)
        np.testing.assert_allclose(r['signed_magnitude_n'],[2,1,1,2,-1])
        np.testing.assert_allclose(r['direction_n2'],[0,4,4,12,0])
        np.testing.assert_allclose(r['total_n2'],[4,5,5,16,1])
        np.testing.assert_allclose(abs(r['angle_deg']),[0,90,90,180,0])
        self.assertFalse(r['valid'][-1])
        with self.assertRaises(ValueError):
            decompose([[1,2]],[[1,np.nan]])

    def test_equal_weight_sweeps_and_folds(self):
        r=dict(run=1,repeat=1,load_n=10,signed_magnitude_n=1,direction_n2=0,total_n2=1,angle_deg=None)
        s=summarize([r]*10+[dict(r,repeat=2),dict(r,run=2,total_n2=9,direction_n2=8,angle_deg=-90)])
        self.assertAlmostEqual(s['vector_rms_over_load']**2,.05)
        self.assertAlmostEqual(s['direction_share'],.8)
        self.assertAlmostEqual(s['mean_abs_angle_deg'],90)
        self.assertEqual(s['undefined_angles'],11)

    def test_replay_support_and_partitions(self):
        data=study(fixtures())
        self.assertEqual(len(data['samples']),8)
        scores=data['summary']
        for split in ('slip_band','region'):
            self.assertEqual(sum(v['rows_with_repeats'] for k,v in scores.items() if k.startswith(split+'=')),8)
        for s in scores.values():
            self.assertAlmostEqual(s['vector_rms_over_load']**2,
                                   s['magnitude_rms_over_load']**2+s['direction_rms_over_load']**2)
