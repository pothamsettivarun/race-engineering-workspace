"""Offline v0.7 release rehearsal. Ten generated originals, two backups, no user data."""
import json
from pathlib import Path
import tempfile
import unittest

import experiment_library as library
import server
import setup_preflight
import setup_progress
import workspace_backup
from test_experiment_library import document, fixtures
from test_workspace import make_log


class Rehearsal(unittest.TestCase):
    def test_collection_recovery_documentation_and_reproduction(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.addCleanup(setattr,server,'DATA',server.DATA)
        server.DATA=root/'start'
        a,b=fixtures(root,0,2)

        def plan(name,setting):
            frozen=server.check_repeatability(server.load_run(b),server.load_run(a),dict(setting=setting,minimum=2))
            item=library.save(server.DATA,frozen,name,server.atomic_json)
            key=item['plan_id']
            exported=json.loads(library.detail(server.DATA,key)['download'])
            self.assertEqual(library.save(server.DATA,exported,name,server.atomic_json),item)
            rehearsal=setup_preflight.prepare(server.DATA,key,[],[],server.setup_summary,server.load_run,a)
            self.assertEqual(rehearsal['rehearsal']['usable'],3)
            return key

        def recover(label):
            backup=root/(label+'-backup')
            manifest=workspace_backup.create(server.DATA,backup)
            destination=root/(label+'-restored')
            self.assertEqual(workspace_backup.restore(backup,destination),manifest)
            server.DATA=destination
            return manifest,backup

        def verify(key,ids):
            result=setup_progress.verify(server.DATA,key,ids,server.load_run,server.atomic_json,server.LOCK)
            self.assertEqual(len(result['check']['runs']),len(ids))
            self.assertNotIn('delta_s',json.dumps(result))
            return result

        def score(key,ids,verified):
            return library.evaluate(server.DATA,key,ids,server.load_run,server.atomic_json,server.LOCK,
                                    progress_id=verified['id'])['result_id']

        repeat=plan('Control','')
        contrast=plan('Front ARB','Chassis / Front / ArbSetting')
        controls=[]
        for i,seconds in enumerate([60.,60.04,60.,59.97]):
            path=root/f'control-{i}.ibt'
            make_log(path,controlled=True,epoch=1700004000+700*i,event_id=301+i//2,
                     arb=4,tire_offset=0,lap_seconds=seconds)
            controls.append(server.import_run(path)['id'])
            document(controls[-1:])
            control=verify(repeat,controls)
        self.assertTrue(control['check']['enough_documented'])
        control_token=score(repeat,controls,control)

        test=[]
        for i in range(2,6):
            test.extend(fixtures(root,i,i+1))
            document(test[-1:])
            saved=verify(contrast,test)
            if i==4:
                before,archive=recover('mid-session')
                self.assertEqual(setup_progress.history(server.DATA,contrast)['items'][0],saved)
                test=[r['run_id'] for r in saved['check']['runs']]
                self.assertEqual(saved['check']['next_setup'],'A')
                self.assertEqual(verify(contrast,test),saved)
        self.assertEqual(workspace_backup.verify(archive),before)
        partial=next(r for r in setup_progress.history(server.DATA,contrast)['items'] if len(r['check']['runs'])==3)
        with self.assertRaisesRegex(ValueError,'incomplete or unavailable'):
            score(contrast,test,partial)
        self.assertTrue(saved['check']['enough_documented'])
        self.assertFalse(library.detail(server.DATA,contrast)['results'])
        with self.assertRaisesRegex(ValueError,'incomplete or unavailable'):
            score(contrast,test,control)
        self.assertFalse(library.detail(server.DATA,contrast)['results'])
        token=score(contrast,test,saved)
        pair=dict(repeat_plan=repeat,repeat_result=control_token,contrast_plan=contrast,contrast_result=token)
        drift=library.validate_results(server.DATA,pair)
        self.assertEqual(drift['documented']['status'],'mixed_direction')
        self.assertAlmostEqual(drift['provisional']['max_drift_s'],.04,places=3)
        self.assertAlmostEqual(drift['documented']['contrast_s'],-.1,places=3)
        recover('final')
        self.assertEqual(library.validate_results(server.DATA,pair),drift)
        self.assertEqual(score(contrast,test[::-1],saved),token)

        # Same bytes can have another workspace run ID. Only changed evidence invalidates the check.
        duplicate=server.import_run(root/'Morning A.ibt')['id']
        self.assertEqual(score(contrast,[duplicate,*test[1:]],saved),token)
        sha=server.load_run(test[0])['recording']['sha256']
        sheet=server.DATA/'tire-service'/(sha+'.json')
        record=json.loads(sheet.read_text(encoding='utf8'))
        record['entries'][0]['source']='Revised crew log'
        server.atomic_json(sheet,record)
        with self.assertRaisesRegex(ValueError,'changed since verification'):
            score(contrast,test,saved)
        self.assertEqual(len(library.detail(server.DATA,contrast)['results']),1)
        self.assertTrue(setup_progress.history(server.DATA,contrast)['items'][0]['stale'])
        revised=verify(contrast,test)
        self.assertNotEqual(score(contrast,test,revised),token)
        self.assertEqual(library.validate_results(server.DATA,pair),drift)
        self.assertEqual(workspace_backup.verify(archive),before)

        # The progress browser and score endpoint must both reject a damaged revision.
        path=server.DATA/'setup-experiments'/contrast/('progress-'+revised['id']+'.json')
        server.atomic_json(path,dict(check=revised['check']))
        self.assertEqual(setup_progress.history(server.DATA,contrast)['issues'],1)
        with self.assertRaisesRegex(ValueError,'incomplete or unavailable'):
            score(contrast,test,revised)
        self.assertEqual(len(library.detail(server.DATA,contrast)['results']),2)
