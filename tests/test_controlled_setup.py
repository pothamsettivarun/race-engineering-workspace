"""Crossover direction, exclusion and actual setup controls."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from controlled_setup import build, score
from stint_evidence import CONTROLS, TRAFFIC
from test_repeatability import record
from tire_history import WHEELS


def source(k, group, wing, duration):
    row = record(k,group,wing,duration,3)
    row['recorded_at'] = f'2026-10-{ord(k)-96:02d}T12:00:00+00:00'
    row['setup']['candidates']['Toe']='1'
    def lap():
        return dict(samples=10,continuous=True,stop_indices=[],sample_start=1,
                    wheel_history={w:dict(sample=0) for w in WHEELS},
                    odometer_m=dict.fromkeys(WHEELS,100.),
                    settings={x:dict(complete=True,start=1,changed=False) for x in (*CONTROLS,'PlayerTireCompound')},
                    traffic={k:dict(known_samples=10,near_samples=0) for k in TRAFFIC})
    row['context']=dict(service_stops=[],laps={str(x['id']):lap() for x in row['laps']})
    return row


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.a,self.b = source('a','dev',1,110),source('b','dev',2,100)
        self.b['setup']['candidates']['Toe']='2'
        self.plan = build([self.a,self.b],self.b,self.a,'Wing')
        self.rows = [source('c','one',1,100),source('d','one',2,99),
                     source('e','two',2,105),source('f','two',1,103)]

    def test_isolation_order_spread_and_service(self):
        p=self.plan['plan']
        self.assertEqual(p['variant'],{'Wing':'2','Toe':'1'})
        self.assertEqual(p['library']['represented'],0)
        result=score(self.plan,self.rows[::-1])
        self.assertEqual(result['provisional'],dict(status='scored',median_s=.5,spread_s=3.,
                                                   sign_reversal=True,second_run_effect_s=-1.5))
        self.assertEqual(result['documented']['status'],'insufficient')
        with tempfile.TemporaryDirectory() as folder:
            for r in self.rows:
                sha = r['recording_sha256']
                sheet=dict(recording_sha256=sha,version=1,entries=[
                    dict(sample=0,wheel=w,tire=w,state='new',source='book') for w in WHEELS])
                (Path(folder)/(sha+'.json')).write_text(json.dumps(sheet),encoding='utf8')
            strict=score(self.plan,self.rows,folder)
            self.assertEqual(strict['documented'],result['provisional'])
        self.assertNotIn('documented_tires',self.rows[0]['context']['laps']['0'])

    def test_no_uncontrolled_or_leaked_results(self):
        for key,val in [('session_group',None),('session_group','dev'),('recorded_at',self.a['recorded_at']),('track_id',55),
                        ('recording_sha256','a'*64),('recorded_at',self.rows[1]['recorded_at'])]:
            rows=copy.deepcopy(self.rows)
            rows[0][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                score(self.plan,rows)
        with self.assertRaises(ValueError):
            score(self.plan,self.rows[:-1])
        with self.assertRaises(ValueError):
            score(build([self.a,self.b],self.b,self.a,'Wing',first='BA'),self.rows)
        self.rows[-1]['setup']['candidates']['Toe']='4'
        with self.assertRaises(ValueError):
            score(self.plan,self.rows)

    def test_controls_and_mutation(self):
        r=self.rows[0]['context']['laps']['0']
        r['settings']['dcABS']['changed']=True
        result=score(self.plan,self.rows)
        self.assertIsNone(result['events'][0]['provisional']['median_s'])
        self.assertEqual(result['events'][0]['excluded']['dcABS changed during lap'],1)
        self.assertEqual(result['provisional']['status'],'insufficient')
        self.plan['plan']['minimum']=1
        with self.assertRaises(ValueError):
            score(self.plan,self.rows)

    def test_same_setup_is_drift(self):
        for r in self.rows:
            r['setup']['candidates']['Wing']='1'
        plan=build([self.a,self.b],self.b,self.a)
        result=score(json.loads(json.dumps(plan)),self.rows)
        self.assertEqual(result['mode'],'repeat')
        self.assertEqual(result['provisional']['median_s'],-1.5)
        for key in ('FuelLevel','unknown'):
            with self.assertRaises(ValueError):
                build([self.a,self.b],self.b,self.a,key)
