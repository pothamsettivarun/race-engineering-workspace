from itertools import product
from statistics import median
import unittest

from setup_validation import _span, sensitivity, compatible


def events(values):
    return [dict(order=order,provisional=dict(pairs=[dict(delta_s=v) for v in vs],median_s=median(vs)))
            for order,vs in zip(('AA','AA','AB','BA'),values)]


class ValidationTests(unittest.TestCase):
    def test_range_matches_every_deletion(self):
        for n in (3,4,5):
            for seq in product((-1,0,2),repeat=n):
                centers = [median(seq[:i]+seq[i+1:]) for i in range(n)]
                self.assertEqual(_span(seq,2),[min(centers),max(centers)])
        self.assertIsNone(_span([1,2],2))

    def test_direction_drift_and_fragility(self):
        def check(x,y):
            return sensitivity(events([[.04]*3,[-.03]*3,x,y]),'provisional',2)
        for sign in (-1,1):
            y = [sign*.1]*3
            r = check([sign*.2]*3,y)
            self.assertEqual(r['status'],'separated')
            self.assertAlmostEqual(r['deletion_margin_s'],.06)
            self.assertEqual(check([sign*.04]*3,y)['status'],'within_drift')
            self.assertEqual(check([-sign*.2]*3,y)['status'],'mixed_direction')
            self.assertEqual(check([sign*.2]*2,y)['status'],'at_minimum')
            self.assertEqual(check([0]*3,y)['status'],'zero_contrast')
            self.assertEqual(check([sign*.2,sign*.2,-sign*.3],y)['status'],'pair_sensitive')
        rows = events([[.1]*3]*4)
        rows[2]['provisional']=dict(pairs=[],median_s=None)
        self.assertEqual(sensitivity(rows,'provisional',2)['status'],'insufficient')

    def test_equal_drift_at_even_sample_rounding_boundary(self):
        rows=events([[.15]*3,[0]*3,[.1,.2],[.3]*3])
        result=sensitivity(rows,'provisional',2)
        self.assertEqual(result['status'],'within_drift')
        self.assertEqual(result['smaller_margin_s'],0)

    def test_plan_controls(self):
        a = dict(setting='',baseline={'wing':4},scope=['car'],minimum=2,protocol={})
        b = dict(a,setting='wing')
        self.assertTrue(compatible(a,b))
        for change in [dict(baseline={'wing':5}),dict(scope=['other']),dict(minimum=3),
                       dict(protocol={'version':2}),dict(setting='')]:
            self.assertFalse(compatible(a,dict(b,**change)))
