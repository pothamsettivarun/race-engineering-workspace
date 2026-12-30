"""Independent bench calibration, held-out challenges and force residual gates."""
from copy import deepcopy
import json
import unittest

import numpy as np

from brush_calibration import calibrate, study
from brush_dynamic import Bank
from brush_nonlinear import replay
from brush_sensor import Channel, instrument, schedule
from calibration_study import bench_demo, challenges
from identification_study import TRUTH
from test_brush_load import archive
from test_brush_sensor import command


def records():
    data = bench_demo()
    for axis, (delay, ppm, tau) in zip(data.values(), [(.00025, 10, .8), (.0008, -5, 1.)]):
        for key in ('clock_fit', 'clock_check'):
            axis[key] = [[t, t*(1+ppm*1e-6)+delay] for t, _ in axis[key]]
        for key in ('step_fit', 'step_check'):
            axis[key] = [[t, 1-np.exp(-t/tau)] for t, _ in axis[key]]
    return data


class CalibrationTests(unittest.TestCase):
    def test_exact_marker_and_step_recovery(self):
        c = calibrate(records(), 1., .01)
        for axis, delay, ppm, tau in [('fx', .25, 10, .8), ('fy', .8, -5, 1.)]:
            self.assertEqual(c[axis]['flags'], [])
            for k, value in [('delay_ms', delay), ('drift_ppm', ppm), ('filter_ms', tau)]:
                self.assertAlmostEqual(c[axis]['channel'][k], value, places=7)

    def test_faults_do_not_change_coefficients_or_enter_tire_fit(self):
        clean = calibrate(bench_demo(), 15, .01)
        bad = challenges(bench_demo(), 15, .01)
        for axis in clean:
            self.assertEqual(clean[axis]['flags'], [])
            self.assertEqual(bad[axis]['channel'], clean[axis]['channel'])
        self.assertEqual(bad['fx']['flags'], ['clock_check_us'])
        self.assertEqual(bad['fy']['flags'], ['step_check'])
        r = study(None, [command(.01, 0)], command(0, .5), [1., 2.], bad, TRUTH, 1., 20.)
        self.assertEqual(r['status'], 'calibration_blocked')
        self.assertNotIn('comparison', r)

    def test_inadequate_evidence(self):
        for key, value in [('clock_check', [[0., 0.], [1., 1.]]),
                           ('clock_fit', [[1., 1.], [2., 2.]]),
                           ('clock_check', [[1., 1.], [33., 33.]]),
                           ('step_check', [[0., .1], [2., .3], [4., .8]]),
                           ('step_fit', [[1., 0], [1., 1], [2., .3], [4., .8]])]:
            data = records()
            data['fx'][key] = value
            with self.assertRaises(ValueError):
                calibrate(data, 1., .01)
        data = records()
        data['fx']['step_fit'] = [[i, 1.] for i in range(1, 6)]
        c = calibrate(data, 1., .01)
        self.assertIn('step_not_resolved', c['fx']['flags'])
        r = study(None, [command(.01, 0)], command(0, .5), [1., 32.], c, TRUTH, 1., 20.)
        self.assertIn('fy_outside_marker_span', r['flags'])

    def test_axis_error_does_not_change_training_or_sensors(self):
        bank = Bank.from_sweeps(archive(), 1)[0]
        c = calibrate(records(), 1., .01)
        before = deepcopy(c)
        pair = tuple(Channel(**c[k]['channel']) for k in ('fx', 'fy'))
        runs = [command(.016, 0.), command(0., 1.), command(.01, .6)]
        starts = [0., 4., 12.]
        for run, start in zip(runs, starts):
            ends, times, rows = schedule(run, start, {'known': pair})
            aligned = instrument(run, ends, times['known'], rows, pair)
            raw = replay(bank, TRUTH, aligned, refinement=4)[0]['force_n']
            run['fx_n'], run['fy_n'] = aligned['sensor'].observe(raw).T
        def compare():
            return study(bank, runs[:2], runs[-1], starts, c, TRUTH, 1., 10.)
        clean = compare()
        self.assertEqual(clean['status'], 'within_limits')
        runs[-1]['fy_n'] += 100
        bad = compare()
        self.assertEqual(bad['flags'], ['fy_evaluation_mismatch'])
        del runs[-1]['fx_n'], runs[-1]['fy_n']
        missing = compare()
        self.assertEqual(missing['flags'], ['no_evaluation_forces'])
        def trial(out):
            return out['comparison']['trials']['calibrated']
        for out in (bad, missing):
            self.assertEqual(trial(out)['fit'], trial(clean)['fit'])
            self.assertEqual(trial(out)['evaluation']['force_n'], trial(clean)['evaluation']['force_n'])
        self.assertAlmostEqual(trial(bad)['evaluation']['bias_n'][1], -100, delta=.05)
        self.assertEqual(c, before)
        json.dumps(bad, allow_nan=False)
