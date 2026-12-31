import unittest

import numpy as np

from brush_identify26 import BASE,POOL,TEST,identify,select


class LawTests(unittest.TestCase):
    def test_held_set_is_disjoint(self):
        rows = np.vstack([BASE,POOL,TEST])
        self.assertEqual(len(POOL),19)
        self.assertEqual(len(np.unique(rows,axis=0)),24)

    def test_profile_matches_exhaustive_residual_and_detects_ties(self):
        rng = np.random.default_rng(45)
        table = rng.normal(size=(4,13,3,2))
        readings = rng.normal(size=(6,3,2))
        sd = [.005,.01]
        laws,indices,tied = identify(table,readings,sd)
        for i,y in enumerate(readings):
            error = np.sum(((table-y)/sd)**2,axis=(-1,-2))
            self.assertEqual((laws[i],indices[i]),np.unravel_index(error.argmin(),error.shape))
        self.assertFalse(tied.any())
        table[:] = table[0]
        self.assertTrue(identify(table,readings,sd)[2].all())
        with self.assertRaises(ValueError):
            identify(table,readings,[-1,1])

    def test_robust_choice_ignores_held_force_and_baseline(self):
        groups = {k:[dict(correct=x,param_mse=y,force_mse=1-y) for x,y in zip(values,[0,.1,.6,.2])]
                  for k,values in enumerate([[1,.8,.7,.7],[1,.4,.7,.7]])}
        self.assertEqual(select(groups),3)
