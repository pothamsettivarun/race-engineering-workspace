"""Evidence identity, bounded context, stale writes and scoped sample access."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from analysis import compare
from analysis_history import prepare_revision
from corner_map import save_profile
from engineer_context import build_prompt, PROMPT_LIMIT, size
from evidence import Investigation
from experiment import bind_verdict, comparison_revision, notes_revision, verdict_state
from lap_comparison import save_segments
from test_workspace import make_log


class EngineeringReview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        data = patch.object(server, 'DATA', self.root/'data')
        data.start()
        self.addCleanup(data.stop)
        self.a = self.record('candidate', arb=3, track_temp=35)
        self.b = self.record('baseline')

    def record(self, name, **kwargs):
        path = self.root/(name+'.ibt')
        make_log(path, **kwargs)
        return server.import_run(path)

    def save(self, run, **notes):
        server.save_notes({'id':run['id'], 'revision':notes_revision(run), 'notes':notes})
        return server.load_run(run['id'])

    def verdict(self, choice='keep'):
        return {'id':self.a['id'], 'baseline':self.b['id'], 'revision':notes_revision(self.a),
                'notes':{'verdict':choice, 'verdict_notes':'Repeat in traffic'},
                'comparison_token':compare(self.a,self.b)['evidence']['token']}

    def profile(self, ref=15):
        p = {'track_id':'1', 'configuration':'', 'validated':True,
             'source':{'title':'Circuit diagram', 'url':'https://example.org/map'},
             'corners':[{'label':'T1', 'start':10, 'reference':ref, 'end':20},
                        {'label':'T2', 'start':45, 'reference':47, 'end':50}]}
        return save_profile(server.DATA, self.a, p, server.atomic_json)

    def test_setup_comparison_requires_known_matching_car_track_and_layout(self):
        for field, value in [('track_id',2), ('car_id',21), ('track_id',None), ('car_id','0'),
                             ('car_id',-1), ('configuration','Short')]:
            with self.subTest(field=field, value=value):
                other = copy.deepcopy(self.b)
                other['metadata'][field] = value
                result = compare(self.a, other)
                self.assertFalse(result['compatible'])
                self.assertTrue(result['blocked'])
                self.assertIsNone(result['median_delta'])
                self.assertIsNone(result['best_delta'])
                self.assertEqual(result['setup_changes'], [])
                with self.assertRaisesRegex(ValueError, 'compatible'):
                    bind_verdict(result, result['evidence']['token'], 'inconclusive')
                with self.assertRaisesRegex(ValueError, 'Incompatible'):
                    Investigation(server.DATA,self.a,other)
        self.assertFalse(compare(self.a,self.a)['compatible'])
        self.b['metadata']['car_id'] = '12'
        self.assertTrue(compare(self.a,self.b)['compatible'])

    def test_same_recording_or_unknown_identity_does_not_establish_independence(self):
        duplicate = self.record('duplicate')
        unknown = copy.deepcopy(self.a)
        unknown.pop('recording')
        unknown.pop('analysis')
        for other in (duplicate, unknown):
            result = compare(other,self.b)
            self.assertTrue(result['compatible'])
            self.assertEqual(result['median_delta'],0)
            self.assertFalse(result['independent'])
            for choice in ('keep','revert'):
                with self.assertRaisesRegex(ValueError,'independent'):
                    bind_verdict(result,result['evidence']['token'],choice)
            self.assertFalse(bind_verdict(result,result['evidence']['token'],'inconclusive')['independent'])
        self.a['notes']['excluded_laps'] = [0,1,2]
        empty = compare(self.a,self.b)
        self.assertFalse(empty['independent'])
        self.assertIsNone(empty['median_delta'])

    def test_only_reviewed_inputs_change_comparison_identity(self):
        rev = comparison_revision(self.a)
        self.a['ai_history'] = [{'answer':'old'}]
        self.a['experiments'] = [{'verdict':'inconclusive'}]
        self.a['notes'].update(verdict='keep',verdict_notes='Initial test')
        self.a['laps'][0]['traces'] = {}
        self.assertEqual(comparison_revision(self.a),rev)
        for group, key in [('notes','objective'),('notes','manual_conditions'),('metadata','build'),
                           ('metadata','setup_flat'),('analysis','rules')]:
            with self.subTest(group=group,key=key):
                changed = copy.deepcopy(self.a)
                changed[group][key] = 'changed'
                self.assertNotEqual(comparison_revision(changed), rev)
        self.a['laps'][0]['sample_stop'] -= 1
        self.assertNotEqual(comparison_revision(self.a), rev)

    def test_double_save_stale_baseline_and_partial_verdict_fail_without_overwriting(self):
        decision = self.verdict()
        original = server.run_path(self.a['id']).read_bytes()
        self.b = self.save(self.b, excluded_laps=[1])
        with self.assertRaisesRegex(ValueError, 'comparison changed'):
            server.save_notes(decision)
        for invalid in ({'verdict':'keep'}, {'verdict_notes':'Oops'},
                        {**decision['notes'],'setup_label':'Oops'}, {'excluded_laps':[True]},
                        {'excluded_laps':[0,0]}, {'excluded_laps':[999]}, {'verdict_context':{}}):
            with self.assertRaises(ValueError):
                server.save_notes({**decision, 'notes':invalid})
        self.assertEqual(server.run_path(self.a['id']).read_bytes(), original)
        decision = self.verdict()
        self.a = self.save(self.a, feedback='New observation')
        with self.assertRaisesRegex(ValueError,'elsewhere'):
            server.save_notes(decision)
        self.assertEqual(server.load_run(self.a['id'])['notes']['feedback'], 'New observation')

    def test_verdict_snapshot_survives_other_edits_removal_history_and_reanalysis(self):
        self.b = self.save(self.b, excluded_laps=[2])
        decision = self.verdict()
        result = server.save_notes(decision)
        self.a = server.load_run(self.a['id'])
        self.assertEqual(result['revision'],notes_revision(self.a))
        saved = self.a['notes']['verdict_context']
        self.assertEqual(saved['token'],decision['comparison_token'])
        self.assertEqual(saved['current']['median_track_temp'],35)
        self.assertEqual(saved['baseline']['median_track_temp'],30)
        self.assertAlmostEqual(saved['current']['median_start_fuel'],48.8,places=4)
        self.assertEqual(saved['baseline']['manual_exclusions'],[2])
        self.assertEqual([l['id'] for l in saved['baseline']['included']],[0,1])
        self.assertEqual(saved['baseline']['included'][0]['sample_stop'],120)
        self.assertEqual(verdict_state(self.a, server.worksheet_run),'current')
        self.b = self.save(self.b, excluded_laps=[])
        self.assertEqual(verdict_state(self.a, server.worksheet_run),'baseline_changed')
        server.save_notes(self.verdict('revert'))
        self.a = server.load_run(self.a['id'])
        self.assertEqual(self.a['experiments'][0]['verdict_context'],saved)
        self.assertEqual(verdict_state(self.a, server.worksheet_run),'current')
        server.remove_run(self.b['id'])
        self.assertEqual(verdict_state(self.a, server.worksheet_run),'baseline_missing')
        self.a = self.save(self.a, excluded_laps=[0])
        self.assertEqual(verdict_state(self.a, server.worksheet_run),'current_changed')
        fresh, preview = prepare_revision(server.DATA,self.a)
        self.assertEqual(preview['original_verdict'],'revert')
        self.assertNotIn('verdict_context',fresh['notes'])
        self.assertNotIn('experiments',fresh)
        self.assertEqual(fresh['notes']['excluded_laps'],[0])

    def test_segments_do_not_overwrite_a_concurrent_save_or_profile_revision(self):
        corners = [{'label':'Banking', 'start':50, 'end':94}]
        def save(revision, **body):
            return save_segments(server.DATA,self.a,dict(revision=revision, **body),server.atomic_json)
        p = self.profile()
        with self.assertRaisesRegex(ValueError,'changed'):
            save(None,corners=corners)
        initial = save(p['revision'],corners=corners)
        latest = save(initial['revision'],corners=[])
        for body in ({'corners':corners}, {'reset':True}):
            with self.assertRaisesRegex(ValueError,'changed'):
                save(initial['revision'],**body)
        self.assertTrue(save(latest['revision'],reset=True)['reset'])
        self.profile(14)
        with self.assertRaisesRegex(ValueError,'changed'):
            save(p['revision'],corners=corners)

    def test_question_validation_happens_before_starting_jobs(self):
        p = self.profile()
        body = {**self.verdict(), 'question':'Where does T1 start?', 'profile_revision':p['revision']}
        body.pop('notes')
        _, _, _, investigation = server.prepare_investigation(body)
        self.assertEqual(investigation.zone_selection, ['T1'])
        for invalid in ({'profile_revision':None},{'revision':'old'},{'comparison_token':'old'},
                        {'question':None},{'question':' '},{'scope':'chart'},{'baseline':None}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                server.prepare_investigation({**body,**invalid})
        self.assertFalse((server.DATA/'ai-jobs').exists())

    def test_history_tracks_changed_maps_and_baselines_without_mutating_saved_answers(self):
        self.profile()
        i = Investigation(server.DATA,self.a,self.b)
        i.resolve_scope('Review T1')
        entry = {'question':'Review T1','answer':'Old observation','evidence_manifest':i.manifest}
        self.a['ai_history'] = [entry]
        server.save_run(self.a)
        def history():
            view = server.worksheet_run(self.a['id'])
            server.annotate_review(view)
            return view['ai_history'][0]
        self.assertFalse(history()['evidence_changed'])
        self.b = self.save(self.b,excluded_laps=[2])
        self.assertTrue(history()['evidence_changed'])
        self.b = self.save(self.b,excluded_laps=[])
        self.assertFalse(history()['evidence_changed'])
        again = Investigation(server.DATA,self.a,self.b)
        again.resolve_scope('Review T1')
        prompt, _ = build_prompt(self.a,self.b,again,'Review T1',[],None)
        self.assertIn('Old observation',prompt)
        self.profile(16)
        self.assertTrue(history()['evidence_changed'])
        newer = Investigation(server.DATA,self.a,self.b)
        newer.resolve_scope('Review T1')
        prompt, _ = build_prompt(self.a,self.b,newer,'Review T1',[],None)
        self.assertNotIn('Old observation',prompt)
        self.assertEqual(server.worksheet_run(self.a['id'])['ai_history'],[entry])
        self.assertEqual(server.load_run(self.a['id'])['ai_history'],[entry])

    def test_named_corners_bound_distance_time_catalog_and_native_samples(self):
        self.profile()
        for scope, question in (({'kind':'run'},'Review T1'),({'kind':'corners','corners':['T1']},'Review corner')):
            with self.subTest(scope=scope):
                i = Investigation(server.DATA,self.a,self.b,scope)
                i.resolve_scope(question)
                i.calculate()
                for run in (self.a,self.b):
                    rid = run['id']
                    self.assertEqual([z['label'] for z in i.catalog(rid)['corners']],['T1'])
                    self.assertEqual({m['corner'] for m in i.measures[rid]},{'T1'})
                    args = {'run_id':rid,'lap_id':0,'channels':['Speed']}
                    for invalid in ({'corner':'T2'}, {'distance_range':[0,18]}, {'time_range':[1,20]},
                                    {'time_range':[6,7],'corner':'T1'}, {'distance_range':[False,16]}):
                        self.assertIn('error',i.call('read_samples',{**args,**invalid}))
                    for valid in ({'corner':'T1'}, {'distance_range':[11,16]}, {'time_range':[7,10]}):
                        page = i.call('read_samples',{**args,**valid})
                        self.assertTrue(page['rows'])
                        self.assertTrue(all(10<=r[2]*100<=20 for r in page['rows']))
                self.assertEqual(len(i.manifest['sections']),6)

    def test_region_limits_laps_both_runs_and_measurements(self):
        self.profile()
        i = Investigation(server.DATA,self.a,self.b,{'kind':'region','lap_id':0,'reference_lap_id':2,'distance_range':[10,30]})
        i.resolve_scope('Review the selected interval')
        i.calculate()
        self.assertEqual([l['id'] for l in i.catalog(i.primary)['laps']],[0,2])
        self.assertEqual(i.manifest['calculated'][0]['lap_ids'],[0,2])
        self.assertEqual(i.manifest['calculated'][1]['lap_ids'],[0,1,2])
        self.assertEqual(i.manifest['calculated'][0]['corners'],['Selected region','T1'])
        self.assertEqual(i.overview(i.primary)['representative_lap_ids'],[0,2])
        self.assertEqual({m['lap_id'] for m in i.measures[i.primary]},{0,2})
        self.assertIn('error',i.call('read_samples',{'lap_id':1,'channels':['Speed']}))
        self.assertIn('error',i.call('read_samples',{'run_id':self.b['id'],'lap_id':1,'distance_range':[8,13]}))
        page = i.call('read_samples',{'lap_id':0,'channels':['Speed']})
        self.assertTrue(all(10<=r[2]*100<=30 for r in page['rows']))
        self.assertEqual(len(i.manifest['sections']),1)

    def test_invalid_scope_and_continuation_cannot_expand_selection(self):
        self.profile()
        self.a['notes']['excluded_laps'] = [2]
        region = {'kind':'region','lap_id':0,'distance_range':[10,20]}
        for invalid in ({'distance_range':[True,25]},{'lap_id':2},{'lap_id':False},
                        {'distance_range':[0,101]},{'distance_range':[10,10]}, {'reference_lap_id':2},
                        {'reference_lap_id':999},{'kind':'run'},{'corners':['T1']}):
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                Investigation(server.DATA,self.a,scope={**region,**invalid}).resolve_scope('Review')
        i = Investigation(server.DATA,self.a,scope={'kind':'corners','corners':['T1','T2']})
        with self.assertRaisesRegex(ValueError,'differ'):
            i.resolve_scope('Review T1')
        i.resolve_scope('Review T1-T2')
        self.assertIn('error',i.call('read_samples',{'lap_id':0,'channels':['Speed']}))
        self.assertIn('error',i.call('read_samples',{'lap_id':0,'time_range':[8,29],'channels':['Speed']}))
        self.assertIn('error',i.call('list_evidence',{'cursor':'invalid','run_id':i.primary}))
        self.assertIn('error',i.call('list_evidence',{'section':'traces'}))
        self.assertIn('error',i.call('list_evidence',{'cursor':[]}))
        self.assertEqual(i.manifest['sections'],[])
        self.assertEqual(i.manifest['catalog_pages'],[])

    def test_long_multibyte_notes_and_large_catalogs_fit_and_page_without_leaks(self):
        for run in (self.a,self.b):
            run['notes'].update(feedback='轮胎🚗\n'*7000,setup_notes='Line\n'*5500)
            run['laps'] = [{**run['laps'][0], 'number':j+1, 'id':j} for j in range(115)]
            run['metadata']['setup_flat'] = {f'Setting {index:03}':'油'*34 for index in range(240)}
        self.a['ai_history'] = [{'answer':'Stale unrelated answer','question':'Other session'}]
        self.assertGreater(size([r['notes'] for r in (self.a,self.b)]),PROMPT_LIMIT)
        i = Investigation(server.DATA,self.a,self.b)
        i.resolve_scope('Review the stint')
        sources = [{'excerpt':'A'*3000,'title':f'Manual {j}'} for j in range(20)]
        prompt, sent = build_prompt(self.a,self.b,i,'Review the stint',sources,None)
        audit = i.manifest['prompt']
        self.assertEqual(audit['bytes'],len(prompt.encode()))
        self.assertLessEqual(audit['bytes'],PROMPT_LIMIT)
        self.assertEqual(audit['source_count'],len(sent))
        self.assertLess(len(sent),len(sources))
        self.assertNotIn('Stale unrelated answer',prompt)
        self.assertNotIn('Setting 239',prompt)
        initial = json.loads(prompt.split('Measured run context:\n')[1].split('\nDriver question:\n')[0])
        self.assertEqual(len(initial['full_resolution_access']['runs']),2)
        self.assertEqual(initial['context_limits'],audit['limits'])
        for run in audit['runs']:
            self.assertEqual(run['catalog']['laps']['total'],115)
            self.assertLess(run['catalog']['laps']['included'],115)
            self.assertLess(run['catalog']['setup']['included'],240)
        args = {'section':'setup','run_id':self.b['id']}
        entries = []
        while True:
            page = i.call('list_evidence',args)
            self.assertNotIn('error',page)
            self.assertLessEqual(size(page),16384)
            entries.extend(page['setup'])
            if not page['next_cursor']:
                break
            args = {'cursor':page['next_cursor']}
            self.assertIn('error',i.call('read_samples',args))
            self.assertIn('error',i.call('list_evidence',{**args,'section':'laps'}))
        self.assertEqual([e['setting'] for e in entries],sorted(self.b['metadata']['setup_flat']))
        pages = i.manifest['catalog_pages']
        self.assertGreater(len(pages),1)
        self.assertEqual([p['first'] for p in pages],[0]+[p['stop'] for p in pages[:-1]])
        self.assertEqual(pages[-1]['stop'],240)
        self.assertTrue(all(p['run_id']==self.b['id'] for p in pages))
        i.bytes=131071
        self.assertIn('error',i.call('list_evidence',{'section':'laps'}))
        self.assertEqual(i.manifest['catalog_pages'][-1]['section'],'setup')
        self.assertTrue(i.manifest['limits'])


if __name__ == '__main__':
    unittest.main()
