"""Reconcile measured player burn with delayed simulator lap times."""
from pathlib import Path
import shutil
import tempfile
import unittest

from live import LiveService
from live_fuel import bases
from test_live import sample


class PlayerTimingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 0
        self.live = LiveService(Path(tmp.name), clock=lambda:self.now)
        self.addCleanup(self.live.close)

    def feed(self, t, reported, **values):
        self.now = t
        frame = sample(t, lap=int(t//10), pct=t%10/10, fuel=30-t/5)
        frame['values'].update(LapLastLapTime=reported, **values)
        self.live.ingest(frame)

    def cross(self, previous=9., at_line=None):
        for tick in range(80):
            self.feed(tick/4, previous)
        self.feed(20, previous if at_line is None else at_line)

    def test_delayed_readback_is_counted_once_at_the_original_line(self):
        self.cross()
        self.assertEqual(self.live.fuel_totals['sample_count'],0)
        self.assertIsNone(bases(self.live.laps)[0]['burn_litres'])
        self.assertIn('waiting for simulator timing', self.live.laps[-1]['reasons'])
        for t in (20.25,20.5,20.75):
            self.feed(t,9.)
        self.feed(21,10.03)
        self.feed(21.25,10.03)
        self.assertEqual(self.live.fuel_totals['sample_count'],1)
        self.assertAlmostEqual(self.live.fuel_totals['fuel_litres'],2.)
        self.assertEqual(bases(self.live.laps)[0]['burn_litres'],2.)
        laps = self.live.history(self.live.record['id'],'player_lap')['journal']
        self.assertEqual([l['number'] for l in laps],[1,2])
        self.assertEqual(laps[-1]['session_time'],20)
        self.assertEqual(laps[-1]['duration'],10.)
        self.assertEqual(laps[-1]['simulator_seconds'],10.03)

    def test_wrong_lap_time_does_not_feed_the_fuel_plan(self):
        self.cross(previous=0.)
        self.feed(20.25,11.5)
        self.assertFalse(self.live.laps[-1]['eligible'])
        self.assertIn('simulator timing mismatch',self.live.laps[-1]['reasons'])
        self.assertEqual(self.live.fuel_totals['sample_count'],0)
        self.assertIsNone(bases(self.live.laps)[0]['burn_litres'])

    def test_equal_readings_require_a_matching_interval(self):
        self.cross(previous=10.)
        for tick in range(1,21):
            self.feed(20+tick/4,10.)
        self.assertTrue(self.live.laps[-1]['eligible'])
        self.assertEqual(self.live.fuel_totals['sample_count'],1)

    def test_timeout_between_ticks_uses_only_in_window_readings(self):
        self.cross(previous=10.)
        for tick in range(1,20):
            self.feed(20+tick/4,10.)
        self.feed(25.04, 9.)
        self.assertTrue(self.live.laps[-1]['eligible'])
        self.assertEqual(self.live.laps[-1]['simulator_seconds'],10.)

    def test_invalid_result_expires_and_cannot_be_reused(self):
        self.cross()
        for tick in range(1,21):
            self.feed(20+tick/4,-1.)
        self.feed(25.25,10.)
        self.assertFalse(self.live.laps[-1]['eligible'])
        self.assertEqual(self.live.fuel_totals['sample_count'],0)

    def test_immediate_result_and_next_lap_incident_are_separate(self):
        self.cross(at_line=10.02)
        self.feed(20.25,10.02,PlayerCarMyIncidentCount=1)
        self.assertTrue(self.live.laps[-1]['eligible'])
        self.assertEqual(self.live.fuel_totals['sample_count'],1)

    def test_gap_cannot_validate_a_pending_lap(self):
        self.cross()
        self.feed(21,10.)
        self.assertIn('timing interrupted', self.live.laps[-1]['reasons'])
        self.assertEqual(self.live.fuel_totals['sample_count'],0)

    def test_abrupt_restart_cannot_leave_a_lap_waiting_forever(self):
        self.cross()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)/'copy'
            shutil.copytree(self.live.data, copy)
            recovered = LiveService(copy, clock=lambda:21.)
            try:
                frame = sample(21, lap=2, pct=.1, fuel=25.8)
                frame['values']['LapLastLapTime'] = 10.
                recovered.ingest(frame)
                self.assertEqual(recovered.record['id'], self.live.record['id'])
                self.assertEqual(recovered.laps[-1]['reasons'], ['timing interrupted'])
                self.assertFalse(recovered.laps[-1]['eligible'])
                self.assertEqual(recovered.fuel_totals['sample_count'], 0)
            finally:
                recovered.close()

    def test_restarting_cannot_turn_pending_evidence_into_a_clean_lap(self):
        self.cross()
        self.live.close()
        saved = self.live.history(self.live.record['id'])
        self.assertFalse(saved['laps'][-1]['eligible'])
        self.assertIn('timing interrupted',saved['laps'][-1]['reasons'])
        self.assertEqual(saved['fuel_totals']['sample_count'],0)
