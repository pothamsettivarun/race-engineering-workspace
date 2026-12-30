"""Independent thermal history checks across lap, pit and installation boundaries."""
import json
import unittest

import numpy as np

from tire_history import wheel_histories


def trace(values, *starts, pit=(), reset=None, times=None):
    v = np.array(values, float)
    n = len(v)
    odo = np.arange(n, dtype=float)
    if reset is not None:
        odo[reset:] -= odo[reset]
    flags = np.zeros(n)
    flags[list(pit)] = 1.
    data = dict(SessionTime=np.arange(n, dtype=float) if times is None else np.asarray(times, float),
                OnPitRoad=flags, SessionNum=np.zeros(n),
                LFtempL=v-2, LFtempM=v, LFtempR=v+2)
    return wheel_histories(data, {'LF': odo}, starts, [], 1)


class ThermalHistoryTests(unittest.TestCase):
    def test_largest_ordered_drop_and_reheat_across_selected_laps(self):
        values = [60, 75, 70, 91, 67, 72, 74, 93, 84, 1000]
        rows = trace(values, 3, 4, 5, 7, 9)
        left = rows[5]['LF']['thermal']
        self.assertEqual((left['drop_c'], left['drop_start'], left['drop_end']), (24, 3, 4))
        self.assertIsNone(left['reheat_c'])
        self.assertEqual(rows[7]['LF']['thermal']['reheat_c'], 7)
        last = rows[9]['LF']['thermal']
        self.assertEqual((last['peak_c'], last['peak_sample'], last['peak_age_s']), (93, 7, 2))
        self.assertEqual((last['reheat_c'], last['reheat_sample']), (26, 7))
        self.assertEqual(last, trace(values, 9)[9]['LF']['thermal'])
        self.assertEqual(rows[9], trace(values[:-1]+[-999], 9)[9])
        json.dumps(rows, allow_nan=False)

    def test_irregular_clock_and_pit_observations_do_not_bridge_the_integral(self):
        values = [10, 20, 40, 900, -999, 25, 35, 90]
        histories = trace(values, 2, 4, 6, 7, pit=(3, 4), times=[0, .5, 2., 3., 4., 5., 7., 8.])
        row = histories[7]['LF']['thermal']
        self.assertEqual(row['observed_s'], 4.)
        self.assertAlmostEqual(row['mean_c'], (15*.5+30*1.5+30*2)/4)
        self.assertEqual((row['peak_c'], row['peak_age_s']), (40, 6))
        self.assertEqual((row['drop_c'], row['reheat_c']), (15, 10))

    def test_invalid_missing_and_constant_samples_withhold_metrics_until_reset(self):
        rows = trace([40, 50, np.nan, 60, 60, 60, 62, 64, 66], 1, 2, 4, 6, 8, reset=4)
        for i in (1, 4, 6):
            self.assertNotIn('thermal', rows[i]['LF'])
        self.assertEqual(rows[2]['LF']['thermal']['peak_c'], 50.)
        new = rows[8]['LF']['thermal']
        self.assertEqual((new['peak_c'], new['drop_c']), (64., 0.))
        self.assertIsNone(new['reheat_c'])
        self.assertIsNone(new['drop_start'])
        self.assertEqual(new['observed_s'], 3.)

    def test_random_prefixes_match_exhaustive_ordered_pairs(self):
        rng = np.random.default_rng(7)
        values = rng.integers(50, 100, size=90)
        starts = list(range(6, 90, 5))
        rows = trace(values, *starts)
        for n in starts:
            row = rows[n]['LF']['thermal']
            best = max(int(values[i]-values[j]) for j in range(n) for i in range(j+1))
            self.assertEqual(row['drop_c'], best)
            self.assertEqual(row['peak_sample'], np.argmax(values[:n]))
            if best:
                low = row['drop_end']
                self.assertEqual(values[row['drop_start']]-values[low], best)
                if low+1 < n:
                    self.assertEqual(row['reheat_c'], max(values[low+1:n])-values[low])
