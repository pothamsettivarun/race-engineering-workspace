"""Tire condition uses only the indicated wheel, lap and uninterrupted prior history."""
import json
import unittest

import numpy as np

from stint_evidence import summarize
from tire_history import channels, lap_readings, service_stops


def series():
    t = np.arange(101)/2
    return dict(SessionTime=t, SessionNum=t*0, OnPitRoad=t*0, LFodometer=30*t,
                LFtempL=50+t, LFtempM=60+t, LFtempR=70+t, LFpressure=150+t,
                RFpressure=160+t)


def pit_data():
    a = series()
    a['SessionTime'] /= 5
    a['OnPitRoad'][10:40] = 1
    a['PlayerCarInPitStall'] = np.zeros(101)
    a['PlayerCarInPitStall'][15:30] = 1
    a['RFodometer'] = a['LFodometer'].copy()
    a['LFodometer'][20:30] = 0
    a['LFpressure'][21:] -= 15
    for k in 'LMR':
        a['LFtemp'+k][20:] -= 30
    return a


class ServiceTests(unittest.TestCase):
    def test_separate_wheel_evidence_and_lagged_pressure(self):
        a = pit_data()
        stop, = service_stops(a, 10)
        self.assertEqual(stop['duration_s'], 1.5)
        lf = stop['wheels']['LF']
        self.assertEqual(lf['evidence'], 'Likely change')
        self.assertEqual(lf['sample'], 20)
        self.assertEqual(lf['pressure_kpa'], [157., 149.5])
        self.assertEqual(stop['wheels']['RF']['evidence'], 'No reset')
        self.assertEqual(stop['wheels']['LR']['evidence'], 'Unknown')
        json.dumps(stop, allow_nan=False)
        a['LFpressure'][21] += 15
        self.assertEqual(service_stops(a, 10)[0]['wheels']['LF']['evidence'], 'Reset only')
        a['LFodometer'][20:30] = 10
        self.assertEqual(service_stops(a, 10)[0]['wheels']['LF']['evidence'], 'Distance drop')

    def test_entry_request_cannot_change_observed_evidence(self):
        a = pit_data()
        a['PitSvFlags'] = np.zeros(101)
        a['PitSvFlags'][15] = 16+1+4
        a['dpLFTireChange'] = np.zeros(101)
        a['dpRFTireChange'] = np.full(101, np.nan)
        wheels = service_stops(a, 10)[0]['wheels']
        self.assertEqual(wheels['LF']['requested'], 'Conflict')
        self.assertEqual(wheels['LF']['evidence'], 'Likely change')
        self.assertEqual(wheels['LR']['requested'], 'Yes')
        self.assertEqual(wheels['LR']['evidence'], 'Unknown')
        self.assertEqual(wheels['RF']['requested'], 'No')
        a['PitSvFlags'][15] = -1
        wheels = service_stops(a, 10)[0]['wheels']
        self.assertEqual(wheels['LF']['requested'], 'No')
        self.assertEqual(wheels['RF']['requested'], 'Unknown')
        self.assertEqual(channels({'PitSvFlags': dict(unit='', count=1),
                                   'dpLFTireChange': dict(unit='', count=1)}), ['dpLFTireChange'])

    def test_exit_clock_and_wheel_continuity(self):
        a = pit_data()
        a['SessionTime'] = np.arange(101, dtype=float)
        for side in 'LMR':
            a['RFtemp'+side] = a['LFtemp'+side].copy()
        a['RFodometer'][63] = 0
        points = service_stops(a, 1)[0]['after_exit']
        self.assertEqual([p['sample'] for p in points], [40, 70, 100])
        self.assertEqual([p['surface_c']['LF'] for p in points], [50., 65., 80.])
        self.assertIn('RF', points[0]['surface_c'])
        self.assertNotIn('RF', points[1]['surface_c'])
        self.assertNotIn('RF', points[2]['surface_c'])
        for key, value in [('SessionTime', np.nan), ('SessionTime', 63), ('SessionNum', 2),
                           ('PlayerCarInPitStall', 1), ('OnPitRoad', 1)]:
            b = {k: v.copy() for k, v in a.items()}
            b[key][60] = value
            self.assertEqual(service_stops(b, 1)[0]['after_exit'], points[:1], key)
        a['PlayerCarInPitStall'][33:36] = 1
        self.assertEqual(service_stops(a, 1)[0]['after_exit'], [])

    def test_partial_or_interrupted_stalls(self):
        for key, index, value in [('PlayerCarInPitStall', slice(0, 15), 1),
                                  ('PlayerCarInPitStall', slice(30, None), 1),
                                  ('SessionTime', 18, 0), ('SessionTime', 19, np.nan),
                                  ('SessionNum', 24, 2), ('OnPitRoad', 22, 0)]:
            a = pit_data()
            a[key][index] = value
            self.assertEqual(service_stops(a, 10), [], key)
        del a['PlayerCarInPitStall']
        self.assertEqual(service_stops(a, 10), [])

    def test_no_future_or_previous_session_stops(self):
        a = pit_data()
        a['PlayerCarInPitStall'][32:36] = 1
        a['SessionNum'][65:] = 2
        laps = [dict(id=i, sample_start=i, sample_stop=i+4) for i in (1, 24, 30, 45, 71)]
        rows = summarize(a, laps, 10)['laps']
        self.assertEqual([r['stop_indices'] for r in rows.values()], [[], [], [0], [0, 1], []])


class WheelHistoryTests(unittest.TestCase):
    def histories(self, data, *starts):
        laps = [dict(id=i, sample_start=i, sample_stop=i+2) for i in starts]
        rows = summarize(data, laps, 10)['laps']
        return [r['wheel_history'] for r in rows.values()]

    def test_partial_change_persists_across_another_stop_and_ignores_future(self):
        a = pit_data()
        a['OnPitRoad'][56:65] = 1
        a['PlayerCarInPitStall'][58:62] = 1
        a['LFtempM'][59] = 500
        late, early, first = self.histories(a, 70, 5, 50)
        self.assertEqual(early['LF']['origin'], 'Log start')
        for h in (first, late):
            self.assertEqual(h['LF']['origin'], 'Stop 1')
            self.assertEqual(h['RF']['origin'], 'Log start')
            self.assertNotIn('LR', h)
        self.assertEqual(first['LF']['sample'], 20)
        self.assertEqual(first['LF']['distance_m'], 750.)
        self.assertAlmostEqual(first['LF']['outside_pit_s'], 1.)
        self.assertAlmostEqual(late['LF']['outside_pit_s'], 2.)
        self.assertEqual(late['LF']['peak_c'], 64.5)
        a['LFtempL'][50:] = 200
        a['LFodometer'][51:] = 0
        self.assertEqual(self.histories(a, 50)[0], first)

    def test_gaps_resets_and_partial_data_are_separate(self):
        a = pit_data()
        a['LFodometer'][45] = 0
        a['LFodometer'][52] = 15
        a['SessionNum'][60:] = 2
        a['LFodometer'][70] = np.nan
        a['SessionTime'][85:] += .4
        histories = self.histories(a, 46, 53, 61, 70, 76, 89)
        self.assertEqual([h.get('LF', {}).get('origin') for h in histories],
                         ['Reset', 'Distance drop', 'After break', None, 'After break', 'After break'])
        self.assertEqual(histories[-1]['LF']['sample'], 85)
        self.assertEqual(histories[-2]['RF']['sample'], 60)
        self.assertNotIn('peak_c', histories[2]['LF'])
        del a['SessionNum']
        self.assertEqual(self.histories(a, 46), [{}])
        json.dumps(histories, allow_nan=False)

    def test_thermal_gaps_do_not_invent_peaks_or_break_distance(self):
        a = pit_data()
        a['LFtempM'][42] = np.nan
        earlier, later = self.histories(a, 42, 49)
        self.assertIn('peak_c', earlier['LF'])
        self.assertNotIn('peak_c', later['LF'])
        self.assertEqual(later['LF']['sample'], 20)
        self.assertEqual(later['LF']['distance_m'], 735.)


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

    def test_tread_exposure_preserves_changing_hot_side(self):
        a = series()
        a['SessionTime'][:3] = [0., .25, 1.]
        a['LFtempL'][:3] = [80., 60., 80.]
        a['LFtempM'][:3] = [65., 71., 67.]
        a['LFtempR'][:3] = [60., 80., 60.]
        row = lap_readings(a, 0, 3, 2, True)['LF']
        self.assertEqual(row['tread_c'], [70., 68.75, 70.])
        self.assertEqual(row['edge_delta_c'], 0.)
        self.assertEqual(row['center_delta_c'], -1.25)
        self.assertEqual(row['spread_c'], 20.)
        a['LFtempR'][3:] = np.nan
        self.assertEqual(lap_readings(a, 0, 3, 2, True)['LF'], row)

    def test_tread_profile_requires_clock_support(self):
        for t in ([0., 0., 0.], [0., .5, 2.], [0., .5, .25], [0., np.nan, 1.]):
            a = series()
            a['SessionTime'][:3] = t
            row = lap_readings(a, 0, 3, 2, True)['LF']
            self.assertNotIn('tread_c', row)
            self.assertIn('surface_c', row)

    def test_channel_units_fixed_and_invalid_readings(self):
        self.assertEqual(channels({'LFtempL': dict(unit='F', count=1),
                                   'LFpressure': dict(unit='kPa', count=1),
                                   'RFpressure': dict(unit='kPa', count=2)}), ['LFpressure'])
        a = series()
        a['LFpressure'][74] = np.nan
        a['LFtempR'][70:80] = 78
        self.assertEqual(lap_readings(a, 70, 80, 2, True), {'RF': {'pressure_kpa': [195., 199.5]}})
