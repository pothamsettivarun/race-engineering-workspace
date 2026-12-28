"""Restart a collector from real on-disk checkpoints and interrupted writes."""
import json
from pathlib import Path
import tempfile
import unittest

from live import LiveService
from test_live import sample


class LiveRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        live = LiveService(self.data, clock=lambda:1)
        try:
            live.ingest(sample(1))
            self.sid = live.record['id']
            self.checkpoint = live.root/(self.sid+'.json')
            self.journal = self.checkpoint.with_suffix('.jsonl')
            live.update_plan({'race_minutes':480}, self.sid)
        finally:
            live.close()
        self.record = json.loads(self.checkpoint.read_text(encoding='utf8'))

    def restart(self):
        live = LiveService(self.data, clock=lambda:10)
        self.addCleanup(live.close)
        live.ingest(sample(10))
        return live

    def test_partial_utf8_tail_keeps_the_next_event_and_preserves_original_bytes(self):
        with self.journal.open('ab') as f:
            f.write(b'{"kind":"alert","message":"incomplete \xe2\x80')
        original = self.journal.read_bytes()
        live = self.restart()
        self.assertEqual(live.record['id'],self.sid)
        history = live.history(self.sid)
        self.assertEqual(history['journal_unreadable'],1)
        self.assertTrue(self.journal.read_bytes().startswith(original+b'\n'))
        restart = next(j for j in history['journal'] if j.get('key')=='restart')
        self.assertEqual(restart['session_time'],10)
        self.assertEqual(live.plan['race_minutes'],480)
        self.assertFalse(live.pit.enabled)

    def test_complete_tail_without_newline_and_physical_page_cursor(self):
        with self.journal.open('ab') as f:
            f.write(b'null\n{}\n{"kind":"planned_stop"}\n')
            for lap in range(501):
                if lap:
                    f.write(b'\n')
                f.write(json.dumps({'kind':'car_lap','lap':lap,'index':99999}).encode())
        live = self.restart()
        newest = live.history(self.sid,'car_lap')
        self.assertEqual(newest['journal_unreadable'],3)
        self.assertEqual([item['lap'] for item in newest['journal']],list(range(1,501)))
        older = live.history(self.sid,'car_lap',newest['before'])
        self.assertEqual([item['lap'] for item in older['journal']],[0])
        self.assertIsNone(older['before'])
        self.assertIsNone(live.history(self.sid,'player_lap')['before'])

    def test_bad_numbers_and_incomplete_payloads_do_not_break_a_page(self):
        with self.journal.open('ab') as f:
            f.write(b'{"kind":"alert","session_time":NaN}\n')
            f.write(b'{"kind":"car_lap","time":1e400}\n')
            f.write(b'{"kind":"pit_command_requested","requested":null}\n')
            f.write(b'{"kind":"alert","message":"\\ud800"}\n')
            f.write(b'{"kind":"alert","message":"Still available"}\n')
        live = self.restart()
        result = live.history(self.sid)
        self.assertEqual(result['journal_unreadable'],4)
        self.assertIn('Still available',[row.get('message') for row in result['journal']])
        json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf8')

    def test_broken_neighbor_does_not_hide_or_block_a_valid_restart(self):
        path = self.checkpoint.with_name('a'*32+'.json')
        path.write_text('null',encoding='utf8')
        live = self.restart()
        self.assertEqual(live.record['id'],self.sid)
        entries = {entry['id']:entry for entry in live.history()}
        self.assertEqual(entries[self.sid]['status'],'active')
        self.assertEqual(entries[path.stem]['status'],'unreadable')
        with self.assertRaisesRegex(ValueError,'checkpoint'):
            live.history(path.stem)
        self.assertEqual(path.read_text(encoding='utf8'),'null')

    def test_misplaced_checkpoint_cannot_overwrite_another_session(self):
        other = 'b'*32
        self.checkpoint.write_text(json.dumps({**self.record,'id':other}),encoding='utf8')
        before = self.checkpoint.read_bytes()
        live = self.restart()
        self.assertNotIn(live.record['id'],(self.sid,other))
        live._checkpoint()
        self.assertFalse(self.checkpoint.with_name(other+'.json').exists())
        self.assertEqual(self.checkpoint.read_bytes(),before)

    def test_incomplete_race_decisions_are_never_rearmed_or_overwritten(self):
        broken_stop = {'lap':4,'status':'missed','fuel_litres':8,'tires':False,'driver':None}
        incomplete = {'id':'c'*32,'scenario_id':'auto-long','name':'Long','progress':1,
                      'revision':1,'stops':[broken_stop]}
        for change in ({'plan':{'race_minutes':-5}}, {'commitment':{'stops':[]}},
                       {'plan':{'active_scenario':'auto-long'},'commitment':incomplete},
                       {'driver_times':{'100':'unknown'}}, {'gaps':None}, {'last_session_time':'1'},
                       {'session':{'uncovered_seconds':[]}}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as folder:
                live = LiveService(Path(folder), clock=lambda:10)
                live.root.mkdir(parents=True,exist_ok=True)
                path = live.root/self.checkpoint.name
                before = json.dumps({**self.record,**change}).encode()
                path.write_bytes(before)
                try:
                    live.ingest(sample(10))
                    self.assertNotEqual(live.record['id'],self.sid)
                    self.assertIsNone(live.commitment)
                    self.assertFalse(live.pit.enabled)
                    self.assertTrue(any(e['key']=='restart_incomplete' for e in live.events))
                finally:
                    live.close()
                self.assertEqual(path.read_bytes(),before)


if __name__=='__main__':
    unittest.main()
