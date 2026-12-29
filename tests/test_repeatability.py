"""Event grouping must not turn laps, matching filenames or repeat imports into replicates."""
from pathlib import Path
import tempfile
import unittest

from calibration import inventory
from calibration_report import markdown
from repeatability import event_report, repeated_settings
from setup_evidence import source
from test_setup_evidence import run
from test_workspace import make_log


def record(key, event, setting, seconds, count=1):
    data = run(key, [40]*count)
    data['metadata']['setup_flat'] = {'Wing': str(setting)}
    for lap in data['laps']:
        lap['duration'] = seconds
    return {**source(data), 'session_group': event, 'recorded_at': key}


class RepeatabilityTests(unittest.TestCase):
    def test_event_weighting_pools_files_without_double_counting(self):
        a, b = record('a','one',8,99,5), record('b','one',9,100,4)
        extra = record('c','one',9,100,1)
        c, d = record('d','two',8,103), record('e','two',9,100)
        rows = [a, b, extra, b, c, d, record('f',None,8,90), record('g','three',9,98)]
        result = event_report(rows,a,b)
        self.assertEqual(result['used'], 2)
        self.assertEqual(result['excluded'], {'duplicate':1,'unknown_event':1})
        self.assertEqual(result['summary'], dict(median_s=1.,mad_s=2.,drop_event_s=[-1.,3.],faster=1,slower=1))
        self.assertEqual(result['events'][2]['reason'], 'Missing current setup')
        pairs = result['events'][0]['pairs']
        self.assertEqual(len(pairs), 5)
        for key in ('current','baseline'):
            self.assertEqual(len({p[key] for p in pairs}), 5)
        self.assertEqual(result, event_report(list(reversed(rows)),a,b))
        reverse = event_report(rows,b,a)
        self.assertEqual(reverse['summary']['median_s'], -1.)

    def test_no_cross_event_substitution_or_incompatible_entries(self):
        a, b = record('a','one',8,99),record('b','two',9,100)
        c, d = record('c','one',9,100),record('d','two',8,101)
        c['laps'][0]['fuel_start_l'] = 20
        d['analysis']['rules'] = 'old'
        x = event_report([a,b,c,d],a,b)
        self.assertEqual(x['used'], 0)
        self.assertIsNone(x['summary'])
        self.assertIn('condition checks',x['events'][0]['reason'])
        self.assertEqual(x['events'][1]['reason'],'Missing current setup')
        with self.assertRaises(ValueError):
            event_report([b,d],b,d)

    def test_drift_uses_earliest_reference_and_no_repeated_effect(self):
        a, b, c = [record(k,k,8,v) for k,v in zip('abc',[100,98,99])]
        x = event_report([c,b,a],c,b)
        self.assertEqual(x['mode'], 'drift')
        self.assertEqual([e['median_s'] for e in x['events']], [None,-2.,-1.])
        self.assertIsNone(x['summary'])
        self.assertEqual(len(repeated_settings([a,b,c])),1)

    def test_offline_repeated_comparison_and_markdown(self):
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for i in [11,12]:
                for setting in [3,4]:
                    path = Path(folder)/f'{i}-{setting}.ibt'
                    make_log(path, arb=setting, event_id=i)
                    files.append(path)
            report = inventory(files)
            studies = report['repeatability']
            self.assertEqual(len(studies), 3)
            self.assertEqual(studies[-1]['summary']['median_s'], 0.)
            self.assertIn('Event median +0.0000 s',markdown(report))
