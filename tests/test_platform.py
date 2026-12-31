import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from analysis import analyze
from recordings import open_recording, retain
from test_wheel_inspection import wheel_log
from wheel_inspection import PLATFORM, platform_channels, query


def inputs(*values):
    return {k+'rideHeight':dict(status='available',values=v) for k,v in zip(('LF','RF','LR','RR'),values)}


class PlatformTests(unittest.TestCase):
    def test_hand_calculated_motion(self):
        # Symmetric heave, fore-aft, right high, diagonal and one negative reading.
        raw = inputs([45,30,30,60,-10],[45,30,50,40,30],[45,50,30,40,50],[45,50,50,60,70])
        channels = platform_channels(raw,5)
        expected = dict(FrontMean=[45,30,40,50,10],RearMean=[45,50,40,50,60],
                        PlatformMean=[45,40,40,50,35],RearMinusFront=[0,20,0,0,50],
                        FrontSplit=[0,0,20,-20,40],RearSplit=[0,0,20,20,20],Diagonal=[0,0,0,20,-10])
        self.assertEqual(set(channels),set(expected))
        for name,values in expected.items():
            self.assertEqual(channels[name]['values'],values)
            self.assertEqual(channels[name]['display'],'mm')

    def test_native_platform_formulas_at_two_sample_rates(self):
        with tempfile.TemporaryDirectory() as root:
            for rate in (60, 120):
                with self.subTest(rate=rate):
                    path = Path(root)/f'platform-{rate}.ibt'
                    wheel_log(path, rate=rate)
                    run = dict(analyze(path), id='test', recording=retain(root, path))
                    row = query(root, run, dict(lap_ids=[0], distance_range=[39.,41.], include_platform=True))
                    self.assertEqual(row['rate'], rate)
                    keys = [wheel+'rideHeight' for wheel in ('LF','RF','LR','RR')]
                    raw = open_recording(root, run).read_samples(keys)
                    a,b,c,d = [raw[key][row['sample']].astype(float)*1000 for key in keys]
                    values = dict(FrontMean=(a+b)/2, RearMean=(c+d)/2, PlatformMean=(a+b+c+d)/4,
                                  RearMinusFront=(c+d-a-b)/2, FrontSplit=b-a, RearSplit=d-c,
                                  Diagonal=(a+d-b-c)/2)
                    self.assertEqual(set(values), set(PLATFORM))
                    for key, expected in values.items():
                        np.testing.assert_allclose(row['channels'][key]['values'], expected, atol=1e-10, rtol=0)
                    self.assertEqual(row['sample'][np.argmax(values['Diagonal'])], 24*rate)

    def test_dependencies_and_no_zero_fill(self):
        raw = inputs([None,10],[20,20],[30,30],[40,40])
        c = platform_channels(raw,2)
        self.assertEqual(c['PlatformMean']['values'],[None,25])
        self.assertEqual(c['FrontSplit']['invalid'],1)
        self.assertEqual(c['RearMean']['values'],[35,35])
        raw['RRrideHeight'] = dict(status='missing')
        c = platform_channels(raw,2)
        self.assertEqual(c['Diagonal']['unavailable'],{'RRrideHeight':'missing'})
        self.assertNotIn('values',c['RearSplit'])
        self.assertEqual(c['FrontMean']['values'],[None,15])
        raw['LFrideHeight']['values'] = [None,10,20]
        with self.assertRaises(ValueError):
            platform_channels(raw,2)

    def test_tick_identity_native_angles_and_unknown_units(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'fixture.ibt'
            wheel_log(path,rate=10)
            run = dict(analyze(path),id='test',recording=retain(root,path))
            log = open_recording(root,run)
            args = dict(lap_ids=[0],distance_range=[39.,41.])
            base = query(root,run,args)
            with self.assertRaises(ValueError):
                query(root,run,dict(args,include_platform='true'))
            args['include_platform'] = True
            result = query(root,run,args)
            json.dumps(result,allow_nan=False)
            for key in ('sample','elapsed','distance','breaks'):
                self.assertEqual(base[key],result[key])
            c = result['channels']
            self.assertEqual(len(c),20)
            self.assertEqual(result['sample'][np.argmax(c['Diagonal']['values'])],240)
            for angle in ('Pitch','Roll'):
                self.assertEqual(c[angle]['display'],'°')
                raw = log.read_samples([angle])[angle][result['sample']]
                np.testing.assert_allclose(c[angle]['values'],np.rad2deg(raw.astype(float)))
            with patch.dict(log.headers['RFrideHeight'],unit='unknown'):
                channels = query(root,run,args)['channels']
            for name in PLATFORM:
                self.assertEqual(channels[name]['status'],'available' if name in ('RearMean','RearSplit') else 'unavailable')
            self.assertEqual(channels['Roll']['status'],'available')
