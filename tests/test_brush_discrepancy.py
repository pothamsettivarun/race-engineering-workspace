from dataclasses import replace
import unittest

import numpy as np

from brush_discrepancy import GROUPS, decompose, diagnose, hybrid
from brush_dynamic import Bank
from brush_sensor import Channel
from brush_transfer import maneuvers, reference
from test_brush_load import archive


class DiscrepancyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = Bank.from_sweeps(archive(),1)[0]
        low,mid,high = cls.a.pairs
        p = mid[1]
        other = replace(p,brush=replace(p.brush,stiffness_x_n=p.brush.stiffness_x_n*.8))
        cls.b = Bank((low,(mid[0],other),high))

    def test_interactions_are_shared_on_signed_traces(self):
        v = np.array([1.,-3.])
        out = decompose([v*(bool(m&1)+6*bool((m&3)==3)+9*(m==7)) for m in range(8)])
        np.testing.assert_allclose(list(out.values()),np.outer([7,6,3],v))

    def test_branch_guard(self):
        self.assertEqual(hybrid(self.a,self.b,GROUPS),self.b)
        self.assertEqual(hybrid(self.a,self.b,['stiffness_x'],(2000,-1)),self.a)
        with self.assertRaises(ValueError):
            hybrid(self.a,self.b,['lateral'],(2000,1))
        with self.assertRaises(ValueError):
            hybrid(self.a,Bank(self.b.pairs[1:]),GROUPS)

    def test_single_signed_swap_and_load_controls(self):
        pair = (Channel(1,2),Channel(.5,1))
        for name in ('corner_exit','trail_brake'):
            run = maneuvers()[name]
            r = diagnose(self.a,self.b,run,pair,30.)
            expected = reference(self.b,run,pair,30.)-reference(self.a,run,pair,30.)
            np.testing.assert_allclose(r['delta_n'],expected)
            np.testing.assert_allclose(r['contributions_n']['stiffness_x'],expected,atol=1e-8)
            self.assertEqual(r['omitted_anchor_controls'][0]['delta_rms_n'],[0,0])
            self.assertEqual(r['stiffness_probes'][3]['remaining_after_restore_rms_n'],[0,0])
            self.assertEqual(r['fixed_load_controls'][0]['delta_rms_n'],[0,0])
            if name=='corner_exit':
                self.assertGreater(r['delta_rms_n'][0],1.)
            else:
                self.assertLess(r['delta_rms_n'][0],.001)
