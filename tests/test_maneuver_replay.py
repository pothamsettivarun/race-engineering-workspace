"""Analytic checks for longitudinal replay, data splits and open-loop scoring."""
import json
import math
import unittest

import numpy as np

from maneuver_replay import (RULES, check_split, crossing_distance, fit, predict, residual_groups,
                             score, straight_windows, summarize)


def car(**changes):
    model = dict(roll_m_s2=0., drag_per_m=0., brake_m_s2=10., power_w_kg=232.,
                 rpm_per_m_s={2: 100., 3: 80.})
    return {**model, **changes}


def signals(n=61):
    return dict(Speed=np.full(n, 30.), SessionTime=np.arange(n)/20,
                Throttle=np.ones(n), Brake=np.zeros(n), Gear=np.full(n, 2),
                RPM=np.full(n, 3000.), LatAccel=np.zeros(n))


def windows(data):
    lap = dict(id=4, number=11, sample_start=0, sample_stop=len(data['Speed']), fuel_start_l=25)
    return list(straight_windows(data, lap, 20))


class ManeuverTests(unittest.TestCase):
    def test_constant_force_neutral_and_shift(self):
        # p * ratio / knee = 4 m/s² in second, 3.2 m/s² in third.
        v, s = predict(json.loads(json.dumps(car())), 30, [0, 1, 2, 3], [2, 0, 3, 3], [1]*4, [0]*4)
        np.testing.assert_allclose(v, [30, 34, 34, 37.2])
        np.testing.assert_allclose(s, [0, 32, 66, 101.6])
        with self.assertRaisesRegex(ValueError, 'Uncalibrated'):
            predict(car(), 30, [0, 1], [6, 6], [1, 1], [0, 0])

    def test_braking_zero_speed_and_interpolated_distance(self):
        v, s = predict(car(), 15, [0, 1, 2, 3], [2]*4, [0]*4, [1]*4)
        np.testing.assert_allclose(v, [15, 5, 0, 0])
        np.testing.assert_allclose(s, [0, 10, 11.25, 11.25])
        self.assertEqual(crossing_distance(v, s, 10), 6.25)
        self.assertIsNone(crossing_distance(v, s, -1.))
        with self.assertRaises(ValueError):
            predict(car(), 15, [1, 1], [2, 2], [0, 0], [1, 1])

    def test_grade_resistance_and_traction_cap(self):
        v, _ = predict(car(roll_m_s2=.1, drag_per_m=.001), 20, [0, 1], [0, 0],
                       [0, 0], [0, 0], grade=.1)
        self.assertAlmostEqual(v[-1], 19.5-RULES['gravity_m_s2']*.1/math.hypot(1, .1))
        v, _ = predict(car(power_w_kg=2000), 20, [0, 1], [2, 2], [1, 1], [0, 0])
        self.assertEqual(v[-1], 20 + RULES['max_drive_m_s2'])

    def test_scoring_does_not_use_future_measurements_to_predict(self):
        raw = signals()
        window = windows(raw)[0]
        reference = score(raw, window, car(), [car(power_w_kg=116)])
        raw['Speed'][1:] += np.linspace(0, 9, 60)
        raw['RPM'][:] = 8500
        raw['LatAccel'][:] = 5
        changed = score(raw, window, car())
        for k in ('predicted_end_m_s', 'predicted_distance_m'):
            self.assertEqual(reference[k], changed[k])
        self.assertNotEqual(reference['end_speed_error_m_s'], changed['end_speed_error_m_s'])
        np.testing.assert_allclose(reference['sensitivity_end_m_s'], [36, 42])
        self.assertEqual(summarize([changed])['drive']['count'], 1)
        self.assertIn('20', residual_groups([changed])['lap_fuel_l_lower_20'])

    def test_split_at_lateral_or_clock_break(self):
        raw = signals()
        raw['LatAccel'][30] = 3.
        self.assertEqual([(w['start'], w['stop']) for w in windows(raw)], [(0,30), (31,61)])
        raw = signals()
        raw['SessionTime'][30] = raw['SessionTime'][29]
        self.assertEqual([(w['start'], w['stop']) for w in windows(raw)], [(0,30), (31,61)])
        raw['Brake'][:] = .5
        raw['dcABS'] = np.full(61, 3.)
        raw['BrakeABSactive'] = np.zeros(61)
        r = score(raw, windows(raw)[0], car())
        self.assertEqual(r['dcABS'], 3.)
        self.assertEqual(r['abs_active_fraction'], 0.)
        self.assertIsNone(r['drop_error_m'])

    def test_fit_on_separate_known_maneuvers(self):
        # Independently generate a power-limited series with known resistance.
        parts, selected = [], []
        for i, (v, pedal, pressure) in enumerate([(62,1,0), (72,1,0), (45,0,0),
                                                  (65,0,0), (42,0,.6), (55,0,.4)]):
            part = signals(31)
            part['Throttle'][:] = pedal
            part['Brake'][:] = pressure
            part['Speed'][0] = v
            for j in range(30):
                v += .05*(pedal*232/v - .12 - .0006*v*v - 10*pressure)
                part['Speed'][j+1] = v
            part['RPM'] = part['Speed']*100
            parts.append(part)
            w = windows(part)[0]
            selected.append({**w, 'start': i*31, 'stop': (i+1)*31})
        merged = {k: np.concatenate([a[k] for a in parts]) for k in parts[0]}
        model, candidates = fit(merged, selected)
        self.assertAlmostEqual(model['power_w_kg'], 232, places=4)
        self.assertAlmostEqual(model['brake_m_s2'], 10, places=4)
        self.assertAlmostEqual(model['drag_per_m'], .0006)
        self.assertAlmostEqual(model['roll_m_s2'], .12)
        json.dumps(candidates, allow_nan=False)
        with self.assertRaises(ValueError):
            fit(merged, selected[:2])

    def test_split_blocks_same_event_and_incompatible_inputs(self):
        a = dict(recording_sha256='a', session_group='event', car_id=1, track_id=2,
                 configuration='road', build='test')
        b = dict(a, recording_sha256='b')
        for other in (a, b, dict(b, session_group=None, car_id=2), dict(b, session_group=None, build='old')):
            with self.assertRaises(ValueError):
                check_split([a, other])
        self.assertEqual(check_split([a, dict(b, session_group=None)]), 'unknown')
        self.assertEqual(check_split([a, dict(b, session_group='other')]), 'separate known fit event')
