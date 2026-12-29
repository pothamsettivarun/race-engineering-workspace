"""Independent-gear wheel references must not bridge pressure, support, or phase gaps."""
import json
import unittest

import numpy as np

from rolling_study import REQUIRED, WHEELS, observations, reference, score


def drive(n=41):
    data = {k: np.zeros(n) for k in REQUIRED}
    data['SessionTime'] = np.arange(n)*.05
    data['Gear'][:] = 4
    data['Speed'][:] = 42.
    for w in WHEELS:
        data[w+'speed'][:] = 41.58
    return data, [dict(id=1, sample_start=0, sample_stop=n)]


def segment(lap, value, gear=4, band=40):
    return dict(lap_id=lap, gear=gear, band_m_s=band, deficit=dict.fromkeys(WHEELS, value))


class RollingTests(unittest.TestCase):
    def test_pressure_splits_and_reapplies_duration_on_all_wheels(self):
        for w in WHEELS:
            a, laps = drive()
            p = a[w+'brakeLinePress']
            p[:] = -1e-9
            p[20] = .01
            phase = observations(a, laps, 20)['coast']
            self.assertEqual((phase['candidates'], phase['pressure_affected']), (1, 1))
            self.assertEqual([(r['start'], r['stop']) for r in phase['windows']], [(0,20), (21,41)])
            self.assertEqual(phase['at_least_one_second'], 0)
            p[10] = np.nan
            p[30] = -1.
            self.assertFalse(observations(a, laps, 20)['coast']['windows'])

    def test_pressure_sensitivity_does_not_relax_primary_screen(self):
        a, laps = drive()
        a['LFbrakeLinePress'][10:31] = .05
        obs = observations(a, laps, 20)
        self.assertEqual([s['count'] for s in obs['coast_pressure_sensitivity']], [0,0,1,1])
        self.assertEqual(obs['coast_pressure_sensitivity'][-1]['duration_s'], 2.)
        self.assertFalse(obs['coast']['windows'])
        self.assertFalse(obs['coast']['segments'])

    def test_no_pooling_across_speed_breaks_or_pedal_phases(self):
        a, laps = drive(81)
        a['Throttle'][41:] = a['ThrottleRaw'][41:] = 1.
        a['Speed'][10:15] = 45.
        a['Speed'][26:41] = 45.
        obs = observations(a, laps, 20)
        bins = obs['coast']['segments']
        self.assertEqual([(s['band_m_s'], s['start'], s['stop']) for s in bins],
                         [(40, 0, 10), (40, 15, 26), (45, 26, 41)])
        self.assertAlmostEqual(bins[0]['deficit']['LF'], .01)
        self.assertEqual(obs['powered']['windows'][0]['start'], 41)
        self.assertEqual(obs['coast']['at_least_one_second'], 1)
        json.dumps(obs, allow_nan=False)

    def test_lap_weighting_support_and_unseen_cells(self):
        segments = [segment(1, .1)]*30 + [segment(2, .02), segment(3, .01), segment(4, .05, gear=5)]
        cells = reference(segments)
        self.assertEqual(cells[0]['laps'], 3)
        self.assertAlmostEqual(cells[0]['wheels']['RF']['median'], .02)
        self.assertAlmostEqual(cells[0]['wheels']['RF']['mad'], .01)
        self.assertEqual(cells[1]['wheels'], {})
        result = score([segment(10, .025), segment(11, .1, gear=5), segment(12, .02, band=45)], cells)
        self.assertEqual((result['supported'], result['unsupported']), (1,2))
        self.assertEqual({r['lap_id']: r['reason'] for r in result['lap_bands'] if 'reason' in r},
                         {11: 'insufficient laps', 12: 'unseen gear or speed band'})
        self.assertAlmostEqual(result['median_absolute_fraction']['RF']['residual'], .005)
        self.assertEqual(score(segments, [])['median_absolute_fraction'], {})

    def test_constant_offset_uses_fit_cells_only_and_identical_scoring_support(self):
        cells = reference([segment(i, .01, 4) for i in range(5)] +
                          [segment(i, .05, 5) for i in range(3)] + [segment(8, .8, 6)])
        result = score([segment(12, .012, 4), segment(13, .055, 5), segment(14, .9, 6)], cells)
        self.assertAlmostEqual(result['constant_reference']['LF'], .03)
        errors = result['median_absolute_fraction']['LF']
        self.assertAlmostEqual(errors['constant_residual'], .0215)
        self.assertAlmostEqual(errors['residual'], .0035)
        self.assertNotIn('constant_residual', result['lap_bands'][-1])
        json.dumps(result, allow_nan=False)

    def test_unsupported_coast_is_not_filled_with_powered_references(self):
        a, laps = drive(90)
        a['Throttle'][:] = a['ThrottleRaw'][:] = 1.
        laps = [dict(id=i, sample_start=i*30, sample_stop=i*30+30) for i in range(3)]
        fit = observations(a, laps, 20)
        self.assertTrue(reference(fit['powered']['segments'])[0]['wheels'])
        a['Throttle'][:] = a['ThrottleRaw'][:] = 0.
        evaluation = observations(a, laps, 20)
        result = score(evaluation['coast']['segments'], reference(fit['coast']['segments']))
        self.assertEqual((result['supported'], result['unsupported']), (0, 3))
