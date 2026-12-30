"""Paired driver windows, independent rank checks and missing evidence."""
import json
import unittest

import numpy as np

from thermal_inputs import Associations, PassIndex, spearman
from tire_history import wheel_histories


class DriverTests(unittest.TestCase):
    keys = ['RFtemp'+s for s in 'LMR']

    def data(self):
        i = np.arange(81)
        d = dict(SessionTime=i*.5, SessionNum=i*0, OnPitRoad=i*0, Lap=i//40+1,
                 LapDistPct=(i%40)/40, Throttle=np.where(i < 40, .6, .8),
                 Speed=np.where(i < 40, 25., 20.), SteeringWheelAngle=np.where(i < 40, -.2, .3),
                 Brake=np.zeros(len(i)))
        for j, key in enumerate(self.keys):
            d[key] = np.where((i>=52)&(i<65), 65., 80.)+j
        return d

    def pair(self, d, origin=0):
        a = Associations(PassIndex(d, 2), self.keys, origin)
        a.observe(52, 62)
        return a.summary()

    def test_before_after_and_no_lookahead(self):
        d = self.data()
        d['Throttle'][52:] = .1
        d['SessionTime'][49] -= .1
        d['Throttle'][48] = .2
        for k in self.keys:
            d[k][56] -= 2
            d[k][57] -= 100
        row = self.pair(d)
        self.assertEqual(row['paired'], 1)
        pair = row['last_pair']
        self.assertEqual(pair['previous']['sample'], 12)
        self.assertAlmostEqual(pair['delta']['Throttle'], 8.)
        self.assertAlmostEqual(pair['delta']['SteeringWheelAngle'], np.rad2deg(.1), places=5)
        self.assertEqual(pair['delta']['Speed'], -18.)
        self.assertEqual(pair['change_delta_c'], -2.)
        self.assertIsNone(row['channels']['Throttle']['rho'])
        json.dumps(row, allow_nan=False)

    def test_missing_channel_and_roundoff_do_not_discard_other_evidence(self):
        d = self.data()
        d['Throttle'][49] = 1.0000001
        d['Brake'][49] = -1e-8
        d['Speed'][49] = np.nan
        x = self.pair(d)['channels']
        self.assertAlmostEqual(x['Throttle']['median_delta'], 25.)
        self.assertEqual(x['Brake']['median_delta'], 0.)
        self.assertNotIn('Speed', x)
        d['Brake'][49] = -.01
        self.assertNotIn('Brake', self.pair(d)['channels'])

    def test_missing_inputs_have_a_distinct_reason(self):
        d = self.data()
        for key in ('Throttle', 'Brake', 'SteeringWheelAngle', 'Speed'):
            del d[key]
        self.assertEqual(self.pair(d)['skipped'], {'no_valid_inputs': 1})

    def test_invalid_comparators(self):
        self.assertEqual(self.pair(self.data(), 40)['paired'], 0)
        for name, j, val in [('LapDistPct', 52, -1), ('LapDistPct', 12, .7),
                             ('OnPitRoad', 9, 1), ('OnPitRoad', 56, 1),
                             ('SessionTime', 50, 24.), ('SessionTime', 14, 6.5)]:
            d = self.data()
            d[name][j] = val
            self.assertEqual(self.pair(d)['paired'], 0, name)

    def test_tied_ranks_and_constant_channels(self):
        self.assertIsNone(spearman([1]*6, range(6)))
        self.assertIsNone(spearman(range(4), range(4)))
        self.assertAlmostEqual(spearman([1,1,2,3,4], [4,4,3,2,1]), -1.)
        self.assertAlmostEqual(spearman([1,1,2,3,4], [2,1,3,5,4]),
                               np.corrcoef([1.5,1.5,3,4,5], [2,1,3,5,4])[0,1])

    def test_only_confirmed_transitions_before_reviewed_lap(self):
        d = self.data()
        def snapshot(starts):
            return wheel_histories(d, {'RF': np.arange(81.)}, starts, [], 2)
        history = snapshot([62,63,76])
        self.assertNotIn('driver', history[62]['RF']['sustained'])
        early = history[63]['RF']['sustained']['driver']
        self.assertEqual(early['drops']['paired'], 1)
        self.assertEqual(early['rises']['paired'], 0)
        late = history[76]['RF']['sustained']['driver']
        self.assertEqual(late['rises']['paired'], 1)
        self.assertEqual(late, snapshot([76])[76]['RF']['sustained']['driver'])
        d['Throttle'][63:] = np.nan
        self.assertEqual(early, snapshot([63])[63]['RF']['sustained']['driver'])
