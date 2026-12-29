"""Known input delays, diagnostic-only responses and partial braking maneuvers."""
import json
import unittest

import numpy as np

from brake_channels import (WHEELS, apply_alignment, compare_channels, fit_alignment, fit_channels,
                            overlap_support, prepare_channels, release_index, report_windows, rolling_coverage, training_zones)
from brake_response import replay
from test_brake_response import prepared, step
from test_maneuver_replay import car


def measured(p=.8):
    args = step(p)
    a = args[0]
    a['Brake'][98:] = p*.6
    a['BrakeRaw'] = a['Brake'].copy()
    a['ThrottleRaw'] = a['Throttle'].copy()
    a['Throttle'][75:80] = .6
    a['ThrottleRaw'][75:77] = .6
    a['LapDistPct'] = np.linspace(.05, .09, len(a['Brake']))
    lag = np.r_[0., 0., a['Brake'][:-2]]
    a['Speed'] = 50.-np.r_[0., np.cumsum(lag[:-1]*.01*18.)]
    for k, gain in zip(WHEELS, (80., 80., 60., 60.)):
        a[k+'brakeLinePress'] = gain*lag
        a[k+'speed'] = a['Speed']*.95
    a['BrakeABScutPct'] = np.ones_like(lag)
    a['BrakeABSactive'] = np.zeros_like(lag, dtype=bool)
    return prepared(args)


class ChannelTests(unittest.TestCase):
    def setUp(self):
        rows = prepare_channels([measured(p) for p in (.5, .7, .9)], [])
        self.alignment = fit_alignment(rows)
        apply_alignment(rows, self.alignment)
        self.models = fit_channels(rows, car(), None)

    def test_recovers_alignment_gain_and_release_drift(self):
        best = self.alignment['selected']
        self.assertEqual(best['lag_ticks'], 2)
        self.assertAlmostEqual(best['bar_per_unit']['LF'], 80.)
        self.assertAlmostEqual(best['bar_per_unit']['RR'], 60.)
        self.assertAlmostEqual(best['combined_rmse_bar'], 0.)
        self.assertAlmostEqual(self.models['aligned_pedal']['brake_m_s2'], 18.)
        rows = prepare_channels([measured()], [])
        apply_alignment(rows, self.alignment)
        cases = {k: {'windows': [replay(rows[0], car(), None, m)]} for k, m in self.models.items()}
        overlap_support(rows, training_zones(rows))
        compare_channels(cases, rows)
        for name in ('line', 'aligned_pedal'):
            case = cases[name]
            self.assertAlmostEqual(case['windows'][0]['speed_rmse_m_s'], 0.)
            group = case['release_groups']['raw_in_gear']
            self.assertEqual(group['sustained_release'], 1)
            self.assertAlmostEqual(group['median_abs_drift_after_release_m_s'], 0.)
        info = report_windows(rows)[0]
        self.assertEqual((info['reported_only_samples'], info['raw_in_gear_samples']), (3, 2))
        self.assertAlmostEqual(info['median_wheel_speed_deficit_fraction']['LR'], .05)
        self.assertAlmostEqual(info['release_s'], .48)
        self.assertIsNone(info['factor_while_active'])
        json.dumps([self.alignment, cases, info, self.models], allow_nan=False)

    def test_no_pressure_abs_or_wheel_feedback_into_aligned_pedal(self):
        original, changed = measured(), measured()
        a = changed['samples']
        a['LFbrakeLinePress'] *= .5
        a['LRspeed'] *= .7
        a['BrakeABScutPct'] *= .85
        a['BrakeABSactive'][:] = True
        changed['speed'][1:] -= 2
        rows = prepare_channels([original, changed], [])
        apply_alignment(rows, self.alignment)
        for key, model in self.models.items():
            ends = [replay(row, car(), None, model)['predicted_end_m_s'] for row in rows]
            conditional = key not in ('pedal', 'aligned_pedal')
            self.assertEqual(model['measured_output_required'], conditional)
            self.assertEqual(ends[0] != ends[1], conditional)

    def test_rejects_unsupported_windows_and_sample_rates(self):
        bad = []
        for key, value in [('RFspeed', np.nan), ('RRbrakeLinePress', 210.), ('BrakeABScutPct', 1.2)]:
            row = measured()
            row['samples'][key][55] = value
            bad.append(row)
        rejected = []
        self.assertEqual(prepare_channels(bad, rejected), [])
        self.assertEqual(len(rejected), 3)
        rows = prepare_channels([measured()], [])
        rows[0]['clock'] *= 2
        with self.assertRaisesRegex(ValueError, 'sample rates'):
            apply_alignment(rows, self.alignment)
        with self.assertRaises(ValueError):
            fit_alignment(rows)

    def test_reference_windows_split_at_laps_gears_gaps_and_raw_input(self):
        t = np.arange(41)*.1
        a = {name: np.zeros_like(t) for name in ('Brake', 'BrakeRaw', 'Throttle', 'ThrottleRaw',
                                                  'BrakeABSactive', 'LatAccel')}
        a.update(Speed=np.full_like(t, 45.), SessionTime=t, Gear=np.full_like(t, 4))
        for p in WHEELS:
            a[p+'speed'] = a['Speed']*.99
        laps = [dict(id=1, sample_start=0, sample_stop=19), dict(id=2, sample_start=19, sample_stop=41)]
        a['Gear'][11:] = 5
        a['Throttle'][25:] = a['ThrottleRaw'][25:] = 1.
        t[33:] += .3
        report = rolling_coverage(a, laps, .1)
        self.assertEqual(report['coast']['at_least_one_second'], 1)
        self.assertEqual([(w['start'], w['stop']) for w in report['coast']['windows']],
                         [(0, 11), (11, 19), (19, 25)])
        self.assertEqual(report['powered']['count'], 2)
        self.assertAlmostEqual(report['coast']['windows'][0]['median_wheel_speed_deficit_fraction']['LF'], .01)
        a['ThrottleRaw'][21] = .2
        a['BrakeRaw'][13] = .2
        a['BrakeABSactive'][5] = 1
        self.assertEqual(rolling_coverage(a, laps, .1)['coast']['count'], 0)

    def test_overlap_cannot_borrow_support_from_another_zone(self):
        def row(pos, raw):
            return {'channels': {'info': {'start_pct': pos, 'raw_in_gear_samples': raw}}}
        train = [row(13., 1), row(49.9, 0), row(50.1, 1)]
        zones = training_zones(train)
        self.assertEqual(zones, [13., 50.])
        support = overlap_support(train+[row(85., 1), row(85., 0)], zones)
        self.assertEqual(support['zone_1']['minority_count'], 0)
        self.assertEqual(support['zone_2']['minority_count'], 1)
        self.assertIsNone(support['unassigned']['minority_count'])

    def test_short_dips_and_window_end_do_not_prove_release(self):
        t = np.arange(10)*.05
        pedal = np.ones(10)
        pedal[[2, 3, 9]] = .7
        self.assertIsNone(release_index(t, pedal))
        pedal[4] = .7
        self.assertEqual(release_index(t, pedal), 2)
