import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from circuit_reference import (boundary_margin, build_reference, crossing_trace, geometry,
                               grid_reference, local_xyz)
from test_workspace import make_log
from recordings import digest
from calibration import inventory


def circle(radius=100, n=1000):
    theta = np.arange(n) * (2*np.pi/n)
    return np.column_stack((radius*np.cos(theta), radius*np.sin(theta), np.zeros(n)))


def trace(radius, key, group=None):
    xyz = circle(radius)
    p = np.linspace(0, 1, len(xyz)+1)
    return p, np.vstack((xyz, xyz[0])), 60*p, {'session_group': group, 'recording': key}


class CircuitReferenceTests(unittest.TestCase):
    def test_curvature_distance_and_rotating_timing_line(self):
        xyz = circle()
        profile = geometry(xyz, 7)
        self.assertAlmostEqual(profile['length_m'], 200*np.pi, places=2)
        np.testing.assert_allclose(profile['curvature_per_m'], .01, atol=1e-10)
        np.testing.assert_allclose(geometry(xyz[::-1], 7)['curvature_per_m'], -.01, atol=1e-10)
        speed = 35 + 5*np.sin(np.arange(len(xyz))*.02)
        def integrate(points, velocities):
            g = geometry(points)
            return np.sum(np.diff(np.r_[g['distance_m'], g['length_m']]) * 2 /
                          (velocities + np.roll(velocities, -1)))
        self.assertAlmostEqual(integrate(xyz, speed), integrate(np.roll(xyz, 219, axis=0), np.roll(speed, 219)), 10)

    def test_straight_and_grade(self):
        xyz = local_xyz(np.zeros(15), np.arange(15)*.00001, np.arange(15)*.1, (0., 0., 0.))
        self.assertAlmostEqual(xyz[1, 0], 1.113195, places=5)
        result = geometry(xyz)
        np.testing.assert_allclose(result['curvature_per_m'][1:-1], 0.)
        np.testing.assert_allclose(result['grade'][1:-1], .1/1.113195, rtol=1e-6)
        with self.assertRaises(ValueError):
            geometry(np.zeros((5, 3)))

    def test_crossing_interpolation_and_rejection(self):
        p = np.arange(252, dtype=float)*.004 - .002
        raw = {'LapDistPct': p % 1, 'SessionTime': np.arange(len(p))*.1, 'Lat': 39+p*.01,
               'Lon': np.full(len(p), -86.), 'Alt': 300+p}
        lap = {'sample_start': 1, 'sample_stop': len(p)-1}
        fraction, gps, time = crossing_trace(raw, lap, 10)
        np.testing.assert_allclose(fraction[[0,-1]], [0,1])
        np.testing.assert_allclose(gps[[0,-1], 2], [300,301])
        self.assertAlmostEqual(time[-1], 25)
        for key, value in [('Lon', np.nan), ('SessionTime', 1), ('LapDistPct', .9)]:
            modified = {k: v.copy() for k, v in raw.items()}
            modified[key][42] = value
            with self.assertRaises(ValueError):
                crossing_trace(modified, lap, 10)
        with self.assertRaises(ValueError):
            crossing_trace(raw, dict(lap, sample_start=0), 10)

    def test_repeated_clock_requires_distance_and_tick_evidence(self):
        p = np.arange(252, dtype=float)*.004 - .002
        raw = {'LapDistPct': p % 1, 'SessionTime': np.arange(len(p))*.1,
               'Lat': 39+p*.01, 'Lon': np.full(len(p), -86.), 'Alt': 300+p}
        lap = {'sample_start': 1, 'sample_stop': len(p)-1}
        raw['SessionTime'][10] = raw['SessionTime'][9]
        with self.assertRaisesRegex(ValueError, 'repeated'):
            crossing_trace(raw, lap, 10)
        raw['SessionTick'] = np.arange(len(p))
        fraction, _, elapsed = crossing_trace(raw, lap, 10)
        self.assertEqual(elapsed[10], elapsed[9])
        self.assertGreater(fraction[10], fraction[9])
        raw['SessionTick'][10] += 1
        with self.assertRaisesRegex(ValueError, 'repeated'):
            crossing_trace(raw, lap, 10)
        raw['SessionTick'][10] -= 1
        raw['SessionTime'][1] = raw['SessionTime'][0]
        with self.assertRaisesRegex(ValueError, 'repeated'):
            crossing_trace(raw, lap, 10)

    def test_grouped_median_signed_offsets_and_grid_sensitivity(self):
        traces = [trace(110, 'a', 'race'), trace(110, 'b', 'race'),
                  trace(100, 'c'), trace(90, 'd')]
        for spacing in (1, 2, 5):
            check, grid, lateral = grid_reference(traces, 628, spacing)
            self.assertLess(abs(check['length_m']-200*np.pi), .1)
            self.assertLess(check['before_join_m'], 1e-8)
            self.assertTrue(np.all(np.diff(grid['distance_m']) > 0))
            np.testing.assert_allclose(lateral[0], -10., atol=.001)
            np.testing.assert_allclose(lateral[3], 10., atol=.001)

    def test_interior_boundary_restriction_and_unknown_edges(self):
        result = boundary_margin([0, 10], [0, 0], [0, 3, 10], [-2]*3, [2, .7, 2], 1)
        self.assertFalse(result['feasible'])
        self.assertEqual(result['at_m'], 3)
        self.assertAlmostEqual(result['margin_m'], -.3)
        self.assertTrue(boundary_margin([0, 10], [0, 0], [0, 10], [-2]*2, [2]*2, 1)['feasible'])
        with self.assertRaises(ValueError):
            boundary_margin([0, 10], [0, 0], [0, 9], [-2]*2, [2]*2, 1)
        with self.assertRaises(ValueError):
            boundary_margin([0, 10], [0, 0], [0, 10], [-2]*2, [2, np.nan], 1)

    def test_originals_and_inventory_must_agree(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            temp = root/'original.ibt'
            make_log(temp)
            path = root/(digest(temp)+'.ibt')
            temp.rename(path)
            saved = inventory([path])
            with self.assertRaisesRegex(ValueError, 'GPS'):
                build_reference(saved, root)
            stale = json.loads(json.dumps(saved))
            stale['records'][0]['laps'][0]['sample_start'] += 1
            with self.assertRaisesRegex(ValueError, 'Regenerate'):
                build_reference(stale, root)
            make_log(path, arb=5)
            with self.assertRaisesRegex(ValueError, 'checksum'):
                build_reference(saved, root)
