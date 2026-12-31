import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from analysis import analyze
from disturbances import detect,review
from recordings import retain
from test_wheel_inspection import wheel_log


def fixture():
    n = 101
    return dict(sample=list(range(100,100+n)),distance=list(range(n)),elapsed=np.arange(n)/100,breaks=[],rate=100,
        channels={k:dict(values=np.zeros(n)) for k in ['LFshockVel','LFrideHeight','LFshockDefl','VertAccel',
                                                      'Brake','SteeringWheelAngle','Throttle']})


class DisturbanceTests(unittest.TestCase):
    def test_double_hit_then_separate_hit_and_driver_inputs(self):
        row = fixture()
        c = row['channels']
        c['LFshockVel']['values'][[30,35,36,60]] = [200,240,-260,400]
        c['VertAccel']['values'][38] = 201.09
        c['Brake']['values'][36] = 75
        c['Throttle']['values'][61] = 40
        c['SteeringWheelAngle']['values'][40] = np.nan
        a,b = detect(row)['events']
        self.assertEqual((a['kind'],a['sample'],a['start'],a['hits']),('supported',136,130,3))
        self.assertEqual((a['accel_sample'],a['recovery'],a['before'],a['after']),(138,137,111,161))
        self.assertEqual(a['changes'],{'Brake':-75,'Throttle':40})
        self.assertEqual(b['kind'],'isolated')
        self.assertIsNone(b['accel'])

    def test_gaps_stop_corroboration_and_recovery(self):
        for boundary in ('clock','missing'):
            row = fixture()
            c = row['channels']
            c['LFshockVel']['values'][[25,27]] = 250
            c['VertAccel']['values'][27] = 30
            if boundary=='clock':
                row['breaks'] = [26]
            else:
                c['LFshockVel']['values'][26] = np.nan
            result = detect(row)
            self.assertEqual(len(result['coverage']['LF']),2)
            self.assertEqual(result['coverage']['RR'],[])
            a,b = result['events']
            self.assertIsNone(a['accel'])
            self.assertIsNone(a['recovery'])
            self.assertIsNone(a['after'])
            self.assertIsNone(b['before'])
            self.assertEqual(b['kind'],'isolated')

    def test_timing_line_keeps_partial_excursions_separate(self):
        first,second = fixture(),fixture()
        first['channels']['LFshockVel']['values'][-2:] = 230
        second['channels']['LFshockVel']['values'][:2] = -255
        a,b = [detect(r)['events'][0] for r in (first,second)]
        self.assertIsNone(a['recovery'])
        self.assertIsNone(b['before'])
        self.assertEqual((a['hits'],b['hits']),(2,2))

    def test_height_spike_is_distinct_and_suppressed_across_cut(self):
        row = fixture()
        row['channels']['LFrideHeight']['values'][9:12] = [61,615,62]
        row['channels']['LFshockDefl']['values'][:] = 28.
        e, = detect(row)['events']
        self.assertEqual((e['sample'],e['kind'],e['deflection_span']),(110,'height',0))
        row['breaks'] = [10]
        self.assertFalse(detect(row)['events'])

    def test_original_ibt_passes_include_exclusions_and_event_free_wheel(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp)
            path = data/'wheel.ibt'
            wheel_log(path)
            run = dict(analyze(path),id='test',recording=retain(data,path),notes={'excluded_laps':[1]})
            r = review(data,run)
            json.dumps(r,allow_nan=False)
            a,b,c = r['laps'][:3]
            self.assertTrue(any(e['kind']=='supported' for e in a['events']))
            self.assertTrue(any(e['kind']=='height' and e['sample']==720 for e in a['events']))
            self.assertFalse(b['eligible'])
            self.assertTrue(c['coverage']['LF'])
            self.assertFalse(any(e['wheel']=='LF' for e in c['events']))
