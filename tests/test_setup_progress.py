import json
from pathlib import Path
import tempfile
import unittest

import server
import experiment_library as library
from setup_progress import history, verify
from test_experiment_library import document, fixtures
from test_workspace import make_log


class ProgressTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.addCleanup(setattr,server,'DATA',server.DATA)
        server.DATA=self.data=self.root/'data'
        self.a,self.b=fixtures(self.root,0,2)
        frozen=server.check_repeatability(server.load_run(self.b),server.load_run(self.a),
                         dict(setting='Chassis / Front / ArbSetting',minimum=2))
        self.key=library.save(self.data,frozen,'Crossover',server.atomic_json)['plan_id']
        self.ids=fixtures(self.root,2,6)

    def check(self,ids):
        return verify(self.data,self.key,ids,server.load_run,server.atomic_json,server.LOCK)

    def test_order_persistence_no_pace_and_service_revisions(self):
        for i in range(1,5):
            result=self.check(self.ids[:i][::-1])
            self.assertEqual(result,self.check(self.ids[:i]))
            c=result['check']
            self.assertEqual(c['next_setup'],('B','B','A',None)[i-1])
            self.assertEqual(len(c['sessions']),i//2)
            self.assertEqual(c['enough_pairs'],i==4)
            self.assertFalse(c['enough_documented'])
            self.assertEqual([r['run_id'] for r in c['runs']],self.ids[:i])
            for key in ('delta_s','median_s','duration','faster','second_run_effect_s'):
                self.assertNotIn(key,json.dumps(c))
        self.assertEqual(len(history(self.data,self.key)['items']),4)
        self.assertFalse(library.detail(self.data,self.key)['results'])
        document(self.ids)
        self.assertTrue(all(r['stale'] for r in history(self.data,self.key)['items']))
        updated=self.check(self.ids)
        self.assertNotEqual(updated['id'],result['id'])
        self.assertTrue(updated['check']['enough_documented'])
        self.assertEqual(updated['check']['sessions'][0]['documented'],3)
        library.evaluate(self.data,self.key,self.ids,server.load_run,server.atomic_json,server.LOCK)
        scored=library.detail(self.data,self.key)['results'][0]['evidence']['result']
        for s,e in zip(updated['check']['sessions'],scored['events'],strict=True):
            self.assertEqual(s['usable'],len(e['provisional']['pairs']))
            self.assertEqual(s['documented'],len(e['documented']['pairs']))

    def test_invalid_prefix_and_history_reuse(self):
        a,b,c,d=self.ids
        for ids in [[],[a]*2,[self.a],[b],[a,c],[a,b,d],[a,b,c,d,self.a]]:
            with self.subTest(ids=ids),self.assertRaises(ValueError):
                self.check(ids)
        for i,session in enumerate((None,201,202)):
            p=self.root/f'extra-{i}.ibt'
            make_log(p,controlled=True,epoch=1700040000+i,event_id=session,arb=3,tire_offset=0)
            with self.assertRaises(ValueError):
                self.check([a,b,server.import_run(p)['id']])
        self.assertEqual(history(self.data,self.key)['items'],[])

    def test_reversed_schedule_and_below_minimum(self):
        frozen=server.check_repeatability(server.load_run(self.b),server.load_run(self.a),
                         dict(setting='Chassis / Front / ArbSetting',minimum=4,first='BA'))
        self.key=library.save(self.data,frozen,'Reversed',server.atomic_json)['plan_id']
        runs=[]
        for i,arb in enumerate([3,4,4,3]):
            path=self.root/f'run-{i}.ibt'
            make_log(path,controlled=True,epoch=1700100000+3600*i,event_id=420+i//2,arb=arb,tire_offset=0)
            runs.append(server.import_run(path)['id'])
        document(runs)
        check=self.check(runs[::-1])['check']
        self.assertEqual([s['order'] for s in check['sessions']],['BA','AB'])
        self.assertFalse(check['enough_pairs'])
        self.assertFalse(check['enough_documented'])
        self.assertIsNone(check['next_setup'])

    def test_corruption_and_missing_original(self):
        item=self.check(self.ids[:1])
        path=self.data/'setup-experiments'/self.key/('progress-'+item['id']+'.json')
        path.write_text('{}')
        self.assertEqual(history(self.data,self.key)['issues'],1)
        with self.assertRaisesRegex(ValueError,'damaged'):
            self.check(self.ids[:1])
        self.assertEqual(path.read_text(),'{}')
        self.check(self.ids[:2])
        archive=self.data/'recordings'/(item['check']['runs'][0]['sha256']+'.ibt')
        archive.rename(self.root/'detached.ibt')
        self.assertTrue(history(self.data,self.key)['items'][0]['stale'])
