import unittest

import numpy as np

from brush_trajectory27 import evaluate_frozen, freeze, lag, motion, TAU_S, work
from wheel_work import Context


class TrajectoryTests(unittest.TestCase):
    def test_frozen_per_law_and_training_winner(self):
        tables = np.array([[0., 3.], [1., 4.]])[:, :, None, None] * np.ones((2, 2, 3, 2))
        readings = np.array([1., 3.])[:, None, None] * np.ones((2, 3, 2))
        ix, best = freeze(tables, readings)
        np.testing.assert_array_equal(ix, [[0, 1], [0, 1]])
        np.testing.assert_array_equal(best, [1, 0])
        with self.assertRaises(ValueError):
            freeze(tables, readings[:, :2])

    def test_invalid_saved_model_ids(self):
        for best in ([-1], [4], [1.5], []):
            with self.assertRaises(ValueError):
                evaluate_frozen(None, (), [[0]]*4, best)

    def test_linear_ramp_and_malformed_clock(self):
        t = np.array([0., .02, .13, .5])
        force = np.column_stack((t, -t))
        expected = t - TAU_S*(1-np.exp(-t/TAU_S))
        np.testing.assert_allclose(lag(t, force), np.column_stack((expected, -expected)), atol=1e-12)
        with self.assertRaises(ValueError):
            lag(t[::-1], force)

    def test_work_matches_independent_force_path_integral(self):
        ctx = Context('test', 'run', 'A', 'new', 'LF', 'v27', 'fixture', 'synthetic')
        for label in ('braking', 'turn_in'):
            t, vx, path = motion(label)
            force = np.column_stack((-100*t, -50*t))
            power = vx * (path[:, 0]*force[:, 0] - np.tan(np.radians(path[:, 1]))*force[:, 1])
            expected = np.diff(t) @ ((power[1:]+power[:-1])/2)
            self.assertAlmostEqual(work(ctx, t, vx, path, force, 4000), expected, places=9)
