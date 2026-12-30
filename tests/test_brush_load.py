"""Leave out one entire tire load and independently check parameter transfer."""
from dataclasses import asdict, replace
import json
import unittest

import numpy as np

from brush_load import Anchor, transfer
from brush_tire import Brush, Tail
from test_tire_bench import sweep
from tire_bench import report


def archive():
    rows = []
    for load in (1000, 2000, 4000):
        for kind, direction in [('LONG', -1), ('LONG', 1), ('SIDE', 0)]:
            for _ in range(2):
                test = sweep(kind, len(rows)+1, direction)
                rows.append(replace(test, load_n=load, fx=test.fx*load/4000, fy=test.fy*load/4000))
        if load > 1000:
            rows.append(replace(sweep('COMB', len(rows)+1), load_n=load))
    return rows


class LoadTransferTests(unittest.TestCase):
    def test_power_laws_controls_and_diagnostic_extrapolation(self):
        tail = Tail(.02, .1, .05, 3)
        lo = Anchor(1000, 1, Brush(1300., 1200., 20000., 30000.), tail, tail)
        powers = np.array([.85, .9, .55, 1.1])
        start = np.array(list(asdict(lo.brush).values()))
        hi = replace(lo, load_n=4000, brush=Brush(*(start*4**powers)))
        cases, near, exponents = transfer(lo, hi, 2000)
        self.assertEqual(near, lo)
        np.testing.assert_allclose(list(exponents.values()), powers)
        for name, expected in [('brush_v3', powers), ('proportional', np.ones(4)),
                               ('peak_only', [*powers[:2], 1., 1.]),
                               ('stiffness_only', [1., 1., *powers[2:]])]:
            np.testing.assert_allclose(list(asdict(cases[name]).values()), start*2**np.array(expected))
        for target in [0, 1000, 4000, 5000, np.nan]:
            with self.assertRaises(ValueError):
                transfer(lo, hi, target)
        with self.assertRaises(ValueError):
            transfer(lo, replace(hi, direction=-1), 2000)
        far, near, _ = transfer(lo, hi, 8000, extrapolate=True)
        self.assertEqual(near, hi)
        np.testing.assert_allclose(list(asdict(far['brush_v3']).values()), start*8**powers)

    def test_entire_target_load_withheld_in_both_repeats(self):
        tests = archive()
        changed = [replace(s, fx=s.fx*.79, fy=s.fy*1.21) if s.load_n == 2000 else s for s in tests]
        trials = report(tests)['cross_load']
        altered = report(changed)['cross_load'][1]
        self.assertEqual([t['mode'] for t in trials], ['extrapolation', 'interpolation', 'extrapolation'])
        self.assertEqual(trials[0]['folds'][0]['combined']['median_rmse_over_load'], {})
        self.assertEqual(trials[1]['training_n'], [1000, 4000])
        for f, g in zip(trials[1]['folds'], altered['folds'], strict=True):
            self.assertEqual(f['fits'], g['fits'])
            self.assertEqual(f['pure']['sweeps'], 6)
            self.assertEqual(f['combined']['sweeps'], 1)
            for row, other in zip(f['rows'], g['rows'], strict=True):
                self.assertEqual(row['source_rows'], other['source_rows'])
                self.assertEqual(row['force_n'], other['force_n'])
                self.assertNotEqual(row['errors'], other['errors'])
        json.dumps(trials, allow_nan=False)

    def test_source_limits_shared_across_repeats_and_no_unsupported_score(self):
        tests = archive()
        x = tests[3]
        tests[3] = replace(x, slip=x.slip[:-1], fx=x.fx[:-1], angle=x.angle[:-1], fy=x.fy[:-1])
        target = next(s for s in tests if s.load_n == 2000 and s.kind == 'COMB')
        for fold in report(tests)['cross_load'][1]['folds']:
            row = next(r for r in fold['rows'] if r['kind'] == 'COMB')
            self.assertEqual(row['source_rows'], [1, 2, 3])
            self.assertEqual(row['excluded'], 2)
        tests[tests.index(target)] = replace(target, slip=np.full_like(target.slip, .07))
        for fold in report(tests)['cross_load'][1]['folds']:
            self.assertEqual(fold['combined']['sweeps'], 0)
            self.assertEqual(fold['combined']['excluded'], 5)
