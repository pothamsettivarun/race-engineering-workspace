"""Sustained event evidence must be causal, ordered and continuous."""
import unittest

import numpy as np

from test_thermal_history import trace
from thermal_events import Sustained
from tire_history import wheel_histories


class EventTests(unittest.TestCase):
    def test_irregular_windows_match_direct_scan_across_chunk_boundaries(self):
        rng = np.random.default_rng(46)
        times = np.cumsum(rng.uniform(.07, .14, 800))
        y = 70 + 14*np.sin(times*1.8) + rng.uniform(-1, 1, len(times))
        detector = Sustained(10, hold_s=.75)
        high = low = None
        drops = rises = cursor = 0
        latest = None
        for end in range(25, len(y)+1, 25):
            idx = np.arange(cursor, end)
            detector.extend(times, idx, y[idx])
            for j in idx:
                prior = np.flatnonzero(times[j]-times[:j] >= .75)
                if not len(prior):
                    continue
                i = prior[-1]
                floor, ceiling = min(y[i:j+1]), max(y[i:j+1])
                if low is None:
                    high = max(high, floor) if high is not None else floor
                    if high-ceiling >= 10:
                        drops += 1
                        low = ceiling
                        latest = j
                else:
                    low = min(low, ceiling)
                    if floor-low >= 10:
                        rises += 1
                        high, low = floor, None
            state = detector.snapshot()
            self.assertEqual((state['drops'], state['rises']), (drops, rises))
            if latest is not None:
                self.assertEqual(state['latest']['confirmed_at'], latest)
            cursor = end
        self.assertGreater(rises, 10)

    def test_positions_wrap_and_all_confirmations_before_lap_start(self):
        values = np.repeat([80., 70., 65., 76., 66., 90.], 6)
        ticks = np.arange(len(values))
        data = dict(SessionTime=ticks, SessionNum=ticks*0, OnPitRoad=ticks*0,
                    LFtempL=values-1, LFtempM=values, LFtempR=values+1,
                    Lap=(ticks+8)//10+1, LapDistPct=((ticks+8)%10)/10)

        def history(*starts):
            result = wheel_histories(data, {'LF': ticks}, starts, [], 1)
            return [result[i]['LF']['sustained'] for i in starts]

        early, later, both = history(12, 24, 30)
        self.assertEqual(early, history(12)[0])
        self.assertEqual(both, history(30)[0])
        pos = later['latest']['track']
        self.assertEqual(pos['high'], [dict(lap=1, pct=80.), dict(lap=2, pct=30.)])
        self.assertEqual(pos['confirmed'], dict(lap=2, pct=90.))
        self.assertEqual(pos['low'][1], dict(lap=3, pct=50.))
        self.assertEqual(pos['rise'][1], dict(lap=4, pct=10.))
        self.assertNotIn('rise', early['latest']['track'])
        self.assertEqual(early['latest']['track']['low'][1], pos['confirmed'])
        self.assertEqual(sum(early['by_position']['rises']), 0)
        self.assertEqual(both['by_position']['drops'], [0,0,0,0,0,0,0,1,0,1,0])
        self.assertEqual(both['by_position']['rises'][1], 1)
        data['LapDistPct'][11] = 1.
        self.assertEqual(history(12)[0]['by_position']['drops'][0], 1)
        for bad in (np.nan, -1., 1.001):
            data['LapDistPct'][11] = bad
            event = history(12)[0]
            self.assertIsNone(event['latest']['track']['confirmed'])
            self.assertEqual(event['by_position']['drops'][-1], 1)
        del data['LapDistPct']
        missing = history(30)[0]
        self.assertEqual(missing['by_position']['drops'][-1], 2)
        self.assertEqual(missing['drops'], both['drops'])

    def test_time_exposure_follows_every_endpoint_and_preserves_early_snapshots(self):
        values = np.repeat([80., 65., 85., 60., 90.], 6)
        ticks = np.arange(len(values))
        fraction = np.where(ticks < 10, .25, .48)
        fraction[10] = 1.
        fraction[11] = np.nan
        data = dict(SessionTime=ticks, SessionNum=ticks*0, OnPitRoad=ticks*0,
                    LFtempL=values-1, LFtempM=values, LFtempR=values+1,
                    Lap=np.ones(len(ticks)), LapDistPct=fraction)
        snapshots = wheel_histories(data, {'LF': ticks}, [12, 18, 24], [], 1)
        early = snapshots[12]['LF']['sustained']['exposure']
        self.assertEqual(early['seconds'], 11.)
        self.assertEqual(early['by_position_s'], [1,0,9,0,0,0,0,0,0,0,1])
        self.assertEqual(early['drops_by_position_per_min'][-1], 60.)
        self.assertEqual(early['drops_by_position_per_min'][2], 0.)
        self.assertIsNone(early['drops_by_position_per_min'][4])
        late = snapshots[24]['LF']['sustained']['exposure']
        self.assertEqual(late['seconds'], 23.)
        self.assertAlmostEqual(late['drops_per_min'], 120/23)
        self.assertAlmostEqual(late['rises_per_min'], 60/23)
        self.assertEqual(late['drops_by_position_per_min'][4], 5.)
        self.assertEqual(late['rises_by_position_per_min'][4], 5.)
        self.assertEqual(late, wheel_histories(data, {'LF': ticks}, [24], [], 1)[24]['LF']['sustained']['exposure'])

    def test_exposure_excludes_stops_gaps_duplicates_and_previous_wheel(self):
        t = np.arange(35, dtype=float)
        t[1] = .8
        t[3] = 2.
        t[7:] += 1.
        t[15] += .25
        x = trace([80]*20+[60]*15, 34, times=t, pit=(4, 5))[34]['LF']['sustained']
        # 34 elapsed seconds, less one 2 s gap, one 2 s pit-entry interval,
        # and the two remaining intervals ending in or leaving the pit.
        self.assertAlmostEqual(x['exposure']['seconds'], 28.)
        self.assertAlmostEqual(x['exposure']['by_position_s'][-1], 28.)
        self.assertAlmostEqual(x['exposure']['drops_per_min'], 60/28)
        y = trace([80]*20+[60]*15, 34, times=t, reset=12)[34]['LF']['sustained']
        self.assertAlmostEqual(y['exposure']['seconds'], t[33]-t[12])
        self.assertAlmostEqual(y['exposure']['drops_per_min'], 60/(t[33]-t[12]))

    def test_no_event_with_valid_exposure_is_zero(self):
        v = [80, 81]*25
        x = trace(v, 45)[45]['LF']
        for field in ('extended', 'sustained'):
            self.assertIsNone(x[field]['latest'])
            self.assertEqual(x[field]['exposure']['seconds'], 44.)
            self.assertEqual(x[field]['exposure']['drops_per_min'], 0.)
            self.assertEqual(x[field]['exposure']['rises_per_min'], 0.)

    def test_hot_spikes_and_short_dips_do_not_count(self):
        for values in ([65]*7+[120]+[65]*8, [80]*6+[65]*5+[80]*7, [80]*6+[71]*7):
            t = trace(values+[0], len(values))[len(values)]['LF']
            self.assertEqual(t['sustained']['drops'], 0)
        self.assertIsNone(trace([80, 76, 65, 62], 3)[3]['LF']['sustained'])

    def test_exact_threshold_cooling_reheat_and_later_drop(self):
        values = [80]*6+[70]*6+[65]*6+[76]*6+[66]*6+[200]
        history = trace(values, 11, 12, 18, 23, 24, 30)
        event = lambda n: history[n]['LF']['sustained']
        self.assertEqual(event(11)['drops'], 0)
        self.assertEqual(event(12)['latest']['low_samples'], [6, 11])
        self.assertEqual(event(18)['latest']['low_samples'], [12, 17])
        self.assertIsNone(event(23)['latest']['rise_c'])
        self.assertEqual(event(24)['latest']['rise_samples'], [18, 23])
        self.assertEqual(event(24)['latest']['confirmed_at'], 11)
        self.assertEqual((event(30)['drops'], event(30)['rises']), (2, 1))
        self.assertEqual(event(30), trace(values, 30)[30]['LF']['sustained'])
        self.assertEqual(event(24), trace(values[:24]+[-400]*7, 24)[24]['LF']['sustained'])

    def test_final_departure_before_hold_and_recovery_use_original_samples(self):
        # A brief departure at 6 returns inside the margin. The later low moves
        # the recovery baseline without moving the original onset or threshold.
        values = ([80]*6+[77, 79, 78, 76, 72]+[70]*6+[65]*6+
                  [67, 66, 67, 72]+[77]*6+[0])
        x = trace(values, 11, 17, 23, 32, 33)
        def event(i):
            return x[i]['LF']['sustained']
        self.assertNotIn('timing', event(11))
        early, late = event(17)['timing'], event(33)['timing']
        drop = early['drop']
        self.assertEqual((drop['onset'], drop['threshold'], drop['confirmed']), (8, 11, 16))
        self.assertEqual((drop['onset_to_threshold_s'], drop['onset_to_confirm_s']), (3, 8))
        self.assertEqual(drop, late['drop'])
        self.assertEqual(event(23)['latest']['low_samples'], [17, 22])
        self.assertIsNone(drop['onset_position'])
        self.assertEqual(early['status'], 'open')
        self.assertIsNone(event(32)['timing']['reheat'])
        self.assertIsNone(early['restored_pct'])
        rise = late['reheat']
        self.assertEqual((rise['onset'], rise['threshold'], rise['confirmed']), (25, 27, 32))
        self.assertEqual(late['status'], 'reheated')
        self.assertEqual(late['restored_pct'], 80.)
        self.assertEqual(late['confirmation_gap_s'], 16.)
        self.assertEqual(event(33), trace(values, 33)[33]['LF']['sustained'])
        self.assertEqual(event(17), trace(values[:17]+[120]*17, 17)[17]['LF']['sustained'])

    def test_medians_count_each_confirmation_once_and_exclude_open_recoveries(self):
        v = [80]*6+[70]*6+[82]*6+[68]*6+[68]*3+[78]*6+[64]*6+[75]
        early, late = (trace(v, 12, 18, 24, 33, 39)[i]['LF']['sustained']['timing'] for i in (12,39))
        self.assertIsNone(early['medians']['restored_pct'])
        self.assertIsNone(late['restored_pct'])
        self.assertEqual(late['status'], 'open')
        self.assertEqual(late['medians']['drop_delay_s'], 5.)
        self.assertEqual(late['medians']['reheat_delay_s'], 5.)
        self.assertEqual(late['medians']['confirmation_gap_s'], 7.5)
        self.assertAlmostEqual(late['medians']['restored_pct'], (120+100*10/14)/2)
        self.assertEqual(late, trace(v, 39)[39]['LF']['sustained']['timing'])

    def test_unfinished_recovery_is_censored_at_pit_or_gap(self):
        v = [80]*6+[68]*6+[88]*10
        t = np.arange(len(v), dtype=float)
        for kwargs in (dict(pit=(12, 13)), dict(times=t+np.where(t>=12, .6, 0.))):
            result = trace(v, 12, 13, 21, **kwargs)
            for i, status in ((12, 'open'), (13, 'interrupted'), (21, 'interrupted')):
                row = result[i]['LF']['sustained']['timing']
                self.assertEqual(row['status'], status)
                self.assertIsNone(row['confirmation_gap_s'])
                self.assertIsNone(row['reheat'])
        complete = trace(v, 21)[21]['LF']['sustained']['timing']
        self.assertGreater(complete['restored_pct'], 100.)
        self.assertEqual(complete['drop']['onset'], 6)

    def test_onset_counts_capture_multiple_events_and_a_timing_line_crossing(self):
        v = np.repeat([80., 68., 80., 68., 80.], 6)
        ticks = np.arange(len(v))
        data = dict(SessionTime=ticks, SessionNum=ticks*0, OnPitRoad=ticks*0,
                    LFtempL=v-1, LFtempM=v, LFtempR=v+1,
                    Lap=ticks//10+1, LapDistPct=(ticks%10)/10)
        result = wheel_histories(data, {'LF': ticks}, [12, 24], [], 1)
        early = result[12]['LF']['sustained']['timing']
        late = result[24]['LF']['sustained']['timing']
        self.assertEqual(early['drop']['onset_position'], dict(lap=1, pct=60.))
        self.assertEqual(early['drop']['confirmed_position'], dict(lap=2, pct=10.))
        self.assertEqual(sum(early['onset_by_position']['drops']), 1)
        self.assertEqual(late['onset_by_position']['drops'], [0,0,0,0,0,0,1,0,1,0,0])
        self.assertEqual(late['onset_by_position']['rises'][2], 1)
        self.assertIsNone(late['reheat'])

    def test_no_pair_across_a_stop_gap_or_tire_change(self):
        v = [90]*6+[65]*7+[80]*12+[0]
        for kwargs in [dict(pit=(6,)), dict(times=np.arange(26)+np.r_[np.zeros(6),np.full(20,.7)])]:
            row = trace(v, 25, **kwargs)[25]['LF']
            self.assertEqual(row['thermal']['drop_c'], 25.)
            self.assertEqual(row['sustained']['drops'], 0)
        stopped = trace(v, 25, pit=(12,))[25]['LF']['sustained']
        self.assertEqual((stopped['drops'], stopped['rises']), (1, 0))
        changed = trace(v, 25, reset=12)[25]['LF']['sustained']
        self.assertEqual(changed['drops'], 0)

    def test_dwell_uses_real_elapsed_time_and_both_window_extremes(self):
        for threshold in (0, np.inf, -1):
            with self.assertRaises(ValueError):
                Sustained(1, change_c=threshold)
        values = np.array([80]*11+[70]*12+[80]*12, float)
        times = np.arange(len(values))*.5
        times[21] -= .01
        s = Sustained(2)
        s.extend(times, np.arange(22), values[:22])
        self.assertEqual(s.snapshot()['drops'], 0)
        s.extend(times, np.arange(22,35), values[22:])
        self.assertEqual(s.snapshot()['latest']['confirmed_at'], 22)
        self.assertEqual(s.snapshot()['rises'], 1)
        values[4] = 79.9
        alt = Sustained(2)
        alt.extend(times, np.arange(35), values)
        self.assertEqual(alt.snapshot()['drops'], 0)
