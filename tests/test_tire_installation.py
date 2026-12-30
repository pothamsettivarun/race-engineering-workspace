"""Tire changes are local evidence, never serial numbers."""
import unittest

import numpy as np

from stint_evidence import screened_pairs, summarize
from test_tire_history import pit_data
from tire_history import WHEELS, installation, installation_check


def lap(*origins):
    history = {w: {'origin': o} for w, o in zip(WHEELS, origins)}
    return {'tire_installation': installation(history)}


class TireInstallationTests(unittest.TestCase):
    def test_partial_change_grouping_and_two_distinct_local_stop_numbers(self):
        a = lap('Stop 9', 'Log start', 'Stop 9', 'Log start')
        b = lap('Stop 1', 'Log start', 'Stop 1', 'Log start')
        self.assertEqual(a['tire_installation'], dict(status='Partial change',
                         groups=[dict(stop=9, wheels=['LF', 'LR'])], initial=['RF', 'RR'], unresolved=[]))
        self.assertIsNone(installation_check(a, b, None))
        c = lap('Log start', 'Stop 1', 'Log start', 'Stop 1')
        self.assertIn('Different', installation_check(a, c, None))
        d = lap(*['Log start']*4)
        self.assertIn('only one', installation_check(a, d, None))
        self.assertIn('either', installation_check(d, d, None))

    def test_full_and_split_changes_preserve_numeric_order(self):
        a = lap('Stop 9', 'Stop 10', 'Stop 9', 'Stop 10')
        b = lap('Stop 2', 'Stop 5', 'Stop 2', 'Stop 5')
        c = lap('Stop 5', 'Stop 2', 'Stop 5', 'Stop 2')
        d = lap(*['Stop 1']*4)
        self.assertEqual(a['tire_installation']['status'], 'Split changes')
        self.assertEqual(d['tire_installation']['status'], 'Four together')
        self.assertIsNone(installation_check(a, b, None))
        for other in [c, d]:
            self.assertIn('Different', installation_check(a, other, None))

    def test_missing_history_break_or_reset_cannot_identify_a_change(self):
        for tail in [[], ['Reset'], ['Distance drop'], ['After break']]:
            a = lap('Stop 1', 'Stop 1', 'Stop 1', *tail)
            self.assertEqual(a['tire_installation']['unresolved'], ['RR'])
            self.assertIn('interrupted', installation_check(a, a, None))

    def test_native_changes_lap_scope_and_compound_distance_requirements(self):
        data = pit_data()
        data['PlayerTireCompound'] = np.zeros(101)
        for w in ('LR', 'RR'):
            data[w+'odometer'] = data['RFodometer'].copy()
        laps = [dict(id=1, sample_start=3, sample_stop=9), dict(id=2, sample_start=45, sample_stop=54)]
        a = summarize(data, laps, 10)
        self.assertEqual(a['laps']['1']['tire_installation']['status'], 'Log start only')
        self.assertEqual(a['laps']['2']['tire_installation']['groups'], [dict(stop=1, wheels=['LF'])])
        pairs = [dict(current=2, baseline=2)]
        self.assertNotIn('installation', screened_pairs(pairs, a, a)[0])
        for key, value in [('PlayerTireCompound', 1.), ('RFodometer', 1001.)]:
            other = {**data, key: data[key]+value}
            checks, = screened_pairs(pairs, summarize(other, laps, 10), a)
            self.assertIn('tires', checks)
            self.assertIn('installation', checks)
