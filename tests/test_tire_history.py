"""Tire condition uses only the indicated wheel, lap and uninterrupted prior history."""
import json
import unittest

import numpy as np

from tire_history import channels, lap_readings


def series():
    t = np.arange(101)/2
    return dict(SessionTime=t, SessionNum=t*0, OnPitRoad=t*0, LFodometer=30*t,
                LFtempL=50+t, LFtempM=60+t, LFtempR=70+t, LFpressure=150+t,
                RFpressure=160+t)


class TireHistoryTests(unittest.TestCase):
    def test_prior_is_time_weighted_and_excludes_current_and_future_samples(self):
        a = series()
        a['SessionTime'][70] = 35.25
        row = lap_readings(a, 70, 80, 2, True)
        expected = ((65*.25) + sum(60+t for t in np.arange(5.5, 34.5, .5))*.5 + 94.5*.75)/30
        self.assertAlmostEqual(row['LF']['prior_c'], expected)
        self.assertEqual(row['LF']['surface_c'], [95., 99.5])
        self.assertEqual(row['LF']['pressure_kpa'], [185., 189.5])
        self.assertEqual(row['LF']['peak_c'], 99.5)
        self.assertNotIn('surface_c', row['RF'])
        a['LFtempM'][80:] = 500
        self.assertEqual(lap_readings(a, 70, 80, 2, True), row)
        json.dumps(row, allow_nan=False)

    def test_missing_history_is_never_substituted(self):
        for key, value in [('OnPitRoad', 1), ('SessionNum', 1), ('LFodometer', 0),
                           ('LFtempR', np.nan), ('SessionTime', 0)]:
            a = series()
            a[key][48] = value
            row = lap_readings(a, 70, 80, 2, True)['LF']
            self.assertIsNone(row['prior_c'], key)
            self.assertEqual(row['peak_c'], 99.5)
        self.assertIsNone(lap_readings(series(), 59, 90, 2, True)['LF']['prior_c'])
        self.assertEqual(lap_readings(series(), 70, 80, 2, False), {})

    def test_channel_units_fixed_and_invalid_readings(self):
        self.assertEqual(channels({'LFtempL': dict(unit='F', count=1),
                                   'LFpressure': dict(unit='kPa', count=1),
                                   'RFpressure': dict(unit='kPa', count=2)}), ['LFpressure'])
        a = series()
        a['LFpressure'][74] = np.nan
        a['LFtempR'][70:80] = 78
        self.assertEqual(lap_readings(a, 70, 80, 2, True), {'RF': {'pressure_kpa': [195., 199.5]}})
