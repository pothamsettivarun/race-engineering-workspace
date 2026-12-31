from dataclasses import replace
import unittest

import numpy as np

from brush_load import Anchor
from brush_sliding import CASES, predict, study
from brush_tire import Brush, Tail
from test_brush_combined import fixtures


class SlidingTests(unittest.TestCase):
    def setUp(self):
        self.anchor = Anchor(4000,1,Brush(4500,3500,160000,110000),
                             Tail(.05,.25,.2,5),Tail(.08,.20,.1,4))

    def test_pure_axes_zero_and_support(self):
        k,a = np.array([0.,.1,0.,-.18]),np.array([0.,0.,6.,0.])
        base = predict(self.anchor,k,a,'original')
        for c in CASES:
            np.testing.assert_allclose(predict(self.anchor,k,a,c),base,atol=1e-10)
        with self.assertRaises(ValueError):
            predict(self.anchor,[.25],[1.],'speed')
        with self.assertRaises(ValueError):
            predict(self.anchor,k,a,'other')

    def test_maximum_work_and_ellipse_in_full_sliding(self):
        k,a = np.array([.16,-.16]),np.array([5.,-5.])
        v = np.column_stack((k,-np.tan(np.deg2rad(a))))
        p = np.column_stack((4500*self.anchor.longitudinal.scale(abs(k)),
                             3500*self.anchor.lateral.scale(abs(v[:,1]))))
        f = predict(self.anchor,k,a,'dissipation')
        np.testing.assert_allclose(np.sum((f/p)**2,axis=1),1.)
        np.testing.assert_allclose(np.sum(f*v,axis=1),np.linalg.norm(v*p,axis=1))
        self.assertTrue(np.all(np.sum((f-predict(self.anchor,k,a,'original'))*v,axis=1)>0))
        self.assertLess(predict(self.anchor,k,a,'speed')[0,0],predict(self.anchor,k,a,'original')[0,0])

    def test_paired_support_and_no_target_leakage(self):
        data = fixtures()
        first = study(data)
        self.assertEqual(first['excluded'],[dict(run=5,source_row=4)])
        self.assertEqual({r['rows_with_repeats'] for r in first['summary']['all'].values()},{6})
        data[-1] = replace(data[-1],fy=data[-1].fy+1500)
        second = study(data[::-1])
        self.assertNotEqual(first['summary'],second['summary'])
        self.assertEqual([r['force_n'] for r in first['samples']],[r['force_n'] for r in second['samples']])
