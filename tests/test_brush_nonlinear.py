"""Independent low-slip solution, nonlinear limits and V6 experiment isolation."""
from dataclasses import replace
import json
import unittest

import numpy as np

from brush_dynamic import Bank
from brush_nonlinear import Carcass, Deflection, _stage_force, replay
from brush_tire import Tail
from brush_transient import Relaxation, _response
from nonlinear_study import study
from test_brush_load import archive


class NonlinearTests(unittest.TestCase):
    model = Carcass(.08, 300000., 180000., .01)

    @classmethod
    def setUpClass(cls):
        cls.bank = Bank.from_sweeps(archive(), 1)[0]

    def inputs(self):
        return dict(dt_s=[.004, .01, .02, .01, .04], speed_mps=[20, 16, 21, 18, 20],
                    kappa=[.02, .02, -.02, -.02, 0.], angle_deg=[1., 1., -1., .5, 0.],
                    load_n=[1250, 2000, 3000, 4000, 2000])

    def test_stage_forces_match_vector_brush_through_sliding_and_tails(self):
        tail = Tail(.06, .25, .25, 5)
        pair = [replace(p, longitudinal=tail, lateral=tail) for p in self.bank.pairs[-1]]
        rng = np.random.default_rng(21)
        k, y = rng.uniform(-.24, .24, (2, 200))
        k[:3], y[:3] = [0., -.06, .06], [0., .06, 0.]
        vector = _response(*pair, k, y)
        self.assertEqual(vector['sliding_length_fraction'].max(), 1.)
        scalar = [_stage_force(pair, x, t) for x, t in zip(k, y)]
        np.testing.assert_allclose(scalar, vector['force_n']*[1, -1], atol=1e-10)

    def test_tiny_step_matches_exact_two_state_linearization(self):
        a, tau, v, t, step = .08, .01, 20., .013, 1e-10
        b = self.bank.pairs[-1][1].brush
        for axis, (stiffness, c) in enumerate([(b.stiffness_x_n, 300000.), (b.stiffness_y_n, 180000.)]):
            ratio = stiffness/c
            matrix = np.array([[-v/a-ratio/(tau*a), 1/(tau*a)], [ratio/tau, -1/tau]])
            eig, basis = np.linalg.eig(matrix)
            steady = np.array([1., ratio])
            exact = steady-basis@(np.exp(eig*t)*np.linalg.solve(basis, steady))
            inputs = dict(dt_s=[t], speed_mps=[v], load_n=[4000.], kappa=[step if not axis else 0.],
                          angle_deg=[np.rad2deg(step) if axis else 0.])
            _, end = replay(self.bank, self.model, inputs, refinement=4)
            result = (end.tangent, end.y_m) if axis else (end.kappa, end.x_m)
            np.testing.assert_allclose(np.array(result)/step, exact, rtol=1e-7)

    def test_convergence_sign_and_chunking(self):
        x = self.inputs()
        coarse, end = replay(self.bank, self.model, x)
        fine = replay(self.bank, self.model, x, refinement=2)[0]['force_n']
        finer = replay(self.bank, self.model, x, refinement=4)[0]['force_n']
        self.assertLess(np.max(abs(fine-finer)), np.max(abs(coarse['force_n']-fine)))
        self.assertLess(np.max(abs(fine-finer)), .01)
        state = Deflection()
        for i, force in enumerate(coarse['force_n']):
            part = {k: v[i:i+1] for k, v in x.items()}
            trace, state = replay(self.bank, self.model, part, initial=state)
            np.testing.assert_array_equal(trace['force_n'][0], force)
        self.assertEqual(state, end)
        self.assertGreater(coarse['deflection_x_m'][0], 0)
        self.assertGreater(coarse['deflection_y_m'][0], 0)
        self.assertLess(coarse['force_n'][0, 1], 0)

    def test_settled_deflection_and_amplitude_dependence(self):
        shares = []
        for angle in (.1, 3.):
            x = dict(dt_s=[.01, .6, 1.4], speed_mps=[20.]*3, kappa=[0.]*3,
                     angle_deg=[angle]*3, load_n=[4000.]*3)
            trace, end = replay(self.bank, self.model, x)
            forces = trace['force_n']
            self.assertGreater(abs(forces[1, 1]), abs(forces[0, 1]))
            np.testing.assert_allclose(forces[-1], trace['steady_force_n'][-1], rtol=1e-6)
            self.assertAlmostEqual(end.y_m, -forces[-1, 1]/self.model.stiffness_y_n_m)
            self.assertEqual(end.x_m, 0.)
            shares.append(forces[0, 1]/forces[-1, 1])
        self.assertGreater(shares[1], shares[0])

    def test_scores_only_and_invalid_cases(self):
        x = self.inputs()
        lengths = Relaxation(.4, .6)
        a = study(archive(), x, 1, self.model, lengths)
        b = study(archive(), dict(x, fx_n=[1.]*5, fy_n=[-2.]*5), 1, self.model, lengths)
        self.assertEqual(a['trace'], b['trace'])
        self.assertEqual(a['scores'], {})
        self.assertEqual(set(b['scores']), {'steady_force_n', 'force_n', 'v5_force_n'})
        json.dumps(b, allow_nan=False)
        for bad in (0., -1., np.inf, np.nan):
            with self.assertRaises(ValueError):
                replace(self.model, damping_time_s=bad)
        for bad in (dict(load_n=[0]*5), dict(dt_s=[1000]*5), dict(kappa=[.9]*5)):
            with self.assertRaises(ValueError):
                replay(self.bank, self.model, dict(x, **bad))
        with self.assertRaises(ValueError):
            replay(self.bank, self.model, x, initial=Deflection(.99))
