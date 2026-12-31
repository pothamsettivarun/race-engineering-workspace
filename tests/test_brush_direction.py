from dataclasses import replace
import unittest

import numpy as np

from brush_direction import CASES, predict, transfer
from brush_load import Anchor
from brush_tire import Brush, Tail, forces


class DirectionTests(unittest.TestCase):
    def setUp(self):
        self.a = Anchor(4000,-1,Brush(4600,3600,150000,110000),
                        Tail(.06,.2,.15,4),Tail(.07,.16,.1,4))

    def test_fixed_limits_and_work(self):
        a = self.a
        k = np.linspace(-.14,0.,200)
        angle = np.full_like(k,1.)
        full = forces(a.brush,k,angle)['sliding_length_fraction']==1
        self.assertTrue(full.any())
        speed = predict(a,k,angle,'speed')
        for law in ('demand','gated'):
            f = predict(a,k,angle,law)
            np.testing.assert_array_equal(f[full],speed[full])
            np.testing.assert_allclose(predict(a,k,-angle,law),f*[1,-1])
            np.testing.assert_allclose(predict(a,k,k*0,law),predict(a,k,k*0,'speed'))
            self.assertTrue(np.all(f[:,0]*k-f[:,1]*np.tan(np.deg2rad(angle))>0))
            with self.assertRaises(ValueError):
                predict(a,np.array([-.22]),np.array([1.]),law)

    def test_gate_only_damps_small_demands(self):
        k = np.array([-.02])
        for angle in (1.,4.):
            speed,demand,gated = [predict(self.a,k,np.array([angle]),l) for l in ('speed','demand','gated')]
            if angle==1.:
                self.assertLess(np.linalg.norm(gated-speed),np.linalg.norm(demand-speed))
            else:
                np.testing.assert_array_equal(gated,demand)
        # Equal stiffness per peak gives the unnormalized V20 velocity share.
        a = replace(self.a,brush=Brush(4000,3000,120000,90000))
        np.testing.assert_allclose(predict(a,k,k*50,'demand'),predict(a,k,k*50,'lateral'))

    def test_selection_does_not_use_other_load(self):
        folds = [dict(load_n=load,angle=angle,repeat=rep,
                      scores=[{c:dict(rms=float(c!=winner)) for c in CASES}])
                 for load,winner in [(4000,'gated'),(6000,'speed')] for angle in (1,5) for rep in (1,2)]
        self.assertEqual([r['selected'] for r in transfer(folds)],['gated','speed'])
        with self.assertRaises(ValueError):
            transfer(folds[:-1])
