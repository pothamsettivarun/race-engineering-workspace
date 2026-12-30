"""Synthetic characteristic curves only. No third-party tire data required."""
from dataclasses import replace
import json
import tempfile
from pathlib import Path
import unittest

import numpy as np

from combined_slip import Axis, predict
from kit_tydex import parse, read_archive
from tire_bench import axis, evaluate, report


def sweep(kind, run, direction=1):
    x = np.array([-.02, 0., .02, .04, .08])
    angle = np.array([-1., 0., 1., 2., 4.]) if kind == 'SIDE' else np.full_like(x, 1. if kind == 'COMB' else 0.)
    slip = x if kind != 'SIDE' else np.zeros_like(x)
    if direction < 0:
        slip = -slip[::-1]
    from kit_tydex import Sweep
    return Sweep(run, kind, 4000, 0 if kind == 'SIDE' else direction, 1 if kind == 'COMB' else 0,
                 0, slip, angle, 4000*np.tanh(40*slip), -4000*np.tanh(.65*angle))


class BenchTests(unittest.TestCase):
    def test_parser_reads_named_scaled_units_and_rejects_bad_metadata(self):
        payload = b"""INFLPRES  pressure bar 2.4
**MEASURCHANNELS
! Channels using H-Axis system
FZH load N 10
LONGSLIP slip % 0.1
SLIPANG angle deg 0.01
FXH long N 2
FYH lat N 1
**MEASURDATA
400 -10 120 -250 -100
400 0 120 0 -120
400 50 120 800 -80
**END"""
        name = 'KIT_COMB_4FZ000_2P4_1A_0G_0206_22.TDA'
        test = parse(name, payload)
        np.testing.assert_allclose(test.slip, [-.01, 0., .05])
        np.testing.assert_allclose(test.angle, 1.2)
        np.testing.assert_allclose(test.fx, [-500, 0, 1600])
        self.assertEqual(test.direction, 1)
        for source, bad in [(b'H-Axis', b'W-Axis'), (b'FXH long N', b'FXH long lbf'),
                            (b'400 0', b'300 0'), (b'-250', b'nan'), (b'**END', b''),
                            (b'400 50', b'400 0'), (b'FYH lat', b'FXH lat')]:
            with self.assertRaises(ValueError):
                parse(name, payload.replace(source, bad))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/'wrong.tar'
            file.write_bytes(b'not an archive')
            with self.assertRaises(ValueError):
                read_archive(file)

    def test_pure_limits_signs_no_extrapolation_and_ellipse_bound(self):
        x, y = axis(sweep('LONG', 1, -1)), axis(sweep('SIDE', 2))
        valid, cases = predict(x, y, [.02, 0, .08, .12, .03], [0, 1, 4, 2, 8])
        self.assertEqual(valid.tolist(), [True, True, True, False, False])
        for f in cases.values():
            np.testing.assert_allclose(f[:2], cases['independent'][:2])
            self.assertTrue(np.all(f[2] < 0))
        normalized = cases['ellipse']/[x.peak, y.peak]
        self.assertAlmostEqual(np.linalg.norm(normalized[-1]), 1.)
        self.assertGreater(np.linalg.norm(cases['independent'][2]), np.linalg.norm(cases['smooth'][2]))
        for bad in ([0,0,1], [0,.1,np.nan], [.1,.2,.3]):
            with self.assertRaises(ValueError):
                Axis(np.array(bad), np.ones(3))
        with self.assertRaises(ValueError):
            predict(x, y, [.02], [-1.])

    def test_mismatched_conditions_and_combined_fit_rejected(self):
        x, y, test = sweep('LONG', 1), sweep('SIDE', 2), sweep('COMB', 3)
        for bad in [replace(test, load_n=1250), replace(test, direction=-1), replace(test, camber_deg=1)]:
            with self.assertRaises(ValueError):
                evaluate(x, y, bad)
        with self.assertRaises(ValueError):
            axis(test)
        with self.assertRaises(ValueError):
            report([x, y, test])

    def test_common_support_and_force_holdout(self):
        x, y, test = sweep('LONG', 1), sweep('SIDE', 3), sweep('COMB', 5)
        shorter = replace(x, run=2, slip=x.slip[:-1], fx=x.fx[:-1])
        source = [x, shorter, y, replace(y, run=4)]
        a = report(source+[test])
        b = report(source+[replace(test, fy=test.fy+500)])
        for f, g in zip(a['folds'], b['folds']):
            self.assertEqual(f['repeats'], g['repeats'])
            row = f['combined'][0]
            self.assertEqual(row['source_rows'], [1,2,3])
            self.assertEqual((row['outside_support'], row['opposite']), (1,1))
            self.assertAlmostEqual(row['errors']['independent']['vector_rmse_over_load'], 0.)
            self.assertAlmostEqual(g['combined'][0]['errors']['independent']['fy_rmse_n'], 500.)
        json.dumps(a, allow_nan=False)
