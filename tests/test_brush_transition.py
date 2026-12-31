import unittest

import numpy as np

from brush_load import Anchor
from brush_sliding import study as previous
from brush_tire import Brush, Tail, forces
from brush_transition import STARTS, predict, study, weight
from test_brush_combined import fixtures


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.anchor = Anchor(4000,1,Brush(4500,3500,160000,110000),
                             Tail(.05,.25,.2,5),Tail(.08,.20,.1,4))

    def test_monotone_smooth_endpoints(self):
        for start in STARTS.values():
            w = weight(np.linspace(0,1,101),start)
            self.assertEqual((w[0],w[-1]),(1,0))
            self.assertTrue((np.diff(w)<=0).all())
            eps = 1e-6
            self.assertLess((1-weight(start+eps,start))/eps,2e-5)
            self.assertLess(weight(1-eps,start)/eps,2e-5)
        for bad in (-.01,1.01,np.nan):
            with self.assertRaises(ValueError):
                weight(bad,0.)

    def test_dissipative_ellipse_and_full_slide_identity(self):
        a = self.anchor
        k = np.linspace(-.15,.15,151)
        angle = np.full_like(k,2.)
        base = forces(a.brush,k,angle,slip_direction=True,tails=(a.longitudinal,a.lateral))
        s = base['sliding_length_fraction']
        v = np.column_stack((k,-np.tan(np.deg2rad(angle))))
        p = np.column_stack((4500*a.longitudinal.scale(np.hypot(*v.T)),
                             3500*a.lateral.scale(abs(v[:,1]))))
        self.assertTrue(np.any(s==1) and np.any(s<.5))
        for case in STARTS:
            y = predict(a,k,angle,case)
            slide = (y-base['adhesion_n'])/(s*s*(3-2*s))[:,None]
            np.testing.assert_allclose(np.linalg.norm(slide/p,axis=1),1.)
            self.assertTrue(np.all((slide*v).sum(axis=1)>0))
            np.testing.assert_array_equal(y[s==1],predict(a,k,angle,'speed')[s==1])
            np.testing.assert_allclose(predict(a,k,k*0,case),predict(a,k,k*0,'original'),atol=1e-10)
        np.testing.assert_allclose(predict(a,k,angle,'late')[s<.5],predict(a,k,angle,'both')[s<.5])

    def test_lateral_taper_and_reflection(self):
        k = np.array([.025,-.025,.012])
        angle = np.array([.2,.2,2.])
        speed = predict(self.anchor,k,angle,'speed')
        late = predict(self.anchor,k,angle,'late')
        lateral = predict(self.anchor,k,angle,'lateral')
        change = np.linalg.norm(lateral-speed,axis=1)/np.linalg.norm(late-speed,axis=1)
        self.assertTrue(np.all((0<change)&(change<1)))
        self.assertGreater(change[-1],change[0])
        np.testing.assert_allclose(predict(self.anchor,k,-angle,'lateral'),lateral*[1,-1])
        np.testing.assert_array_equal(predict(self.anchor,[0.],[0.],'lateral'),[[0.,0.]])

    def test_common_rows_and_replay(self):
        a,b = previous(fixtures()),study(fixtures())
        self.assertEqual(a['excluded'],b['excluded'])
        self.assertEqual(a['samples'],[r for r in b['samples'] if r['case'] not in STARTS])
        self.assertEqual(sum(r['rows'] for r in b['fold_regions']),len(a['samples'])//4)
        with self.assertRaises(ValueError):
            predict(self.anchor,[.25],[2.],'late')
