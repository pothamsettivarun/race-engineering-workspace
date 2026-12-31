from dataclasses import replace
import unittest

import numpy as np

from brush_braking import score, study, support, virtual
from brush_load import Anchor
from brush_tire import Brush, Tail
from brush_transition import predict
from test_brush_combined import fixtures


class BrakingTests(unittest.TestCase):
    def setUp(self):
        self.low = Anchor(4000,-1,Brush(4600,3600,150000,110000),
                          Tail(.06,.2,.15,4),Tail(.07,.16,.1,4))
        self.high = replace(self.low,load_n=6000,brush=Brush(6100,5000,190000,130000))

    def test_support_excludes_zero_crossing_and_tail(self):
        short = replace(self.high,longitudinal=Tail(.05,.08,.1,3))
        keep = support([self.low,short],np.array([-.01,-.001,-.079,-.04]),np.array([1.,1.,1.,.05]))
        np.testing.assert_array_equal(keep,[True,False,False,False])
        with self.assertRaises(ValueError):
            support([replace(short,direction=1)],np.array([.01]),np.array([1.]))

    def test_nominal_replay_and_virtual_grid(self):
        k,a = np.array([-.02,-.03]),np.array([2.,3.])
        y = predict(self.low,k,a,'speed')
        rows = score(self.low,k,a,y)
        self.assertEqual(len(rows),9)
        self.assertEqual(rows[0]['speed']['vector_rms_over_load'],0.)
        self.assertGreater(rows[0]['delta'],0.)
        v = virtual(self.low,self.high)
        self.assertEqual((len(v['slip']),v['tail_load_n']),(40,4000))
        self.assertGreater(max(v['difference_n']),0)

    def test_paired_sweep(self):
        x,y,u,v,t = fixtures()
        def brake(s):
            return replace(s,direction=-1,slip=-s.slip[::-1],fx=-s.fx[::-1])
        rows = study([brake(x),y,brake(u),v,brake(t)])
        a,b = rows['folds']
        self.assertEqual(a['source_rows'],b['source_rows'])
        self.assertNotEqual(a['sources'],b['sources'])
        self.assertEqual(rows['virtual'],[])
