import json
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from analysis import analyze
from recordings import open_recording, retain
from telemetry import IBT
from test_recording_quality import timed_log
from wheel_inspection import query


def wheel_log(path,*,missing=None,rate=60):
    """Generate distinct wheel signals and a closed GPS lap with an isolated RF dip."""
    timed_log(path,rate=rate)
    log = IBT(path,False)
    raw = path.read_bytes()
    fields = struct.unpack_from('<10i',raw)
    info = raw[fields[5]:fields[5]+fields[4]]
    table = bytearray(raw[fields[7]:fields[7]+144*fields[6]])
    lf = list(log.headers).index('LFrideHeight')
    table[144*lf+112] = ord('m')
    omitted = (missing,) if isinstance(missing,str) else (missing or ())
    extra = {w+k:unit for k,unit in [('shockVel','m/s'),('rideHeight','m')]
             for w in ('LF','RF','LR','RR') if w+k not in ('LFrideHeight',*omitted)}
    extra.update(Lat='deg',Lon='deg',Pitch='rad',Roll='rad')
    extra.update(VertAccel='m/s^2',**{w+'shockDefl':'m' for w in ('LF','RF','LR','RR')})
    for key in omitted:
        extra.pop(key,None)
    for i,(name,unit) in enumerate(extra.items()):
        h = bytearray(144)
        struct.pack_into('<iii',h,0,4,log.row_size+4*i,1)
        h[16:16+len(name)] = name.encode()
        h[112:112+len(unit)] = unit.encode()
        table.extend(h)
    header = bytearray(raw[:144])
    stride = log.row_size+4*len(extra)
    struct.pack_into('<ii',header,20,144+len(table),fields[6]+len(extra))
    struct.pack_into('<i',header,36,stride)
    struct.pack_into('<i',header,52,144+len(table)+len(info))
    rows = bytearray(stride*log.count)
    for i in range(log.count):
        off = log.data_offset+i*log.row_size
        rows[i*stride:i*stride+log.row_size] = raw[off:off+log.row_size]
        t = (i%(rate*60))/rate
        lap = i//(rate*60)
        a = t*math.pi/30
        phase = t-.25*lap
        brake = max(0.,math.cos(phase*.72))**6
        values = dict(Brake=brake,Throttle=1-.9*brake,SteeringWheelAngle=.6*math.sin(phase*.7),
                      Pitch=.008*math.sin(phase*.9),Roll=.012*math.cos(phase*.7),
                      Lat=39.8+.006*math.cos(a)+.002*math.sin(3*a),Lon=-86.2+.007*math.sin(a))
        for j,w in enumerate(('LF','RF','LR','RR')):
            values[w+'shockDefl'] = .028+.003*math.sin(4*phase)
            s = phase-.07*j
            bump = math.exp(-((s-24)/.24)**2)
            values[w+'shockVel'] = .033*math.sin(4*s)+.018*math.sin(13*s)+.29*bump*math.sin(26*s)
            values[w+'rideHeight'] = .05+.004*j+.007*math.sin(s*1.6)-.012*brake-.03*bump
        values['VertAccel'] = 9.81+191.28*math.exp(-((phase-24.07)/.07)**2)
        if lap==2:
            values['LFshockVel'] = .012*math.sin(t)
        if i==12*rate:
            values['RFrideHeight'] = .615
        if i==24*rate:
            values['RFrideHeight'] = -.03077
        for key in ('LFrideHeight','Brake','Throttle','SteeringWheelAngle'):
            struct.pack_into('<f',rows,i*stride+log.headers[key]['offset'],values[key])
        struct.pack_into('<'+'f'*len(extra),rows,i*stride+log.row_size,*(values[k] for k in extra))
    path.write_bytes(header+table+info+rows)


class WheelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        path = self.data/'wheel.ibt'
        wheel_log(path,missing='RRshockVel',rate=10)
        self.run_data = dict(analyze(path),id='test',recording=retain(self.data,path))
        self.log = open_recording(self.data,self.run_data)

    def ask(self,**opts):
        return query(self.data,self.run_data,dict({'lap_ids':[0],'distance_range':[39,41]},**opts))

    def test_aligned_native_samples_and_missing_lane(self):
        with patch.object(self.log,'read_samples',wraps=self.log.read_samples) as read:
            r = self.ask()
            self.assertEqual(read.call_count,2)
            self.assertEqual(read.call_args.args[1:],(r['sample'][0],r['sample'][-1]+1))
        json.dumps(r,allow_nan=False)
        self.assertEqual(r['channels']['RRshockVel']['status'],'missing')
        self.assertEqual(len(r['channels']),11)
        for c in r['channels'].values():
            if c['status']=='available':
                self.assertEqual(len(c['values']),len(r['sample']))
        v = r['channels']['RFrideHeight']['values']
        i = int(np.argmin(v))
        self.assertAlmostEqual(v[i],-30.77,places=4)
        self.assertEqual((r['sample'][i],r['elapsed'][i]),(240,24.))
        self.assertAlmostEqual(r['distance'][i],40.,places=4)
        self.assertEqual(self.ask(lap_ids=[1])['sample'][i],840)

    def test_breaks_unknown_units_and_invalid_readings(self):
        original = self.log.read_samples
        def changed(names,start,stop):
            a = original(names,start,stop)
            if 'SessionTime' in a:
                a['SessionTime'][240] += .06
            if 'Brake' in a:
                a['Brake'][0] = np.nan
                a['LFshockVel'][:] = np.nan
                a['SessionNum'][3:] += 1
            return a
        with patch.object(self.log,'read_samples',side_effect=changed),patch.dict(self.log.headers['RFrideHeight'],unit='?'):
            r = self.ask()
        self.assertIn(r['sample'].index(240),r['breaks'])
        self.assertIn(3,r['breaks'])
        self.assertIsNone(r['channels']['Brake']['values'][0])
        self.assertEqual(r['channels']['RFrideHeight']['status'],'units')
        self.assertEqual(r['channels']['LFshockVel']['status'],'invalid')

    def test_bounds_and_recording(self):
        for args in [dict(lap_ids=[0,1]),dict(distance_range=[80,2]),dict(lap_ids=[False])]:
            with self.assertRaises(ValueError):
                self.ask(**args)
        with patch('wheel_inspection.MAX_SAMPLES',3):
            self.assertEqual(self.ask()['status'],'too_large')
        self.assertEqual(self.ask(distance_range=[99.99,100])['status'],'empty')
        self.run_data.pop('recording')
        self.assertEqual(self.ask()['status'],'summary')

    def test_histogram_context_stops_at_lap_edges(self):
        r = self.ask(include_edges=True)
        self.assertLess(r['distance'][0],39)
        self.assertGreater(r['distance'][-1],41)
        self.assertEqual(r['sample'][1:-1],self.ask()['sample'])
        full = self.ask(include_edges=True,distance_range=[0,100])
        self.assertEqual(full['sample'],list(range(600)))
        with self.assertRaises(ValueError):
            self.ask(include_edges=1)
