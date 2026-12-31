import unittest

import numpy as np

from thermal_dependencies import TARGETS, calibrate, evaluate, scenarios, trial


class DependencyTests(unittest.TestCase):
    def test_same_marginals_and_specified_dependence(self):
        for rho in (-.8,0,.8):
            rows=scenarios(rho)
            weights=np.array([r['weight'] for r in rows])
            signs=np.array([[int(i) for i in r['name'].split('/')] for r in rows])
            self.assertAlmostEqual(weights.sum(),1.)
            np.testing.assert_allclose(weights@signs,0,atol=1e-12)
            cov=signs.T@(weights[:,None]*signs)
            np.testing.assert_allclose(cov,[[1,rho,0,0],[rho,1,0,0],[0,0,1,rho],[0,0,rho,1]],atol=1e-12)
        with self.assertRaises(ValueError):
            scenarios(1.)

    def test_rank_and_independent_evaluation(self):
        def row(v):
            return {m:{k:dict(score=v,mean_sd=.5) for k in TARGETS} for m in ('independent','dependent')}
        frozen=calibrate([row(i) for i in range(1,97)])
        self.assertEqual(frozen['rank'],88)
        scored=evaluate([row(1),row(88),row(89)],frozen)
        v=scored['dependent']['pressure_trace_kpa']
        self.assertEqual(v['covered'],2)
        self.assertEqual(v['mean_half_width'],44.)
        self.assertEqual(frozen['multipliers']['independent']['bias_kpa'],88)
        for bad in [[row(2)]*8,[row(np.nan)]*10]:
            with self.assertRaises(ValueError):
                calibrate(bad)

    def test_near_stationary_calibration_capture(self):
        # Capture 35 stalled at a 1.22e-7 log step with strict loss comparisons.
        seed=np.random.SeedSequence(18006).spawn(3)[0].spawn(96)[34]
        record=trial((seed,.8))
        for k in TARGETS:
            self.assertGreater(record['dependent'][k]['mean_sd'],0.)
            self.assertTrue(np.isfinite(record['independent'][k]['score']))
