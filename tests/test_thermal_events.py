"""Sustained event evidence must be causal, ordered and continuous."""
import unittest

import numpy as np

from test_thermal_history import trace
from thermal_events import Sustained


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
