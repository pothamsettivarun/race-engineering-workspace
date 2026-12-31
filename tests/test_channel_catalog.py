import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import analyze
from channel_catalog import describe, query
from recordings import open_recording, retain
from telemetry import IBT
from test_recording_quality import timed_log


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        path = self.root/'catalog.ibt'
        timed_log(path,rate=10,edits={38:dict(LFrideHeight=float('nan')),55:dict(SessionTime=5.56)})
        self.run_data = dict(analyze(path),id='example',recording=retain(self.root,path))
        self.log = open_recording(self.root,self.run_data)

    def ask(self,**options):
        return query(self.root,self.run_data,dict({'lap_ids':[0,1]},**options))

    def test_metadata_does_not_read_samples_and_unit_conversion_is_explicit(self):
        with patch.object(IBT,'read_samples',side_effect=AssertionError):
            rows = {r['name']:r for r in self.ask()['channels']}
        self.assertEqual(len(rows),len(self.log.headers))
        self.assertEqual(rows['LFrideHeight']['factor'],1)
        self.assertEqual(rows['Speed']['display'],'km/h')
        self.assertEqual(rows['Brake']['factor'],100)
        for name,unit,expected in [('LFshockVel','m/s','mm/s'),('RRrideHeight','m','mm'),
                                   ('RFshockDefl','m','mm'),('HFshockVel','other','other'),
                                   ('Other','%','%')]:
            with patch.dict(self.log.headers,{name:dict(type=4,count=1,unit=unit)}):
                c = describe(self.log,name)
                self.assertEqual(c['display'],expected)
                self.assertEqual(c['factor'],1000 if expected.startswith('mm') else 1)

    def test_two_laps_retain_peaks_and_gaps_before_reduction(self):
        result = self.ask(channel='LFrideHeight',pixels=40)
        json.dumps(result,allow_nan=False)
        a,b = result['rows']
        self.assertEqual((a['invalid_sample_count'],b['invalid_sample_count']),(1,0))
        self.assertEqual(a['trace']['kind'],'envelope')
        self.assertEqual([r['trace']['min']['sample'] for r in (a,b)],[37,637])
        self.assertIn(None,a['trace']['y'])
        self.assertEqual(a['timing_breaks'],1)
        self.assertIn(55,[a['trace']['sample'][i] for i in a['trace']['breaks']])
        self.assertAlmostEqual(a['min'],-.01995)
        self.assertIsNone(self.ask(channel='SessionFlags')['rows'][0]['mean'])
        self.assertEqual(result['channel']['rate'],10)

    def test_only_requested_signal_range_is_read(self):
        with patch.object(self.log,'read_samples',wraps=self.log.read_samples) as read:
            a,b = self.ask(channel='Brake',distance_range=[6.1,6.3])['rows']
            self.assertEqual([c.args for c in read.call_args_list if c.args[0]==['Brake']],
                             [(['Brake'],37,38),(['Brake'],637,638)])
        self.assertAlmostEqual(a['max'],98,places=4)
        self.assertEqual(b['valid_sample_count'],1)
        self.assertEqual(self.ask(channel='LFrideHeight',distance_range=[6.31,6.35])['rows'][0]['status'],'invalid')
        self.assertEqual(self.ask(channel='Speed',distance_range=[99.99,100])['rows'][0]['status'],'empty')

    def test_distinct_unavailable_reasons(self):
        self.assertEqual(self.ask(channel='NoSuch')['status'],'missing')
        with patch.dict(self.log.headers,{'A':dict(type=4,count=4,unit='m'),'B':dict(type=0,count=1,unit='')}):
            for name,status in [('A','array'),('B','text')]:
                self.assertEqual([r['status'] for r in self.ask(channel=name)['rows']],[status,status])
        self.run_data['recording']['sha256']='a'*64
        self.assertEqual(self.ask()['status'],'unverified')
        self.run_data.pop('recording')
        self.assertEqual(self.ask()['status'],'summary')

    def test_bad_request(self):
        for args in [dict(lap_ids=[True]),dict(lap_ids=[9]),dict(lap_ids=[1,2,3]),
                     dict(channel=['Speed']),dict(distance_range=[2,1]),dict(pixels=9999)]:
            with self.assertRaises(ValueError):
                self.ask(**args)
