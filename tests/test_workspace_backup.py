"""Exercise backup and recovery on isolated session stores only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import server
from recordings import open_recording
from session_store import catalog, removed_sessions
from test_workspace import make_log
import workspace_backup as backup


class WorkspaceBackupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root/'private'/'data'
        self.snapshot = self.root/'backups'/'Stint A'
        self.dest = self.root/'new'/'data'
        (self.source/'sources'/'manuals').mkdir(parents=True)
        self.sample = self.source/'sources'/'练习 · run 1.txt'
        self.sample.write_text('Fuel 58 L',encoding='utf-8')
        (self.source/'live-sessions').mkdir()
        (self.source/'live-sessions'/'events.jsonl').write_bytes(b'{"lap":10}\n')

    def test_complete_upgrade_can_open_original_and_restore_removed_run(self):
        path = self.root/'run.ibt'
        make_log(path)
        with patch.object(server,'DATA',self.source), patch.object(server,'JOBS',None):
            saved = server.import_run(path)
            saved['notes']['feedback'] = 'Changed line'
            server.save_run(saved)
            removed = server.import_run(path)
            server.remove_run(removed['id'])
        baseline = {p.relative_to(self.source):p.read_bytes() for p in self.source.rglob('*') if p.is_file()}
        manifest = backup.create(self.source,self.snapshot)
        self.assertEqual(set(manifest['files']),{p.as_posix() for p in baseline})
        self.assertEqual(backup.verify(self.snapshot),manifest)
        backup.restore(self.snapshot,self.dest)
        self.assertTrue((self.dest/'sources'/'manuals').is_dir())
        for path, content in baseline.items():
            self.assertEqual((self.source/path).read_bytes(),content)
            self.assertEqual((self.dest/path).read_bytes(),content)
        with patch.object(server,'DATA',self.dest):
            self.assertEqual(catalog(self.dest)['issues'],[])
            actual = server.load_run(saved['id'])
            self.assertEqual(actual['notes']['feedback'],'Changed line')
            self.assertEqual(open_recording(self.dest,actual).count,361)
            server.restore_run(removed_sessions(self.dest)[0])
            self.assertEqual(len(catalog(self.dest)['runs']),2)
        self.assertEqual(len(catalog(self.source)['runs']),1)
        self.assertEqual(backup.verify(self.snapshot),manifest)

    def test_restore_reproduces_cross_event_pairs_and_excludes_removed_original(self):
        from test_lap_comparison import recording
        with patch.object(server, 'DATA', self.source), patch.object(server, 'JOBS', None):
            runs = []
            for event in (101, 102, 103):
                for arb in (3, 4):
                    path = self.root / f'{event}-{arb}.ibt'
                    recording(path, event_id=event, arb=arb, slower=(event == 102) == (arb == 3))
                    runs.append(server.import_run(path))
            server.remove_run(runs[-1]['id'])
            before = server.check_repeatability(*runs[:2])
            self.assertEqual(before['mode'], 'contrast')
            self.assertEqual(before['used'], 2)
            self.assertEqual(len(before['events']), 3)
        backup.create(self.source, self.snapshot)
        backup.restore(self.snapshot, self.dest)
        with patch.object(server, 'DATA', self.dest), patch.object(server, 'JOBS', None):
            selected = [server.load_run(run['id']) for run in runs[:2]]
            self.assertEqual(server.check_repeatability(*selected), before)
            server.restore_run(removed_sessions(self.dest)[0])
            self.assertEqual(server.check_repeatability(*selected)['used'], 3)
        with patch.object(server, 'DATA', self.source):
            self.assertEqual(server.check_repeatability(*runs[:2]), before)

    def test_corruption_with_unchanged_file_length_blocks_restore(self):
        backup.create(self.source,self.snapshot)
        stored = self.snapshot/'data'/self.sample.relative_to(self.source)
        stored.write_text('Fuel 59 L',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'verification failed'):
            backup.restore(self.snapshot,self.dest)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.sample.read_text(encoding='utf-8'),'Fuel 58 L')

    def test_renamed_missing_extra_and_untrusted_manifest_entries(self):
        backup.create(self.source,self.snapshot)
        payload = self.snapshot/'data'
        extra = payload/'extra'
        extra.write_bytes(b'x')
        with self.assertRaisesRegex(ValueError,'contents changed'):
            backup.verify(self.snapshot)
        extra.rename(self.root/'extra')
        clean = backup.verify(self.snapshot)
        stored = payload/self.sample.relative_to(self.source)
        stored.rename(self.root/'moved')
        with self.assertRaisesRegex(ValueError,'contents changed'):
            backup.verify(self.snapshot)
        (self.root/'moved').rename(stored)
        path = self.snapshot/'manifest.json'
        for invalid in ({**clean,'format':'future'}, {'files':None},
                        {**clean,'files':{**clean['files'],'../outside':{}}}):
            path.write_text(json.dumps(invalid),encoding='utf-8')
            with self.assertRaises(ValueError):
                backup.restore(self.snapshot,self.dest)
            self.assertFalse(self.dest.exists())

    def test_will_not_replace_an_existing_path_or_copy_inside_itself(self):
        backup.create(self.source,self.snapshot)
        self.dest.mkdir(parents=True)
        for existing in (self.source,self.dest,self.snapshot,self.sample):
            with self.subTest(path=existing), self.assertRaisesRegex(ValueError,'new directory'):
                backup.restore(self.snapshot,existing)
        with self.assertRaisesRegex(ValueError,'new directory'):
            backup.create(self.source,self.snapshot)
        with self.assertRaisesRegex(ValueError,'outside'):
            backup.create(self.source,self.source/'recursive')
        with self.assertRaisesRegex(ValueError,'outside'):
            backup.restore(self.snapshot,self.snapshot/'recursive')
        self.assertFalse((self.source/'recursive').exists())
        self.assertEqual(list(self.dest.iterdir()),[])

    def test_interrupted_or_moving_source_never_publishes_partial_data(self):
        with patch.object(backup,'_checksum',side_effect=OSError('cannot read copied data')):
            with self.assertRaisesRegex(OSError,'cannot read'):
                backup.create(self.source,self.snapshot)
        self.assertFalse(self.snapshot.exists())
        original = backup._scan
        calls = []
        def concurrent_save(root):
            calls.append(root)
            if len(calls)==2:
                (self.source/'saved-after-start').write_bytes(b'later')
            return original(root)
        with patch.object(backup,'_scan',side_effect=concurrent_save):
            with self.assertRaisesRegex(ValueError,'changed'):
                backup.create(self.source,self.snapshot)
        self.assertEqual(list(self.snapshot.parent.iterdir()),[])

    def test_a_changed_backup_during_restore_cannot_publish(self):
        backup.create(self.source,self.snapshot)
        original = backup._copy
        def alter_source(source, destination):
            (source/'live-sessions'/'events.jsonl').write_bytes(b'{"lap":18}\n')
            return original(source,destination)
        with patch.object(backup,'_copy',side_effect=alter_source):
            with self.assertRaisesRegex(ValueError,'verification failed'):
                backup.restore(self.snapshot,self.dest)
        self.assertFalse(self.dest.exists())

    def test_cli_round_trip_without_python_site_packages_and_explicit_errors(self):
        def invoke(*args):
            return subprocess.run([sys.executable, '-I', '-S', '-B', backup.__file__, *map(str,args)],
                                  capture_output=True,text=True,timeout=15)
        for args in [('create',self.snapshot,'--source',self.source), ('verify',self.snapshot),
                     ('restore',self.snapshot,self.dest)]:
            result = invoke(*args)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('Verified 2 files',result.stdout)
        result = invoke('restore',self.snapshot,self.dest)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Nothing was replaced',result.stderr)


if __name__=='__main__':
    unittest.main()
