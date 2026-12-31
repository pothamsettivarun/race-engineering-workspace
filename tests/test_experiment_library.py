"""Persist and rescore a controlled experiment from six independent IBT files."""
from pathlib import Path
import json
import tempfile
import unittest

import server
import experiment_library as library
import setup_preflight
from controlled_setup import checked_plan
from test_workspace import make_log


def fixtures(root, start, stop):
    ids=[]
    for i in range(start, stop):
        name=['Reference','Candidate','Morning A','Morning B','Afternoon B','Afternoon A'][i]
        path=root/(name+'.ibt')
        make_log(path,controlled=True,epoch=1700000000+3600*i,event_id=201+i//2,
                 arb=[4,3,4,3,3,4][i],tire_offset=0,lap_seconds=[60,60,60,59.7,60.1,60][i])
        ids.append(server.import_run(path)['id'])
    return ids


def document(ids):
    folder=server.DATA/'tire-service'
    folder.mkdir(exist_ok=True)
    for rid in ids:
        sha=server.load_run(rid)['recording']['sha256']
        sheet=dict(version=1,recording_sha256=sha,entries=[
            dict(sample=0,wheel=w,tire=w+'-'+rid[:6],state='new',source='Synthetic crew sheet')
            for w in ('LF','RF','LR','RR')])
        (folder/(sha+'.json')).write_text(json.dumps(sheet),encoding='utf8')


def repeat_fixture(root,frozen):
    saved=library.save(server.DATA,frozen,'A/A baseline',server.atomic_json)
    ids=[]
    for i,seconds in enumerate([60,60.04,60,59.97]):
        path=root/f'repeat-{i}.ibt'
        make_log(path,controlled=True,epoch=1700004000+700*i,event_id=301+i//2,
                 arb=4,tire_offset=0,lap_seconds=seconds)
        ids.append(server.import_run(path)['id'])
    document(ids)
    result=library.evaluate(server.DATA,saved['plan_id'],ids,server.load_run,server.atomic_json,server.LOCK)
    return saved['plan_id'],result['result_id']


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.addCleanup(setattr,server,'DATA',server.DATA)
        server.DATA=self.data=self.root/'data'
        self.a,self.b=fixtures(self.root,0,2)
        self.frozen=server.check_repeatability(server.load_run(self.b),server.load_run(self.a),
                          dict(setting='Chassis / Front / ArbSetting',minimum=2))
        self.key=self.frozen['plan_id']

    def save(self):
        return library.save(self.data,self.frozen,'Test 1',server.atomic_json)

    def score(self,ids):
        return library.evaluate(self.data,self.key,ids,server.load_run,server.atomic_json,server.LOCK)

    def test_import_round_trip_and_corrupt_sheet(self):
        self.frozen=json.loads(json.dumps(self.frozen),parse_float=lambda f:int(float(f)) if float(f).is_integer() else float(f))
        self.assertEqual(checked_plan(self.frozen)['minimum'],2)
        self.assertEqual(self.save(),self.save())
        self.assertEqual(len(library.catalog(self.data)['items']),1)
        self.frozen['plan']['minimum']=3
        with self.assertRaises(ValueError):
            self.save()
        with self.assertRaises(ValueError):
            library.detail(self.data,'../plan')
        bad=self.data/'setup-experiments'/('a'*64)
        bad.mkdir()
        (bad/'plan.json').write_text('invalid')
        self.assertEqual(library.catalog(self.data)['issues'],1)

    def test_preflight_uses_only_history_and_does_not_score(self):
        self.save()
        new=fixtures(self.root,2,3)[0]
        def check(rid=None):
            return setup_preflight.prepare(self.data,self.key,[],server.catalog(self.data)['runs'],
                                           server.setup_summary,server.load_run,rid)
        info=check()
        self.assertEqual(info['telemetry_folders'],0)
        self.assertEqual([r['id'] for r in info['options']],[self.a,self.b])
        self.assertEqual([r['setup'] for r in info['sheet']['schedule']],list('ABBA'))
        self.assertEqual(info['sheet']['target_per_run'],3)
        with self.assertRaisesRegex(ValueError,'history'):
            check(new)
        result=check(self.a)['rehearsal']
        self.assertEqual((result['usable'],result['documented']),(3,0))
        self.assertTrue(result['issues'])
        document([self.a])
        self.assertEqual(check(self.a)['rehearsal']['issues'],[])
        self.assertFalse(library.detail(self.data,self.key)['results'])
        raw=self.data/'recordings'/(result['sha256']+'.ibt')
        raw.write_bytes(b'changed fixture')
        with self.assertRaisesRegex(ValueError,'changed'):
            check(self.a)

    def test_preflight_explains_acquisition_gaps(self):
        path=self.root/'missing.ibt'
        make_log(path,epoch=1700000000-3600)
        rid=server.import_run(path)['id']
        repeat=server.check_repeatability(server.load_run(self.b),server.load_run(self.a),dict(minimum=3))
        report=setup_preflight.rehearsal(self.data,repeat['plan'],server.load_run(rid))
        self.assertFalse(report['session_known'])
        self.assertIn('LFodometer',report['missing_channels'])
        self.assertIn('dcABS',report['missing_channels'])
        self.assertEqual(report['usable'],0)
        self.assertTrue(report['excluded'])
        sheet=setup_preflight.sheet(repeat['plan'])
        self.assertEqual([r['setup'] for r in sheet['schedule']],['A']*4)
        other=setup_preflight.rehearsal(self.data,repeat['plan'],server.load_run(self.b))
        self.assertIsNone(other['setup'])
        self.assertTrue(any('minimum' in x for x in other['issues']))

    def test_validate_two_pinned_snapshots(self):
        from setup_validation import compare
        from experiment import fingerprint
        import copy
        self.save()
        plan=server.check_repeatability(server.load_run(self.b),server.load_run(self.a),dict(minimum=2))
        key,token=repeat_fixture(self.root,plan)
        ids=fixtures(self.root,2,6)
        request=dict(repeat_plan=key,repeat_result=token,contrast_plan=self.key,
                     contrast_result=self.score(ids)['result_id'])
        first=library.validate_results(self.data,request)
        self.assertEqual(first['documented']['status'],'insufficient')
        self.assertEqual(first['provisional']['status'],'mixed_direction')
        self.assertAlmostEqual(first['provisional']['max_drift_s'],.04,places=3)
        document(ids)
        later=dict(request,contrast_result=self.score(ids)['result_id'])
        self.assertEqual(library.validate_results(self.data,later)['documented']['status'],'mixed_direction')
        self.assertEqual(library.validate_results(self.data,request),first)
        with self.assertRaisesRegex(ValueError,'missing'):
            library.validate_results(self.data,dict(request,repeat_result='0'*64))
        control=library.detail(self.data,key)['results'][0]
        for kind in ['session','files','time']:
            row=copy.deepcopy(library.detail(self.data,self.key)['results'][0])
            e=row['evidence']['result']['events'][0]
            if kind=='time':
                row['evidence']['files'][e['files'][0]]['recorded_at']='2000-01-01T00:00:00Z'
            else:
                e[kind]=control['evidence']['result']['events'][0][kind]
            row['id']=fingerprint(row['evidence'])
            with self.assertRaisesRegex(ValueError,'distinct'):
                compare(plan,control,self.frozen,row)

    def test_score_reuse_and_service_revision(self):
        self.save()
        ids=fixtures(self.root,2,6)
        candidates=library.candidates(self.frozen['plan'],server.catalog(self.data)['runs'],server.load_run)
        self.assertEqual([r['id'] for r in candidates],ids)
        for invalid in [ids[:3],ids[:3]+ids[:1],ids[:3]+[self.a]]:
            with self.assertRaises(ValueError):
                self.score(invalid)
        first=self.score(ids)
        self.assertEqual(first,self.score(ids[::-1]))
        rows=library.detail(self.data,self.key)['results']
        self.assertEqual(len(rows),1)
        result=rows[0]['evidence']['result']
        self.assertEqual(result['documented']['status'],'insufficient')
        self.assertTrue(result['provisional']['sign_reversal'])
        self.assertAlmostEqual(result['provisional']['median_s'],-.1,places=3)
        document(ids)
        second=self.score(ids)
        self.assertNotEqual(first,second)
        latest,earlier=library.detail(self.data,self.key)['results']
        self.assertEqual(earlier['id'],first['result_id'])
        self.assertEqual(latest['evidence']['result']['documented'],result['provisional'])
        path=self.data/'setup-experiments'/self.key/('result-'+first['result_id']+'.json')
        path.write_text('{}')
        self.assertEqual(library.catalog(self.data)['issues'],1)
        self.assertEqual(len(library.detail(self.data,self.key)['results']),1)
        path=path.parent/('result-'+second['result_id']+'.json')
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError,'damaged'):
            self.score(ids)
