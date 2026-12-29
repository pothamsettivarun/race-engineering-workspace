"""Exercise individual wheels, gaps, matching screens and setup chronology."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

import server
from stint_evidence import summarize, screen, WHEELS
from test_workspace import make_log


def data():
    return {'SessionTime': np.arange(12)/10, 'SessionNum': np.zeros(12),
            'OnPitRoad': np.zeros(12), 'PlayerCarInPitStall': np.zeros(12),
            'CarDistAhead': np.full(12, 31.), 'CarDistBehind': np.full(12, 30.),
            'dcBrakeBias': np.full(12, 55.), 'dcABS': np.full(12, 3.),
            'dcTractionControl': np.full(12, 2.), 'PlayerTireCompound': np.zeros(12),
            **{k+'odometer': np.arange(12)+5000. for k in WHEELS}}


def row(signals):
    return summarize(signals, [dict(id=3, sample_start=2, sample_stop=10)], 10)['laps']['3']


class StintEvidenceTests(unittest.TestCase):
    def test_nearby_and_unknown_are_distinct(self):
        x = data()
        a = row(x)
        self.assertEqual(screen(a, a), {})
        x['CarDistAhead'][10] = 0
        self.assertEqual(screen(a, row(x)), {})
        x['CarDistAhead'][9] = 500000
        self.assertIn('Incomplete', screen(a, row(x))['traffic'])
        x['CarDistAhead'][8] = 0
        self.assertEqual(row(x)['traffic']['CarDistAhead']['near_samples'], 1)
        self.assertIn('Nearby', screen(a, row(x))['traffic'])
        del x['CarDistAhead']
        self.assertIn('Incomplete', screen(a, row(x))['traffic'])

    def test_single_wheel_and_control(self):
        x = data()
        a = row(x)
        x['RFodometer'] += 1000
        self.assertFalse(screen(a, row(x)))
        x['RFodometer'] += .1
        self.assertIn('tires', screen(a, row(x)))
        x['dcABS'][4] = 1
        self.assertIn('changed', screen(a, row(x))['controls'])
        x['dcABS'][5] = np.nan
        self.assertIn('unavailable', screen(a, row(x))['controls'])
        x['PlayerTireCompound'][4] = 1
        x['RFodometer'] -= 1000
        self.assertIn('Compound', screen(a, row(x))['tires'])

    def test_pit_exit_does_not_reset_other_wheels(self):
        x = data()
        x['OnPitRoad'][2:5] = 1
        x['PlayerCarInPitStall'][3] = 1
        x['LRodometer'][3:] -= 5000
        result = summarize(x, [dict(id=0, sample_start=5, sample_stop=10)], 10)
        self.assertEqual(result['running_periods'], [0, 5])
        self.assertEqual(result['resets'], [dict(sample=3, wheel='LR', time_s=.3,
                                                before_m=5002, after_m=3, in_stall=True)])
        lap = result['laps']['0']
        self.assertEqual(lap['stint'], 2)
        self.assertEqual(lap['odometer_m']['RR'], 5005)
        self.assertNotIn('LR', row(x)['odometer_m'])

    def test_discontinuity_is_not_service(self):
        for key, value in [('SessionTime', 12), ('SessionNum', 1)]:
            x = data()
            x[key][4:] += value
            x['LRodometer'][4:] -= 5000
            self.assertFalse(summarize(x, [], 10)['resets'])
            self.assertEqual(set(screen(row(x), row(data()))), {'tires', 'controls', 'traffic'})
        with self.assertRaises(ValueError):
            summarize(x, [dict(id=1, sample_start=2, sample_stop=13)], 10)

    def test_timeline_deduplicates_originals_and_separates_builds(self):
        original = server.DATA
        with tempfile.TemporaryDirectory() as tmp:
            try:
                server.DATA = Path(tmp)/'data'
                path = Path(tmp)/'run.ibt'
                make_log(path)
                first = server.import_run(path)
                server.import_run(path)
                make_log(path, arb=2)
                second = server.import_run(path)
                second['metadata']['recorded_at'] = '2026-10-01T00:00:00+00:00'
                server.save_run(second)
                events = server.setup_timeline(first['id'])['events']
                self.assertEqual([e['id'] for e in events], [first['id'], second['id']])
                self.assertTrue(events[1]['same_name_different_values'])
                self.assertEqual(len(events[1]['changes']), 1)
                second['metadata']['build'] = 'different'
                server.save_run(second)
                self.assertEqual(len(server.setup_timeline(first['id'])['events']), 1)
            finally:
                server.DATA = original
