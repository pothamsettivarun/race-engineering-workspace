import unittest

import numpy as np

from brush_direction import predict
from brush_load import Anchor
from brush_sensitivity23 import design, perturb, sensitivities
from brush_tire import Brush,Tail


class SensitivityTests(unittest.TestCase):
    def setUp(self):
        self.a = Anchor(4000,-1,Brush(4600,3600,150000,110000),
                        Tail(.06,.2,.15,4),Tail(.07,.16,.1,4))

    def test_scale_axes_are_independent(self):
        a = self.a
        b = perturb(a,.95,1.05)
        self.assertAlmostEqual(b.brush.stiffness_y_n,104500.)
        self.assertAlmostEqual(b.brush.peak_y_n,3780.)
        self.assertEqual(b.longitudinal,a.longitudinal)
        self.assertEqual(b.lateral,a.lateral)
        self.assertEqual(b.brush.stiffness_x_n,a.brush.stiffness_x_n)
        self.assertEqual(perturb(a,1.,1.),a)
        with self.assertRaises(ValueError):
            perturb(a,0.,1.)

    def test_pure_braking_is_invariant(self):
        k = np.array([-.01,-.03,-.08])
        for law in ('speed','lateral','gated','demand'):
            np.testing.assert_allclose(sensitivities(self.a,k,k*0,law),0.,atol=1e-12)
            y = predict(self.a,k,k*0,law)
            np.testing.assert_allclose(y,predict(perturb(self.a,1.05,.95),k,k*0,law))

    def test_design_score_replays_weakest_direction(self):
        result = design([self.a])
        self.assertEqual(result['pairs'],276)
        k,a = [np.array([c[key] for c in result['commands']]) for key in ('slip','angle_deg')]
        scores = []
        for law in ('speed','lateral','demand','gated'):
            j = sensitivities(self.a,k,a,law).reshape(4,2)
            scores.append(np.sqrt(np.linalg.eigvalsh(j.T@j)[0]))
        self.assertAlmostEqual(min(scores),result['min_singular'])
        self.assertGreater(result['min_singular'],result['median_pair_min'])
