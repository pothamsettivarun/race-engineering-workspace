"""Time window alignment, control exclusion and distinct-lap evidence."""
import json
import unittest

import numpy as np

from lap_comparison import partition
from thermal_inputs import PassIndex
from thermal_windows import Windows


class WindowTests(unittest.TestCase):
    keys = ['RFtemp'+z for z in 'LMR']

    def setUp(self):
        i = np.arange(721)
        lap = i//60+1
        self.d = dict(SessionTime=i*.5, Lap=lap, LapDistPct=(i%60)/60, OnPitRoad=i*0,
                      Speed=20.+lap, Throttle=i*0.+.25)
        for k in self.keys:
            self.d[k] = np.full(len(i), 80.)

    def make(self, origin=0, hold=5):
        segments = partition([dict(label='T1', start=20., end=50.)])
        return Windows(PassIndex(self.d, 2, segments), self.keys, origin, hold)

    def test_exact_windows_and_channel_support(self):
        study = self.make()
        self.d['Throttle'][74] = np.nan
        self.d['Speed'][78:80] = 26.
        self.d['Speed'][80] = 100.
        for key in self.keys:
            self.d[key][80:87] -= np.arange(7.)
        study.observe('drops', 80, 90)
        data = study.summary()['drops']['corner-0']
        self.assertEqual(data['previous'], data['control'])
        g = data['control']
        self.assertEqual(g['last_samples'], [80, 20])
        self.assertEqual(g['change_c'], [-2., -4., -6.])
        self.assertEqual(g['channels']['Speed']['delta'], [18., 10.8, 8.4])
        self.assertEqual(g['channels']['Speed']['rho'], [None]*3)
        self.assertNotIn('Throttle', g['channels'])
        json.dumps(g, allow_nan=False)

    def test_opposite_phase_and_no_reuse_or_later_mutation(self):
        study = self.make()
        study.observe('drops', 80, 90)
        early = study.summary()
        study.observe('rises', 140, 150)
        study.observe('rises', 200, 210)
        r = study.summary()['rises']['corner-0']
        self.assertEqual(r['control']['last_samples'], [140, 20])
        self.assertEqual(r['previous']['pairs'], 2)
        self.assertEqual(r['skipped'], {'no_control': 1})
        self.assertEqual(early['rises'], {})

    def test_control_is_independent_of_previous_pass_pairability(self):
        study = self.make()
        self.d['OnPitRoad'][78] = 1
        study.observe('drops', 140, 150)
        r = study.summary()['drops']['corner-0']
        self.assertIsNone(r['previous'])
        self.assertEqual(r['control']['last_samples'], [140, 20])

    def test_guard_time_reset_nearby_transition_and_repeat_lap(self):
        for case in ('origin', 'pit', 'timing', 'overlap', 'long'):
            self.setUp()
            s = self.make(10 if case=='origin' else 0, 15 if case=='long' else 5)
            if case=='pit':
                self.d['OnPitRoad'][7] = 1
            if case=='timing':
                self.d['SessionTime'][8] = 3.5
            if case=='overlap':
                s.observe('rises', 11, 21)
            s.observe('drops', 80, 110)
            g = s.summary()['drops']['corner-0']
            self.assertIsNotNone(g['previous'])
            self.assertIsNone(g['control'], case)
        self.setUp()
        s = self.make()
        s.observe('drops', 80, 90)
        s.observe('drops', 89, 99)
        self.assertEqual(s.summary()['drops']['corner-0']['skipped'], {'repeat_lap': 1})

    def test_lag_cap_and_changing_rank_by_duration(self):
        s = self.make()
        for j in range(5):
            onset = 80+120*j
            self.d['Speed'][onset-6:onset] += j
            for k in self.keys:
                self.d[k][onset+2] += j
                self.d[k][onset+6] -= j
            s.observe('rises', onset, onset+10)
        g = s.summary()['rises']['corner-0']['control']
        self.assertEqual(g['reference_laps'], 5)
        rho = g['channels']['Speed']['rho']
        self.assertAlmostEqual(rho[0], 1.)
        self.assertIsNone(rho[1])
        self.assertAlmostEqual(rho[2], -1.)
        s = self.make()
        self.d['OnPitRoad'][80:321:60] = 1
        s.observe('drops', 380, 390)
        self.assertIsNone(s.summary()['drops']['corner-0']['control'])
