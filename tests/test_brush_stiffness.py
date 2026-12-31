import unittest

import numpy as np

from brush_stiffness import check, fit
from brush_tire import _stiffness
from combined_slip import Axis


def synthetic(sign,offset=0.):
    x = np.array([0.,.005,.0113,.02,.03,.1])
    d = 180000*x/(1+sign*x)
    return Axis(x,offset+sign*4000*(1-np.maximum(0,1-d/12000)**3))


class StiffnessTests(unittest.TestCase):
    def test_both_directions_and_zero(self):
        for sign in (-1,1):
            for offset in (0.,-150.,100.):
                curve = synthetic(sign,offset)
                model = fit(curve,sign,zero=True)
                self.assertAlmostEqual(model['stiffness_n'],180000)
                self.assertAlmostEqual(check(model,curve)['rmse_n'],0)
                self.assertAlmostEqual(fit(curve,sign)['stiffness_n'],_stiffness(curve,sign,True))

    def test_support_held_fixed_and_deletion(self):
        curve = synthetic(1)
        rows = [fit(curve,1,origin=x) for x in (-.001,0.,.001)]
        self.assertEqual([len(m['points']) for m in rows],[3]*3)
        self.assertLess(rows[0]['stiffness_n'],rows[2]['stiffness_n'])
        self.assertAlmostEqual(sum(p['leverage'] for p in rows[1]['points']),1.)
        for p in rows[1]['points']:
            self.assertAlmostEqual(p['remaining_stiffness_n'],180000)
        self.assertIsNone(fit(curve,1,.012)['points'][0]['remaining_stiffness_n'])
        for args in [(1,.005),(1,.02,False,.005),(1,.02,False,np.nan),(-1,)]:
            with self.assertRaises(ValueError):
                fit(curve,*args)

    def test_other_repeat_does_not_rezero_itself(self):
        model = fit(synthetic(1,150),1,zero=True)
        score = check(model,synthetic(1,-100))
        self.assertEqual(score['samples'],4)
        self.assertAlmostEqual(score['rmse_n'],250)
        self.assertAlmostEqual(score['bias_n'],250)
