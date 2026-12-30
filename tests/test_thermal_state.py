"""History is fixed before the driver window. Outcomes cannot choose a match."""
import json
import unittest

import numpy as np

from lap_comparison import partition
from thermal_inputs import PassIndex
from thermal_state import distance, initial_state
from thermal_windows import Windows


class ThermalStateTests(unittest.TestCase):
    keys = ['RFtemp'+s for s in 'LMR']

    def setUp(self):
        i = np.arange(600)
        self.d = dict(SessionTime=i*.5, Lap=i//80+1, LapDistPct=(i%80)/80, OnPitRoad=i*0,
                      Speed=i*0.+25., RFodometer=i*25.)
        for key in self.keys:
            self.d[key] = i*0.+80.
        self.index = PassIndex(self.d, 2, partition([dict(label='T1', start=40, end=60)]))

    def group(self, origin=0, onset=200):
        study = Windows(self.index, self.keys, origin, 5)
        study.observe('drops', onset, onset+10)
        return study.summary()['drops']['corner-0']

    def test_strictly_pre_window_time_weighted_state(self):
        self.d['SessionTime'][15] -= .1
        for key in self.keys:
            self.d[key][14] = 90.
            self.d[key][34:] = 50.
        a = initial_state(self.index, self.keys, 0, 40)
        self.assertEqual(a['sample'], 33)
        self.assertEqual(a['surface_c'], 80.)
        self.assertAlmostEqual(a['mean_c'], 80.4)
        self.assertEqual(a['distance_m'], 825.)
        self.assertIsNone(initial_state(self.index, self.keys, 15, 40))
        self.d['OnPitRoad'][20] = 1
        self.assertIsNone(initial_state(self.index, self.keys, 0, 40))

    def test_best_state_can_differ_from_nearest_pass(self):
        for key in self.keys:
            self.d[key][94:114] += 2.
        g = self.group()
        self.assertEqual(g['control']['last_samples'], [200,120])
        self.assertEqual(g['state']['last_samples'], [200,40])
        self.assertEqual(g['state']['last_laps'], [3,1])
        self.assertEqual(g['state']['median_gaps']['distance_m'], 4000.)
        for key in self.keys:
            self.d[key][194:] = 45.
            self.d[key][40:50] = 70.
        self.assertEqual(self.group()['state']['last_samples'], [200,40])
        json.dumps(g, allow_nan=False)

    def test_limits_and_missing_odometer(self):
        for key in ('mean_c','surface_c','distance_m'):
            x = dict(mean_c=0., surface_c=0., distance_m=0.)
            y = dict(x)
            y[key] = 10000. if key=='distance_m' else 3.
            self.assertIsNotNone(distance(x, y))
            y[key] += .0001
            self.assertIsNone(distance(x, y))
        self.d['RFodometer'] *= 10
        self.assertEqual(self.group()['state_skipped'], {'outside_limits':1})
        del self.d['RFodometer']
        g = self.group()
        self.assertEqual(g['state_skipped'], {'missing_history':1})
        self.assertIsNotNone(g['control'])

    def test_state_reuse_exclusion_and_snapshots(self):
        study = Windows(self.index, self.keys, 0, 5)
        study.observe('drops', 120, 130)
        early = study.summary()
        study.observe('drops', 200, 210)
        late = study.summary()['drops']['corner-0']
        self.assertEqual(early['drops']['corner-0']['events'], 1)
        self.assertEqual(late['state']['pairs'], 1)
        self.assertEqual(late['state_skipped'], {'no_control':1})
