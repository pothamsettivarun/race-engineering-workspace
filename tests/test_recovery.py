"""Round-trip saved sessions without a simulator, credentials or existing recordings."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib import request, error

import server
from analysis import compare
from experiment import notes_revision, verdict_state
from session_store import catalog, removed_sessions
from test_workspace import make_log


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.data = root/'data'
        for key, value in [('DATA',self.data),('JOBS',None)]:
            setting = patch.object(server,key,value)
            setting.start()
            self.addCleanup(setting.stop)
        self.log = root/'candidate.ibt'
        make_log(self.log)
        self.run = server.import_run(self.log)
        self.rid = self.run['id']
        self.path = server.run_path(self.rid)
        self.index = self.data/'index'/(self.rid+'.json')
        self.archive = self.data/'removed-runs'/self.rid/self.path.name

    def remove(self):
        server.remove_run(self.rid)
        item = next(item for item in removed_sessions(self.data) if item['id']==self.rid)
        return {'id':item['id'],'token':item['token']}

    def test_restore_preserves_exact_bytes_and_reconnects_verdict(self):
        self.run['notes'].update(excluded_laps=[2],feedback='Check T1')
        self.run['ai_history'] = [{'question':'Entry?', 'answer':'Review release'}]
        server.save_run(self.run)
        make_log(self.log,arb=6)
        other = server.import_run(self.log)
        review = compare(other,self.run)
        server.save_notes({'id':other['id'],'revision':notes_revision(other),
            'baseline':self.rid,'comparison_token':review['evidence']['token'],
            'notes':{'verdict':'keep','verdict_notes':'Try in traffic'}})
        other = server.load_run(other['id'])
        original = self.path.read_bytes()
        for _ in range(2):
            body = self.remove()
            self.assertEqual(verdict_state(other,server.worksheet_run),'baseline_missing')
            items = removed_sessions(self.data)
            self.assertEqual(len(items),1)
            self.assertEqual(items[0]['answer_count'],1)
            self.assertNotIn('ai_history',items[0])
            self.assertNotIn('feedback',items[0]['notes'])
            self.assertEqual(self.archive.read_bytes(),original)
            self.assertTrue(server.restore_run(body)['restored'])
            self.assertEqual(self.path.read_bytes(),original)
            self.assertEqual(server.load_run(self.rid),self.run)
            self.assertEqual(verdict_state(other,server.worksheet_run),'current')
            self.assertEqual(removed_sessions(self.data),[])
            self.assertEqual(len(catalog(self.data)['runs']),2)
            with self.assertRaisesRegex(ValueError, 'no longer'):
                server.restore_run(body)

    def test_review_token_unsafe_ids_and_changed_archive(self):
        body = self.remove()
        for rid in ('../index','../runs/'+self.rid,'bad',None,'A'*32,3,[],{}):
            with self.subTest(rid=rid), self.assertRaises(ValueError):
                server.restore_run({**body,'id':rid})
        for token in ('stale',None,{},True):
            with self.subTest(token=token), self.assertRaisesRegex(ValueError,'changed'):
                server.restore_run({**body,'token':token})
        self.run['notes']['feedback'] = 'new archive version'
        server.atomic_json(self.archive,self.run,True)
        with self.assertRaisesRegex(ValueError,'changed'):
            server.restore_run(body)
        self.assertFalse(self.path.exists())
        fresh = removed_sessions(self.data)[0]
        server.restore_run(fresh)
        self.assertEqual(server.load_run(self.rid)['notes']['feedback'],'new archive version')

    def test_active_record_or_index_cannot_be_overwritten(self):
        for destination in (self.path,self.index):
            with self.subTest(path=destination.name):
                body = self.remove()
                destination.write_bytes(b'newer file')
                archived = self.archive.read_bytes()
                self.assertIn('error',removed_sessions(self.data)[0])
                with self.assertRaisesRegex(ValueError,'already exists'):
                    server.restore_run(body)
                self.assertEqual(destination.read_bytes(),b'newer file')
                self.assertEqual(self.archive.read_bytes(),archived)
                destination.rename(destination.with_suffix('.protected'))
                server.restore_run(body)

    def test_index_failure_rolls_back_and_retry_rebuilds_missing_archive_index(self):
        body = self.remove()
        original = self.archive.read_bytes()
        self.archive.with_name(self.index.name).rename(self.archive.with_name('old-index.json'))
        with patch.object(server,'atomic_json',side_effect=OSError('storage full')):
            with self.assertRaisesRegex(OSError,'storage full'):
                server.restore_run(body)
        self.assertFalse(self.path.exists())
        self.assertFalse(self.index.exists())
        self.assertEqual(self.archive.read_bytes(),original)
        server.restore_run(body)
        self.assertEqual(json.loads(self.index.read_text(encoding='utf8'))['id'],self.rid)
        self.assertEqual(self.path.read_bytes(),original)

    def test_only_one_restore_can_win(self):
        body = self.remove()
        def attempt(_):
            try:
                return server.restore_run(body)['restored']
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(attempt,range(2))),[False,True])
        self.assertEqual(len(catalog(self.data)['runs']),1)
        self.assertEqual(removed_sessions(self.data),[])

    def test_bad_index_uses_run_and_never_rewrites_on_read(self):
        original = self.path.read_bytes()
        for invalid in (b'{', b'null', b'{}', b'\xff\xff', b'{"id":"unexpected"}'):
            self.index.write_bytes(invalid)
            listed = catalog(self.data)
            self.assertEqual(listed['runs'][0]['id'],self.rid)
            self.assertEqual(len(listed['issues']),1)
            self.assertEqual(self.index.read_bytes(),invalid)
            self.assertEqual(self.path.read_bytes(),original)
        self.index.rename(self.index.with_suffix('.broken'))
        self.assertEqual(catalog(self.data)['runs'][0]['id'],self.rid)
        self.assertFalse(self.index.exists())

    def test_broken_run_cannot_hide_healthy_sessions_or_redirect_restore(self):
        other = server.import_run(self.log)
        self.index.write_bytes(b'invalid')
        self.path.write_bytes(b'incomplete')
        result = catalog(self.data)
        self.assertEqual([r['id'] for r in result['runs']],[other['id']])
        self.assertEqual(result['issues'][0]['id'],self.rid)
        server.remove_run(self.rid)
        server.remove_run(other['id'])
        self.assertEqual(sum('error' in a for a in removed_sessions(self.data)),1)
        server.atomic_json(self.archive,other,True)
        self.assertIn('error',next(a for a in removed_sessions(self.data) if a['id']==self.rid))
        with self.assertRaisesRegex(ValueError,'ID'):
            server.restore_run({'id':self.rid,'token':hashlib.sha256(self.archive.read_bytes()).hexdigest()})
        self.assertFalse(server.run_path(other['id']).exists())

    def test_malformed_archive_cannot_hide_healthy_sessions_or_be_restored(self):
        other = server.import_run(self.log)
        server.remove_run(other['id'])
        self.remove()
        for invalid in ({'ai_history': 1}, {'ai_history': [None]},
                        {'recording': 'missing'}, {'recording': {'sha256': 'bad'}},
                        {'metadata': {}}, {'laps': {}}):
            with self.subTest(invalid=invalid):
                server.atomic_json(self.archive, {**self.run, **invalid}, True)
                before = self.archive.read_bytes()
                items = {entry['id']:entry for entry in removed_sessions(self.data)}
                self.assertIn('error', items[self.rid])
                self.assertNotIn('token', items[self.rid])
                self.assertIn('token', items[other['id']])
                with self.assertRaises(ValueError):
                    server.restore_run({'id':self.rid, 'token':hashlib.sha256(before).hexdigest()})
                self.assertEqual(self.archive.read_bytes(), before)
                self.assertFalse(self.path.exists())
        self.assertTrue(server.restore_run(items[other['id']])['restored'])

    def test_http_recovery_missing_ibt_and_attachment(self):
        self.remove()
        original = self.data/'recordings'/(self.run['recording']['sha256']+'.ibt')
        original.rename(original.with_suffix('.offline'))
        with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as http:
            threading.Thread(target=http.serve_forever,daemon=True).start()
            base = f'http://127.0.0.1:{http.server_port}'
            def call(url, data=None):
                with request.urlopen(base+url,None if data is None else json.dumps(data).encode()) as response:
                    return json.load(response)
            try:
                entries = call('/api/removed-runs')
                self.assertEqual(call('/api/runs'),[])
                with self.assertRaises(error.HTTPError) as bad:
                    call('/api/restore-run',{'id':self.rid})
                self.assertEqual(bad.exception.code,400)
                bad.exception.close()
                self.assertEqual(call('/api/restore-run',entries[0])['id'],self.rid)
                self.assertEqual(call('/api/runs?view=library')['runs'][0]['id'],self.rid)
                view = '/api/run?view=worksheet&id='+self.rid
                missing = call(view)
                self.assertTrue(missing['recording_missing'])
                self.assertFalse(missing['analysis_status']['can_reanalyze'])
                self.assertEqual(missing['notes'],self.run['notes'])
                server.attach_recording(self.rid,self.log)
                repaired = call(view)
                self.assertNotIn('recording_error',repaired)
                self.assertTrue(repaired['analysis_status']['can_reanalyze'])
            finally:
                http.shutdown()


if __name__=='__main__':
    unittest.main()
