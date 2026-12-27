"""End-to-end race decisions through the real collector with isolated, deterministic SDK frames."""
import copy
import tempfile
import unittest
from pathlib import Path

from live import LiveService
from live_plan import binding, preview
from live_strategy import calculate, validate_plan
from pit_control import PitError
from test_remote import FakeSDK, command_body, ENGINEER


class CollectorCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.now = 0
        self.sdk = FakeSDK()
        self.restart()
        self.feed()

    def restart(self):
        if hasattr(self, 'live'):
            self.live.close()
        self.live = LiveService(Path(self.folder.name), self.sdk, clock=lambda: self.now)
        self.addCleanup(self.live.close)

    def feed(self, progress=0, fuel=10, *, pit=False, service=False, step=.25, **data):
        self.now += step
        frame = self.sdk.frame(self.now)
        lap, pct = int(progress), progress % 1
        frame['values'].update(LapCompleted=lap, LapDistPct=pct, FuelLevel=fuel, OnPitRoad=pit,
                               PitstopActive=service, PlayerCarInPitStall=service,
                               CarIdxLapCompleted=[lap]*3, CarIdxLapDistPct=[pct]*3,
                               CarIdxOnPitRoad=[pit, False, False])
        frame['values'].update(data)
        self.live.ingest(frame)

    def save(self, **updates):
        return self.live.update_plan({**self.live.plan, **updates}, self.live.record['id'],
                                     self.live.record['plan_revisions'])

    def plan(self, **overrides):
        return self.save(**dict(dict(pace_seconds=60, burn_litres=2, capacity_litres=10, race_laps=10,
                                    pit_loss_seconds=20, refuel_lps=2, active_scenario='auto-long'), **overrides))

    def decision(self):
        return self.live.snapshot()['strategy']['decision']

    def approach(self):
        for i in range(1, 16): self.feed(i/4, 10-i/2)
        self.assertEqual(self.decision()['status'], 'approaching')


class Commitments(CollectorCase):
    def test_suggestion_stays_fixed_when_consumption_changes_and_after_restart(self):
        snap = self.plan()
        self.assertEqual([s['lap'] for s in snap['commitment']['stops']], [4, 8])
        original = self.decision()
        self.feed(.25, 9.5)
        after = self.save(burn_litres=1.5)
        self.assertEqual(self.decision()['lap'], 4)
        self.assertEqual(self.decision()['id'], original['id'])
        self.assertNotEqual(self.decision()['revision'], original['revision'])
        self.assertFalse(self.decision()['loadable'])  # The fixed 8 L would overfill.
        self.assertEqual(self.decision()['status'], 'at risk')
        self.assertEqual(after['commitment']['stops'][0]['fuel_litres'], 8)
        self.restart()
        self.feed(.3, 9.4)
        self.assertEqual(self.decision()['id'], original['id'])
        self.assertEqual(self.decision()['lap'], 4)
        self.assertTrue(self.live.snapshot()['session']['driver_coverage_gap'])

    def test_stale_preview_does_not_commit_a_different_strategy(self):
        snap = self.plan(active_scenario=None)
        shown = preview(snap['strategy']['scenarios'][0])
        self.feed(.25, 8)
        with self.assertRaisesRegex(PitError, 'forecast changed'):
            self.save(active_scenario='auto-long', commit_preview=shown)
        self.assertIsNone(self.live.commitment)
        self.assertEqual(self.live.record['plan_revisions'], 1)

    def test_missed_stop_is_persistent_and_can_only_be_reviewed_once(self):
        self.plan()
        self.approach()
        self.feed(4.01, 1.98)
        self.assertEqual(self.decision()['status'], 'missed')
        self.assertFalse(self.decision()['loadable'])
        self.feed(4.25, 1.5)
        self.assertEqual(self.decision()['lap'], 4)
        active = self.live.snapshot()['strategy']['scenarios'][0]
        self.assertFalse(active['feasible'])
        self.assertFalse(active['timeline'])
        self.assertEqual(sum(e['key']=='stop-missed' for e in self.live.events), 1)
        review = dict(id=self.decision()['id'], lap=4, action='cancelled')
        with self.assertRaises(ValueError): self.save(stop_review={**review, 'id': 'old'})
        after = self.save(stop_review=review)
        self.assertEqual(after['commitment']['stops'][0]['status'], 'cancelled')
        self.assertEqual(self.decision()['lap'], 8)
        self.assertEqual(self.decision()['status'], 'at risk')
        with self.assertRaises(ValueError): self.save(stop_review=review)
        self.save(active_scenario=None)
        self.assertIsNone(self.decision())

    def test_observed_refuel_and_exit_advance_to_next_stop(self):
        self.plan()
        self.approach()
        self.feed(3.95, 2.1, pit=True)
        self.assertEqual(self.decision()['status'], 'entered')
        self.feed(4, 2, pit=True, service=True)
        self.feed(4, 10, pit=True, service=True)
        self.assertEqual(self.decision()['status'], 'servicing')
        self.feed(4.05, 9.9)
        self.assertEqual(self.decision()['lap'], 8)
        self.assertTrue(self.decision()['loadable'])
        self.assertEqual(self.live.commitment['stops'][0]['status'], 'completed')
        events = self.live.history(self.live.record['id'], 'planned_stop')['journal']
        self.assertEqual([e['stop']['status'] for e in events], ['approaching','entered','servicing','completed'])

    def test_drive_through_does_not_count_as_planned_service(self):
        self.plan()
        self.approach()
        self.feed(3.9, 2.2, pit=True)
        self.feed(4.05, 1.9)
        self.assertEqual(self.decision()['status'], 'review')
        self.assertIn('drive-through', self.decision()['reason'])
        self.assertFalse(self.decision()['loadable'])

    def test_gap_or_reconnect_during_service_requires_review(self):
        self.plan()
        self.approach()
        self.feed(3.9, 2.2, pit=True)
        self.feed(4.05, 9.9, step=5)
        self.assertEqual(self.decision()['status'], 'review')
        self.assertIn('Coverage interrupted', self.decision()['reason'])

    def test_expired_manual_and_sdk_timers_freeze_a_single_finish_crossing(self):
        self.feed(10.1, step=600, SessionTimeRemain=0, SessionLapsTotal=32767)
        self.save(pace_seconds=60, burn_litres=2, race_minutes=10)
        self.assertEqual(self.live.snapshot()['strategy']['finish_crossing'], 11)
        self.feed(11.1, step=60, SessionTimeRemain=0, SessionLapsTotal=32767)
        self.assertEqual(self.live.snapshot()['strategy']['message'], 'Race target reached.')
        self.save(race_minutes=None)
        self.assertEqual(self.live.snapshot()['strategy']['finish_crossing'], 12)
        self.feed(12.1, step=60, SessionTimeRemain=0, SessionLapsTotal=32767)
        self.assertEqual(self.live.snapshot()['strategy']['message'], 'Race target reached.')
        self.feed(13.1, step=60, SessionTimeRemain=0, SessionLapsTotal=32767)
        self.assertIsNone(self.live.snapshot()['strategy']['remaining_laps'])

    def test_replay_seeks_do_not_fragment_real_history_or_create_fake_laps(self):
        self.plan()
        before = copy.deepcopy(self.live.record)
        for time in (79, 2, 70, 10):
            self.feed(20, 50, IsReplayPlaying=True, SessionTime=time, SessionUniqueID=time)
            snap = self.live.snapshot()
            self.assertTrue(snap['session']['replay'])
            self.assertFalse(snap['strategy']['scenarios'])
            self.assertFalse(snap['strategy']['decision']['loadable'])
        self.assertEqual(self.live.record, before)
        self.assertEqual(len(self.live.history()), 1)
        self.assertFalse(self.live.laps)
        with self.assertRaises(PitError): self.save(reserve_laps=0)
        self.feed(.1, 9.8)
        self.assertFalse(self.live.snapshot()['session']['replay'])
        self.assertEqual(self.live.record['id'], before['id'])
        self.assertEqual(len(self.live.record['gaps']), 1)
        self.assertEqual(len(self.live.trace), 2)

    def test_replay_first_creates_no_checkpoint_at_all(self):
        with tempfile.TemporaryDirectory() as work:
            live = LiveService(work, self.sdk, clock=lambda: self.now)
            try:
                self.sdk.replay = True
                live.ingest(self.sdk.frame(300))
                self.assertTrue(live.snapshot()['session']['replay'])
                self.assertFalse(live.history())
                self.assertIsNone(live.record)
            finally:
                live.close()

    def test_transient_error_suspends_predictions_immediately(self):
        self.plan()
        self.live.error = 'Interrupted'
        self.assertEqual(self.live.snapshot()['status'], 'stale')
        self.assertFalse(self.decision()['loadable'])
        self.feed(.1, 9.8)
        self.assertTrue(self.decision()['loadable'])


class FieldTiming(CollectorCase):
    def test_delayed_lap_result_is_attributed_once_at_the_original_crossing(self):
        self.feed(1, 8, CarIdxLastLapTime=[60]*3)
        at = self.now
        car = self.live.snapshot()['cars'][1]
        self.assertTrue(car['lap_time_pending'])
        self.assertIsNone(car['last_lap_seconds'])
        self.assertFalse(car['lap_history'])
        for tick in range(10): self.feed(1, 8)
        self.feed(1.05, 8, CarIdxLastLapTime=[60, 61.25, 60])
        car = self.live.snapshot()['cars'][1]
        self.assertEqual(car['lap_history'][0]['time'], 61.25)
        self.assertEqual(car['lap_history'][0]['session_time'], at)
        self.assertEqual(car['lap_history'][0]['lap'], 1)
        self.assertIsNone(car['observed_pace_seconds'])  # first partial lap
        self.assertEqual(len(self.live.history(self.live.record['id'], 'car_lap')['journal']), 1)

    def test_identical_result_requires_an_independent_full_lap_interval(self):
        for tick in range(1, 498):
            self.feed(tick / 240, 10-tick / 120)
        car = self.live.snapshot()['cars'][1]
        self.assertIsNone(car['lap_history'][0]['time'])
        self.assertEqual(car['lap_history'][1]['source'], 'observed crossing')
        self.assertEqual(car['observed_pace_seconds'], 60)

    def test_gap_or_multi_lap_jump_never_fills_in_old_sdk_times(self):
        self.feed(1, 8)
        self.feed(4, 2, step=5)
        car = self.live.snapshot()['cars'][0]
        self.assertFalse(car['lap_time_pending'])
        self.assertIsNone(car['observed_pace_seconds'])
        self.assertTrue(all(l['time'] is None for l in car['lap_history']))
        self.assertEqual([l['lap'] for l in car['lap_history']], [1])


class PitDrafts(CollectorCase):
    def setUp(self):
        super().setUp()
        self.live.pit.authorize(True, ENGINEER)

    def planned(self):
        decision = self.decision()
        return command_body(self.live, plan_stop=binding(decision), fuel_litres=decision['fuel_litres'],
                            fuel_enabled=True, tires={c: decision['tires'] for c in self.sdk.pressures})

    def test_unknown_stall_blocks_submission_and_pending_dispatch(self):
        self.live.pit.submit(command_body(self.live), ENGINEER)
        self.feed(PlayerCarInPitStall=None)
        self.live.pit.process()
        with self.assertRaisesRegex(PitError, 'stall'):
            self.live.pit.submit(command_body(self.live), ENGINEER)
        self.assertEqual(self.sdk.calls, [])

    def test_changed_revision_rejects_queued_draft_and_later_submission(self):
        self.plan()
        body = self.planned()
        self.live.pit.submit(body, ENGINEER)
        self.save(pit_loss_seconds=21)
        self.live.pit.process()
        self.assertEqual(self.sdk.calls, [])
        self.assertEqual(self.live.pit.status()['commands'][-1]['status'], 'failed')
        with self.assertRaisesRegex(PitError, 'committed stop'):
            self.live.pit.submit({**self.planned(), 'plan_stop': body['plan_stop']}, ENGINEER)

    def test_last_moment_fuel_shortfall_invalidates_draft_even_without_plan_edit(self):
        self.plan()
        self.live.pit.submit(self.planned(), ENGINEER)
        self.feed(.1, 6)
        self.live.pit.process()
        self.assertEqual(self.sdk.calls, [])
        self.assertIn('committed stop', self.live.pit.status()['commands'][-1]['message'])

    def test_planned_quantities_must_match_and_readback_does_not_complete_service(self):
        self.plan()
        for override in ({'fuel_litres': 7}, {'auto_fuel': True}, {'fuel_enabled': False},
                         {'tires': dict(lf=True,rf=False,lr=False,rr=False)}):
            with self.assertRaises(PitError):
                self.live.pit.submit({**self.planned(), **override}, ENGINEER)
        self.live.pit.submit(self.planned(), ENGINEER)
        self.live.pit.process()
        self.assertEqual(self.sdk.calls, [('fuel', 8)])
        self.feed(.1, 9.8)
        self.assertEqual(self.live.pit.status()['commands'][-1]['status'], 'confirmed')
        self.assertEqual(self.decision()['status'], 'planned')

    def test_single_service_only_writes_the_change(self):
        self.live.pit.submit(command_body(self.live, fuel_litres=None, fast_repair=False,
            tires={c: False for c in self.sdk.pressures}, tear_off=True), ENGINEER)
        self.live.pit.process()
        self.assertEqual(self.sdk.calls, [('clear_fr', 0)])

    def test_margin_warning_survives_new_commands_and_checkpoint(self):
        self.live.pit.submit(command_body(self.live, fuel_litres=None, auto_fuel=True,
                                        auto_fuel_margin_laps=.8), ENGINEER)
        self.live.pit.process()
        self.feed()
        self.live.pit.submit(command_body(self.live, fuel_litres=None, fast_repair=False), ENGINEER)
        self.live.pit.process()
        self.feed()
        self.assertEqual(self.live.pit.status()['margin_to_verify'], .8)
        self.restart()
        self.feed()
        self.assertEqual(self.live.pit.status()['margin_to_verify'], .8)
        self.assertFalse(self.live.pit.enabled)


class StrategyEvidence(unittest.TestCase):
    def setUp(self):
        self.state = dict(status='connected', session=dict(driver_id='100', session_type='Race', elapsed_seconds=30),
                          player=dict(LapCompleted=7, LapDistPct=.2, FuelLevel=2.3))
        self.plan = dict(burn_litres=2, pace_seconds=60, race_laps=12, capacity_litres=10)

    def forecast(self, **changes):
        return calculate(self.state, validate_plan({**self.plan, **changes}))

    def test_reserve_cannot_be_kept_to_next_line_or_even_reached(self):
        result = self.forecast()
        self.assertEqual(result['window'], 'reserve')
        self.assertIsNone(result['latest_safe_pit_lap'])
        self.assertAlmostEqual(result['reserve_shortfall_litres'], 1.3)
        self.state['player']['FuelLevel'] = 1.5
        result = self.forecast()
        self.assertEqual(result['window'], 'short')
        self.assertIsNone(result['latest_safe_pit_lap'])
        self.assertAlmostEqual(result['next_line_fuel'], -.1)

    def test_whole_litre_rounding_stays_inside_actual_headroom_and_costs_real_time(self):
        self.state['player'].update(LapCompleted=0, LapDistPct=0, FuelLevel=9.5)
        scenario = dict(id='custom', stops=[dict(lap=4, fuel_litres=8.5)])
        result = self.forecast(race_laps=7, scenarios=[scenario], pit_loss_seconds=12, refuel_lps=2, reserve_laps=.5)
        manual = result['scenarios'][-1]
        self.assertTrue(manual['feasible'])
        self.assertEqual(manual['timeline'][0]['fuel_litres'], 8)
        self.assertEqual(manual['timeline'][0]['fuel_after'], 9.5)
        self.assertEqual(manual['pit_loss_seconds'], 16)
        # Whole-litre loading can make an otherwise feasible fractional plan fail.
        impossible = self.forecast(race_laps=8, scenarios=[scenario], reserve_laps=.9)['scenarios'][-1]
        self.assertFalse(impossible['feasible'])

    def test_fallback_is_opt_in_and_discloses_source(self):
        self.state['laps'] = [dict(eligible=True, duration=65, fuel_used=1.8),
                              dict(eligible=False, duration=120, fuel_used=3, reasons=['pit lane'])]
        result = self.forecast(burn_litres=None)
        self.assertIsNone(result['burn_litres'])
        result = self.forecast(burn_litres=None, fuel_fallback='session')
        self.assertEqual(result['burn_litres'], 1.8)
        self.assertEqual(result['pace_source'], 'manual')
        self.assertEqual(result['burn_source'], 'Session average')
        self.assertIn('Session average', result['fallback'])

    def test_linked_driver_history_counts_toward_limits_and_duplicates_reject(self):
        self.state['player'].update(LapCompleted=0, LapDistPct=0, FuelLevel=10)
        self.state['driver_times'] = {'100': 180}
        driver = dict(id='driver-a', sim_id='100', name='A', min_drive_minutes=5)
        result = self.forecast(drivers=[driver], race_laps=3)['scenarios'][0]
        self.assertTrue(result['feasible'])
        self.assertEqual(result['driver_times'], {'driver-a': 360})
        with self.assertRaises(ValueError):
            self.forecast(drivers=[driver, {**driver,'id':'driver-b'}])
        result = self.forecast(drivers=[{**driver,'sim_id':'101'}], race_laps=3)['scenarios'][0]
        self.assertFalse(result['feasible'])
        self.assertIn('Assign the current driver', str(result['errors']))
