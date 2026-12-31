import unittest

import numpy as np

from thermal_dependencies import TARGETS, scenarios, trial
from thermal_robustness import CORNERS, compare, freeze


class RobustnessTests(unittest.TestCase):
    def test_interior_is_mixture_of_four_corners(self):
        def weights(x,y):
            return np.array([r['weight'] for r in scenarios(x,y)])
        for x,y in [(.4,-.2),(-.8,.8),(0.,0.)]:
            w = weights(x,y)
            mixed = sum(weights(a,b)*(1+x/a)*(1+y/b)/4 for a,b in CORNERS)
            np.testing.assert_allclose(w,mixed,atol=1e-15)
        with self.assertRaises(ValueError):
            scenarios(.1,float('nan'))

    def test_max_per_target_frozen_before_evaluation(self):
        def row(i):
            return {m:{k:dict(score=(i if j else 10-i),mean_sd=2.) for j,k in enumerate(TARGETS)}
                    for m in ('independent','dependent')}
        batches = {pair:[row(i)]*9 for i,pair in enumerate(CORNERS,1)}
        f = freeze(batches)
        self.assertEqual(f['robust']['rank'],9)
        for mode in ('independent','dependent'):
            self.assertEqual(f['robust']['multipliers'][mode],dict(gas_k=9,bias_kpa=4,pressure_trace_kpa=4))
        scores = compare([row(1),row(4),row(5)],f)
        self.assertEqual(scores['matched']['dependent']['gas_k']['covered'],2)
        self.assertEqual(scores['robust']['dependent']['gas_k']['covered'],3)
        self.assertEqual(scores['robust']['dependent']['pressure_trace_kpa']['covered'],2)
        self.assertEqual(scores['robust']['dependent']['gas_k']['mean_half_width'],18.)
        self.assertEqual(f,freeze(batches))
        batches[CORNERS[0]].append(row(5))
        with self.assertRaises(ValueError):
            freeze(batches)
        del batches[CORNERS[0]]
        with self.assertRaises(ValueError):
            freeze(batches)

    def test_equal_correlations_reproduce_t6_capture(self):
        self.assertEqual(trial((7,.8)),trial((7,.8,.8)))
