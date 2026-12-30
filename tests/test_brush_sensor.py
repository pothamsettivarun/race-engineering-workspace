"""Check clock inversion, sensor state, identical support and sealed evaluation."""
import json
import unittest

import numpy as np

from brush_dynamic import Bank
from brush_identification import _predict
from brush_nonlinear import replay
from brush_sensor import Channel, compare, instrument, schedule
from identification_study import TRUTH
from test_brush_load import archive


def command(k, a):
    x = np.repeat([0., 1., 0., -1., 0.], 2)
    return dict(dt_s=np.full(10, .002), speed_mps=np.full(10, 20.), load_n=np.full(10, 4000.),
                kappa=x*k, angle_deg=x*a)


class SensorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = Bank.from_sweeps(archive(), 1)[0]

    def test_affine_inverse_with_epoch_and_opposite_drift(self):
        t = np.array([.001, .003, .006, .007])
        for ppm in (100., -150.):
            logged = (40+t)*(1+ppm*1e-6)+.0015-40
            np.testing.assert_allclose(Channel(1.5, 0, ppm).physical(logged, 40), t, atol=1e-12, rtol=0)

    def test_late_sample_lead_in_survives_scoring_mask(self):
        run = command(.02, 0.)
        pair = Channel(0, 2/np.log(2)), Channel(2)
        ends, times, rows = schedule(run, 0., {'split': pair, 'early': (Channel(-1), Channel())})
        np.testing.assert_array_equal(rows, np.arange(1, 9))
        aligned = instrument(run, ends, times['split'], rows, pair)
        # Constant x input, 50% smoothing. The first retained x output must be 75%.
        raw = np.column_stack((np.full(10, 100.), np.arange(10)+1.))
        y = aligned['sensor'].observe(raw)
        np.testing.assert_allclose(y[:3], [[50., 0.], [75., 1.], [87.5, 2.]])
        raw[-1] = 999
        np.testing.assert_allclose(aligned['sensor'].observe(raw), y)

    def test_irregular_step_and_identity(self):
        run = command(.02, .5)
        run['dt_s'][:3] = [.001, .003, .002]
        pair = Channel(0, 3), Channel()
        ends, times, rows = schedule(run, 0, {'one': pair})
        a = instrument(run, ends, times['one'], rows, pair)
        raw = np.ones((10, 2))
        y = a['sensor'].observe(raw)
        np.testing.assert_allclose(y[:, 0], 1-np.exp(-ends/.003))
        np.testing.assert_allclose(y[:, 1], 1.)
        z = (Channel(), Channel())
        control = instrument(run, ends, times['one'], rows, z)
        np.testing.assert_allclose(_predict(self.bank, TRUTH, control)[0], _predict(self.bank, TRUTH, run)[0])

    def test_guardrails(self):
        for opts in [dict(delay_ms=np.nan), dict(filter_ms=-1.), dict(drift_ppm=-1e6)]:
            with self.assertRaises(ValueError):
                Channel(**opts)
        for start, d in [(0., 19.), (-1., 0.), (np.nan, 0.)]:
            with self.assertRaises(ValueError):
                schedule(command(0., 1.), start, {'test': (Channel(d), Channel())})

    def test_recover_known_instrument_and_isolate_holdout(self):
        pair = Channel(.25, .8, 10), Channel(.8, 1., 5)
        runs = [command(.016, 0.), command(0., 1.), command(.01, .6)]
        starts = [0., 4., 12.]
        for run, start in zip(runs, starts):
            ends, times, rows = schedule(run, start, {'known': pair})
            aligned = instrument(run, ends, times['known'], rows, pair)
            raw = replay(self.bank, TRUTH, aligned, refinement=4)[0]['force_n']
            run['fx_n'], run['fy_n'] = aligned['sensor'].observe(raw).T
        def study():
            return compare(self.bank, runs[:2], runs[-1], starts, {'known': pair}, TRUTH, 1.)
        a = study()
        self.assertEqual(a['selected'], 'known')
        self.assertLess(a['trials']['known']['evaluation']['vector_rmse_n'], .05)
        runs[-1]['fx_n'] += 100.
        b = study()
        for name in a['trials']:
            first, second = a['trials'][name], b['trials'][name]
            self.assertEqual(first['fit'], second['fit'])
            self.assertEqual(first['evaluation']['force_n'], second['evaluation']['force_n'])
        self.assertAlmostEqual(b['trials']['known']['evaluation']['vector_rmse_n'], 100., delta=.05)
        json.dumps(a, allow_nan=False)

    def test_duplicate_hypotheses_cannot_win(self):
        runs = [command(.015, .2), command(.015, .8)]
        for r in runs:
            r['fx_n'], r['fy_n'] = _predict(self.bank, TRUTH, r)[0].T
        out = compare(self.bank, runs[:1], runs[1], [0., 0.], {'copy': (Channel(), Channel())}, TRUTH, 1.)
        self.assertIsNone(out['selected'])
        self.assertIn('near_tie', out['flags'])
