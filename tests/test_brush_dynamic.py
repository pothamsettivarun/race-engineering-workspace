"""V5 transfer, state carry, inverse problem and observation isolation."""
from dataclasses import asdict
import json
import unittest

import numpy as np

from brush_dynamic import Bank, COLUMNS, identify
from brush_transient import Relaxation, State, replay
from dynamic_study import study
from test_brush_load import archive
from transient_study import INPUTS


class DynamicTests(unittest.TestCase):
    lengths = Relaxation(.4, .6)
    grid = [.1, .2, .4, .6, .8, 1.]

    @classmethod
    def setUpClass(cls):
        cls.bank, cls.runs = Bank.from_sweeps(archive(), 1)

    def inputs(self, pure=None):
        k = np.array([0., -.02, -.02, .012, .01, 0.])
        angle = np.array([0., 1., 1., -.8, .5, 0.])
        return dict(dt_s=np.full(6, .005), speed_mps=np.full(6, 20.),
                    kappa=k if pure != 1 else k*0, angle_deg=angle if pure != 0 else angle*0,
                    load_n=np.array([1000., 1500., 2000., 2300., 3600., 4000.]))

    def observed(self, axis):
        x = self.inputs(axis)
        fx, fy = self.bank.replay(self.lengths, x)[0]['force_n'].T
        return dict(x, fx_n=fx, fy_n=fy)

    def test_signed_interpolation_and_exact_anchor_equivalence(self):
        x = self.inputs()
        self.assertEqual(len(self.runs), 9)
        for i, pair in enumerate(self.bank.pairs):
            expected, end = replay(*pair, self.lengths, *(x[k] for k in INPUTS))
            actual, state = self.bank.replay(self.lengths, dict(x, load_n=np.full(6, pair[0].load_n)))
            self.assertEqual(end, state)
            for key in expected:
                np.testing.assert_array_equal(expected[key], actual[key])
            if i == 0:
                low = expected
            if i == 1:
                between, _ = self.bank.replay(self.lengths, dict(x, load_n=np.full(6, 1250.)))
                for key in ('force_n', 'steady_force_n', 'sliding_length_fraction', 'mz_per_length_n'):
                    np.testing.assert_allclose(between[key], .75*low[key]+.25*actual[key])

    def test_state_survives_load_change_and_chunks(self):
        x = self.inputs()
        full, end = self.bank.replay(self.lengths, x)
        state = State()
        for i in range(6):
            part = {k: v[i:i+1] for k, v in x.items()}
            row, state = self.bank.replay(self.lengths, part, initial=state)
            np.testing.assert_array_equal(row['force_n'][0], full['force_n'][i])
        self.assertEqual(state, end)
        self.assertLess(full['force_n'][3, 0], 0)
        self.assertGreater(full['steady_force_n'][3, 0], 0)

    def test_support(self):
        for loads in ([1000], [0]*6, [4001]*6, [np.nan]*6, [999]*6, 1000):
            with self.assertRaises(ValueError):
                self.bank.replay(self.lengths, dict(self.inputs(), load_n=loads))
        with self.assertRaises(ValueError):
            Bank(self.bank.pairs[::-1])
        with self.assertRaises(ValueError):
            self.bank.replay(self.lengths, self.inputs(), initial=State(.99, 0))

    def test_recover_frozen_lengths_without_using_evaluation_force(self):
        training = [self.observed(i) for i in (0, 1)]
        x = self.observed(None)
        result = study(archive(), x, 1, training=training, grid=self.grid)
        self.assertEqual(asdict(self.lengths), result['lengths'])
        self.assertEqual(0, result['scores']['force_n']['vector_rmse_n'])
        self.assertGreater(result['scores']['steady_force_n']['vector_rmse_n'], 1.)
        x['fy_n'] += 10
        changed = study(archive(), x, 1, training=training, grid=self.grid)
        for key in ('trace', 'training', 'lengths'):
            self.assertEqual(changed[key], result[key])
        self.assertAlmostEqual(10, changed['scores']['force_n']['vector_rmse_n'])
        json.dumps(result, allow_nan=False)
        with self.assertRaises(ValueError):
            study(archive(), {k: training[0][k].copy() for k in COLUMNS}, 1, training=training)

    def test_reject_nonidentifiable_experiments(self):
        x = self.observed(0)
        for test in (self.inputs(0), self.observed(None), dict(x, fx_n=np.zeros(6)),
                     dict(x, kappa=np.zeros(6)), dict(x, dt_s=np.full(6, 10.))):
            with self.assertRaises(ValueError):
                identify(self.bank, test, 0, self.grid)
        for grid in ([0, .1, .2], [.1, .1, .4], [.1, .2, .3], [.4, .6, .8]):
            with self.assertRaises(ValueError):
                identify(self.bank, x, 0, grid)
