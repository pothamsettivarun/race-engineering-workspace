"""Condition matching is deterministic and never selects a lap on pace."""
import copy
import itertools
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from calibration import control_events, inventory, session_group
from calibration_report import markdown
from setup_evidence import _minimum_cost, matched_report, snapshot
from test_workspace import make_log


def run(key, fuels=(40, 38, 36)):
    return dict(id=key, notes={'excluded_laps': []}, recording={'sha256': key * 64},
                analysis=dict(version='test', importer='test', rules='test'),
                metadata=dict(track_id=1, car_id=12, configuration='', build='2026',
                              setup_name=r'private\folder\example.sto', setup_flat={}),
                laps=[dict(id=i, number=i+1, session=0, eligible=True, reasons=[], duration=100+i,
                           metrics=dict(fuel_start_l=fuel, TrackTemp=30, TrackWetness=1))
                      for i, fuel in enumerate(fuels)])


class Matching(unittest.TestCase):
    def test_exhaustive_small_graphs(self):
        # Independent oracle enumerates every subset of edges on each 2 x 3 graph.
        for mask in range(64):
            edges = [(i//3, i%3, i*i % 4) for i in range(6) if mask & (1 << i)]
            choices = [(-k, sum(e[2] for e in selected)) for k in range(3)
                       for selected in itertools.combinations(edges, k)
                       if len({e[0] for e in selected}) == len({e[1] for e in selected}) == k]
            found = _minimum_cost(2, 3, edges)
            costs = {(i, j): c for i, j, c in edges}
            self.assertEqual((-len(found), sum(costs[pair] for pair in found)), min(choices))
            for side in [0, 1]:
                self.assertEqual(len(found), len({p[side] for p in found}))

    def test_reassignment_and_ties_do_not_use_times(self):
        a, b = run('a', [10, 9]), run('b', [10, 11])
        pairs = matched_report(a, b)['pairs']
        self.assertEqual([(p['current'], p['baseline']) for p in pairs], [(0, 1), (1, 0)])
        a, b = run('a', [10]*3), run('b', [10]*3)
        ids = lambda: [p['baseline'] for p in matched_report(a, b)['pairs']]
        expected = ids()
        a['laps'][0]['duration'] = 999
        self.assertEqual(ids(), expected)

    def test_manual_and_automatic_exclusions(self):
        a, b = run('a'), run('b')
        a['notes']['excluded_laps'] = [0]
        a['laps'][1].update(eligible=False, reasons=['Pit lane'])
        report = matched_report(a, b)
        self.assertEqual(report['current']['setup_label'], 'example')
        manual, pit = report['current']['omitted']
        self.assertTrue(manual['manual'])
        self.assertEqual(pit['reasons'], ['Pit lane'])
        self.assertEqual(len(report['pairs']), 1)
        self.assertEqual(len(report['unmatched']), 2)
        self.assertIsNone(report['mad_s'])
        self.assertIsNone(report['leave_one_out_s'])

    def test_overlap_and_ambiguity(self):
        a, b = run('a', [41, 41]), run('b', [40])
        for lap in a['laps']:
            lap['metrics']['TrackTemp'] = 32
        r = matched_report(a, b)
        self.assertEqual(len(r['pairs']), 1)
        self.assertIn('used', r['unmatched'][0]['reason'])
        for field, value, reason in [('TrackTemp', 32.01, 'temperature'), ('fuel_start_l', 41.01, 'fuel'),
                                     ('TrackWetness', 2, 'Wetness'), ('TrackWetness', 1.5, 'ambiguous'),
                                     ('TrackWetness', 0, 'ambiguous'), ('TrackTemp', float('nan'), 'Missing'),
                                     ('fuel_start_l', -1, 'invalid')]:
            changed = copy.deepcopy(a)
            for lap in changed['laps']:
                lap['metrics'][field] = value
            result = matched_report(changed, b)
            self.assertIn(reason, result['unmatched'][0]['reason'])
            self.assertIsNone(result['median_s'])
            self.assertTrue(result['reason'])
            json.dumps(result, allow_nan=False)

    def test_incompatible_or_unknown_provenance(self):
        for field, value in [('car_id', None), ('track_id', 2), ('configuration', 'shortcut'),
                             ('build', 'Unknown'), ('build', '2025')]:
            a = run('a')
            a['metadata'][field] = value
            self.assertTrue(matched_report(a, run('b'))['reason'])
        a, b = run('a'), run('b')
        b['recording'] = a['recording']
        self.assertIn('different recordings', matched_report(a, b)['reason'])
        b['recording'] = {}
        self.assertIn('original', matched_report(a, b)['reason'])
        b = run('b')
        b['analysis']['rules'] = 'legacy'
        self.assertIn('Reanalyze', matched_report(a, b)['reason'])

    def test_sensitivity_and_direction(self):
        a, b = run('a'), run('b')
        for lap, diff in zip(a['laps'], [-2, -1, 4]):
            lap['duration'] += diff
        result = matched_report(a, b)
        self.assertEqual(result['median_s'], -1)
        self.assertEqual(result['mad_s'], 1)
        self.assertEqual(result['faster'], 2)
        self.assertEqual(result['leave_one_out_s'], [-1.5, 1.5])
        self.assertEqual(matched_report(b, a)['median_s'], 1)

    def test_snapshot_readouts_do_not_identify_setup(self):
        a, b = run('a'), run('b')
        a['metadata']['setup_flat'] = {'Wing': '8', 'Rear / FuelLevel': '20 L',
                                      'AeroBalanceCalc / FrontDownforce': '42%', 'LastHotPressure': '150'}
        b['metadata']['setup_flat'] = {'Wing': '8'}
        self.assertEqual(snapshot(a)['candidate_sha256'], snapshot(b)['candidate_sha256'])
        b['metadata']['setup_flat']['Wing'] = '9'
        self.assertNotEqual(snapshot(a)['candidate_sha256'], snapshot(b)['candidate_sha256'])
        self.assertEqual([v['group'] for v in matched_report(a, b)['changes']],
                         ['candidates', 'load', 'readouts', 'readouts'])


class Inventory(unittest.TestCase):
    def test_event_and_control_gaps(self):
        for v in (0, -1, None, 'unknown'):
            self.assertIsNone(session_group({'SubSessionID': v}))
        self.assertEqual(session_group({'SubSessionID': 123}), session_group({'SubSessionID': '123'}))
        self.assertNotEqual(session_group({'SubSessionID': 123}), session_group({'SubSessionID': 124}))
        events = control_events({'dcABS': np.array([1, 1, 2, np.nan, np.nan, 1])}, np.arange(6)/2)
        self.assertEqual([(v['sample'], v['time_s'], v['value']) for v in events['dcABS']],
                         [(0, 0, 1), (2, 1, 2), (3, 1.5, None), (5, 2.5, 1)])

    def test_repeated_originals_are_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'a.ibt', Path(tmp)/'b.ibt'
            make_log(a)
            make_log(b, arb=3, pit=True)
            x = inventory([a, b, a], track_id='1')
            y = inventory([b, a, b])
            self.assertEqual(x, y)
            self.assertEqual(x['duplicate_inputs'], 1)
            self.assertEqual(len(x['comparisons'][0]['pairs']), 2)
            self.assertEqual(x['comparisons'][0]['session_relation'], 'unknown')
            self.assertFalse(inventory([a], car_id='7')['records'])
            text = markdown(x)
            self.assertIn('Pit lane', text)
            self.assertIn('ArbSetting', text)
            self.assertNotIn(tmp, text)
            json.dumps(x, allow_nan=False)
