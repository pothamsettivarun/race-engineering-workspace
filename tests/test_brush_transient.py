"""Brush V4 dynamics, branch selection, interval semantics and study isolation."""
from dataclasses import replace
import json
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np

from brush_load import Anchor
from brush_tire import Brush, Tail, forces
from brush_transient import Relaxation, State, replay
from test_brush_load import archive
from transient_study import fit, read_trace, study


class TransientTests(unittest.TestCase):
    tail = Tail(.08, .3, .12, 4)
    minus = Anchor(4000, -1, Brush(4000., 3600., 95000., 81000.), tail, tail)
    plus = replace(minus, direction=1, brush=replace(minus.brush, stiffness_x_n=135000.))
    lengths = Relaxation(.4, .6)

    def run_trace(self, dt, speed, slip, angle, **kwargs):
        return replay(self.minus, self.plus, self.lengths, dt, speed, slip, angle, **kwargs)

    def test_two_independent_distances_speed_and_subdivision(self):
        k, a = -.04, 5.
        trace, state = self.run_trace([.02, .01], [20]*2, [k]*2, [a]*2)
        self.assertAlmostEqual(trace['effective_kappa'][0]/k, 1-math.exp(-1))
        self.assertAlmostEqual(state.tangent/math.tan(math.radians(a)), 1-math.exp(-1))
        for n, v in [(1, 10), (50, 30), (500, 90)]:
            other, end = self.run_trace([.6/v/n]*n, [v]*n, [k]*n, [a]*n)
            np.testing.assert_allclose(other['force_n'][-1], trace['force_n'][-1], atol=1e-8)
            self.assertAlmostEqual(end.kappa, state.kappa)
            self.assertAlmostEqual(end.tangent, state.tangent)
        # Lateral demand builds more slowly. This combined step overshoots Fx
        # while longitudinal slip itself rises monotonically.
        self.assertGreater(abs(trace['force_n'][0, 0]), abs(trace['steady_force_n'][0, 0]))
        self.assertLess(abs(trace['force_n'][0, 1]), abs(trace['steady_force_n'][0, 1]))
        pure, _ = self.run_trace([.02], [20], [k], [0])
        self.assertGreater(abs(pure['force_n'][0, 0]), 0.)
        self.assertLess(abs(pure['force_n'][0, 0]), abs(pure['steady_force_n'][0, 0]))
        u, w = k*(1-math.exp(-1)), math.tan(math.radians(a))*(1-math.exp(-.4/.6))
        exact = forces(self.minus.brush, [u], [math.degrees(math.atan(w))],
                       slip_direction=True, tails=(self.tail, self.tail))
        np.testing.assert_allclose(trace['force_n'][0], exact['force_n'][0], atol=1e-9)

    def test_reversal_and_release_use_effective_sign_and_survive_chunking(self):
        dt = [1., .005, .05, .03, 2.]
        k, a = [-.04, .04, .04, 0., 0.], [4., -4., -4., 0., 0.]
        trace, final = self.run_trace(dt, [20]*5, k, a)
        self.assertLess(trace['force_n'][1, 0], 0.)
        self.assertGreater(trace['steady_force_n'][1, 0], 0.)
        self.assertGreater(trace['force_n'][2, 0], 0.)
        self.assertGreater(trace['force_n'][3, 0], 0.)
        np.testing.assert_allclose(trace['force_n'][-1], 0., atol=1e-10)
        self.assertAlmostEqual(final.kappa, 0.)
        old, first = self.run_trace(dt[:2], [20]*2, k[:2], a[:2])
        tail, end = self.run_trace(dt[2:], [20]*3, k[2:], a[2:], initial=first)
        for key in ['effective_angle_deg','force_n','sliding_length_fraction','mz_per_length_n']:
            np.testing.assert_array_equal(trace[key], np.concatenate((old[key], tail[key])))
        self.assertEqual(end, final)
        expected = forces(self.minus.brush, [first.kappa], [math.degrees(math.atan(first.tangent))],
                          slip_direction=True, tails=(self.tail, self.tail))
        np.testing.assert_allclose(expected['force_n'][0], old['force_n'][-1])

    def test_mixed_commands_against_direct_convolution(self):
        rng = np.random.default_rng(87)
        dt, v = rng.uniform(.001, .025, (2, 80))
        v *= 1800
        k, a = rng.uniform(-.12, .12, 80), rng.uniform(-8, 8, 80)
        trace, _ = self.run_trace(dt, v, k, a)
        edges = np.r_[0., np.cumsum(dt*v)]
        for commands, length, actual in [(k, .4, trace['effective_kappa']),
                (np.tan(np.deg2rad(a)), .6, np.tan(np.deg2rad(trace['effective_angle_deg'])))]:
            for i in range(1, len(edges)):
                weights = np.diff(np.exp((edges[:i+1]-edges[i])/length))
                self.assertAlmostEqual(actual[i-1], weights @ commands[:i], places=12)
        self.assertTrue((trace['sliding_length_fraction'] <= 1).all())

    def test_invalid_intervals_branches_and_no_extrapolation(self):
        for dt,v,k,a in [(0,20,0,0), (.1,0,0,0), (.1,-20,0,0), (.1,20,-1,0),
                         (.00001,20,.35,0), (.1,20,0,90), (.1,20,np.nan,0)]:
            with self.assertRaises(ValueError):
                self.run_trace([dt], [v], [k], [a])
        for length in [0., -1., np.inf, np.nan]:
            with self.assertRaises(ValueError):
                Relaxation(.3, length)
        with self.assertRaises(ValueError):
            self.run_trace([.1], [10], [0], [0], initial=State(.4, 0))
        with self.assertRaises(ValueError):
            replay(self.minus, replace(self.plus, load_n=2100), self.lengths, [.1], [10], [0], [0])
        with self.assertRaises(ValueError):
            fit(archive(), 4400, 1)

    def test_input_contract_and_force_holdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'commands.csv'
            header = 'dt_s,speed_mps,kappa,angle_deg,fx_n,fy_n\n'
            for bad in ['', '1,1,1', '1,1,1,1,nan,1']:
                path.write_text(header+bad)
                with self.assertRaises(ValueError):
                    read_trace(path)
            path.write_text(header+'.01,10,.02,1,42,-10\n.02,20,-.01,0,-20,0\n')
            inputs = read_trace(path)
        results = []
        for load in [2000, 2500]:
            a = study(archive(), inputs, load, self.lengths, 1)
            b = study(archive(), dict(inputs, fx_n=inputs['fx_n']+9000), load, self.lengths, 1)
            self.assertEqual(a['trace'], b['trace'])
            self.assertNotEqual(a['scores'], b['scores'])
            self.assertEqual(len(a['pure_runs']), 3 if load == 2000 else 6)
            results.append(a)
        json.dumps(results, allow_nan=False)
