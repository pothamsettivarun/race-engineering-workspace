"""Calibration covariance, paired refits and held-out isolation."""
import json
import unittest
import numpy as np

from brush_calibration import calibrate, study
from brush_dynamic import Bank
from brush_nonlinear import replay
from brush_sensor import Channel, instrument, schedule
from brush_uncertainty import directions, propagate
from identification_study import TRUTH
from test_brush_calibration import records
from test_brush_load import archive
from test_brush_sensor import command


class UncertaintyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = Bank.from_sweeps(archive(), 1)[0]
        cls.bench = records()
        cls.c = calibrate(cls.bench, 1., .01)
        cls.pair = tuple(Channel(**cls.c[k]['channel']) for k in ('fx', 'fy'))
        runs = [command(.016, 0.), command(0., 1.), command(.01, .6)]
        cls.starts = [0., 4., 12.]
        for run, start in zip(runs, cls.starts):
            ends, times, rows = schedule(run, start, {'known': cls.pair})
            aligned = instrument(run, ends, times['known'], rows, cls.pair)
            raw = replay(cls.bank, TRUTH, aligned, refinement=4)[0]['force_n']
            run['fx_n'], run['fy_n'] = aligned['sensor'].observe(raw).T
        cls.train, cls.held = runs[:2], runs[-1]
        cls.result = study(cls.bank, cls.train, cls.held, cls.starts, cls.c, TRUTH, 1., 10.)

    def run_budget(self, marker, step, held=None):
        return propagate(self.bank, self.train, held or self.held, self.starts, self.bench,
                         self.result, TRUTH, marker, step)

    def test_clock_covariance_matches_direct_least_squares(self):
        data, c = self.bench['fx'], self.pair[0]
        t = np.asarray(data['clock_fit'])[:, 0]
        # Design maps millisecond delays and ppm slopes into microsecond offsets.
        design = np.column_stack([np.full(len(t), 1000.), t])
        a = np.array(list(directions(data, c, 2., .002).values()))
        np.testing.assert_allclose((a.T@a)[:2, :2], 4*np.linalg.inv(design.T@design))
        self.assertLess((a.T@a)[0, 1], 0)
        np.testing.assert_allclose(list(directions(data, c, 4., .004).values()), a*2)

    def test_zero_limit_keeps_conditional_errors(self):
        u = self.run_budget(0., 0.)
        ref = self.result['comparison']['trials']['calibrated']['conditional']
        np.testing.assert_allclose(u['parameter_sd']['combined'],
                                   [ref['standard_error'][k] for k in u['parameter_order']])
        self.assertEqual(u['prediction_sd_n']['force_noise'], u['prediction_sd_n']['combined'])
        self.assertEqual(u['effects'], {})

    def test_paired_refits_and_blind_predictions(self):
        u = self.run_budget(1., .001)
        self.assertEqual(u['status'], 'local_estimate', u.get('reason'))
        self.assertEqual(len(u['effects']), 6)
        for key in ('parameter_sd', 'prediction_sd_n'):
            s = u[key]
            self.assertGreater(np.max(s['calibration']), 0)
            np.testing.assert_allclose(np.square(s['combined']),
                                       np.square(s['force_noise'])+np.square(s['calibration']))
        blind = {k:v for k,v in self.held.items() if k not in ('fx_n','fy_n')}
        self.assertEqual(self.run_budget(1., .001, blind), u)
        json.dumps(u, allow_nan=False)

    def test_joint_clock_refits_preserve_blind_rows(self):
        blind = {k:v for k,v in self.held.items() if k not in ('fx_n', 'fy_n')}
        u = propagate(self.bank, self.train, blind, self.starts, self.bench, self.result,
                      TRUTH, 0., 0., shared_us=5., shared_ppm=.3)
        self.assertEqual(u['status'], 'local_estimate')
        self.assertEqual(set(u['effects']), {'shared_offset','shared_rate'})
        self.assertEqual(u['evaluation_rows'], self.result['comparison']['evaluation_rows'])
        self.assertGreater(np.max(u['prediction_sd_n']['calibration']), 0)
        shifts = np.array([x['parameter_shift'] for x in u['effects'].values()])
        np.testing.assert_allclose(u['calibration_parameter_covariance'], shifts.T@shifts)

    def test_unresolved_or_out_of_support_never_returns_partial_budget(self):
        self.assertEqual(self.run_budget(5000., .01)['status'], 'unavailable')
        self.assertEqual(propagate(None, [], None, [], {}, {}, TRUTH, 1., .01)['status'], 'unavailable')
        with self.assertRaises(ValueError):
            directions(self.bench['fx'], self.pair[0], -1., .002)
