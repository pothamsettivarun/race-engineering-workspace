import unittest

import numpy as np

from brush_load import Anchor
from brush_tire import Brush,Tail
from brush_recovery25 import COMMANDS, GRID, HELD, PAIRS, TRUTH, bank, recover


class RecoveryTests(unittest.TestCase):
    def test_commands_and_parameters_held_out(self):
        self.assertEqual(len(set(map(tuple,COMMANDS))),len(COMMANDS))
        for ids in PAIRS.values():
            self.assertFalse(set(ids)&set(HELD))
        self.assertFalse(set(map(tuple,TRUTH))&set(map(tuple,GRID)))

    def test_nonlinear_recovery_noiseless_and_offset_order(self):
        a = Anchor(4000,-1,Brush(4600,3600,150000,110000),
                   Tail(.06,.2,.15,4),Tail(.07,.16,.1,4))
        rows = np.array([[0,0],[.08,-.1],[-.1,.08]])
        table = bank(a,'gated',rows,[(0,0),(.001,.1)])
        train = table[:,0,PAIRS['v24_equal']]
        np.testing.assert_array_equal(recover(train,train[::-1],[1,1]),[2,1,0])
        self.assertFalse(np.allclose(table[:,0],table[:,1]))
        with self.assertRaises(ValueError):
            recover(train,table[:,0,HELD],[1,1])

    def test_weighted_inverse_matches_direct_residuals(self):
        rng = np.random.default_rng(12)
        table = rng.normal(size=(21,2,2))
        obs = rng.normal(size=(5,4,2,2))
        sd = np.array([.005,.01])
        expected = np.sum(((obs[:,:,None]-table)/sd)**2,axis=(-1,-2)).argmin(axis=2)
        np.testing.assert_array_equal(recover(table,obs,sd),expected)
        with self.assertRaises(ValueError):
            recover(table,obs,[0,1])
