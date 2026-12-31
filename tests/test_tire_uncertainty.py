import unittest

import numpy as np

from tire_pressure import study as pressure
from tire_uncertainty import demo, moments, study


class UncertaintyTests(unittest.TestCase):
    def test_total_variance_and_invalid_weights(self):
        m = moments([.25,.75],[1.,5.],[2.,4.])
        self.assertEqual(m['mean'],4.)
        self.assertAlmostEqual(m['scenario_sd']**2,3.)
        self.assertAlmostEqual(m['conditional_sd']**2,13.)
        self.assertAlmostEqual(m['total_sd'],4.)
        for weights in [[.25,.5],[1,0],[np.nan,.5],[2,-1]]:
            with self.assertRaises(ValueError):
                moments(weights,[1,2],[1,1])

    def test_single_scenario_recovers_t4(self):
        data,_ = demo()
        data['scenarios'] = [dict(data['scenarios'][0],weight=1.)]
        for a,b in zip(study(data)['evaluation'][0]['windows'],pressure(data)['evaluation'][0]['windows']):
            np.testing.assert_allclose(a['initial_k']['mean'],b['hidden_initial_k'])
            np.testing.assert_allclose(a['forecast_sensor_kpa']['total_sd'],b['predictive_sd_kpa'])
            self.assertAlmostEqual(a['forecast_rmse_kpa'],b['forecast_rmse_kpa'])

    def test_joint_scenarios_recalibrate_and_holdout_is_blind(self):
        d,_ = demo()
        nominal,other = d['scenarios'][:2]
        other['multipliers']['volume_over_reference'] = .99
        d['scenarios'] = [dict(nominal,weight=.5),dict(other,weight=.5)]
        a = study(d)
        fixed = study(dict(d,capacity_scope='evaluation_only'))
        self.assertNotEqual(a['calibrations']['skin_low'],a['calibrations']['nominal'])
        self.assertEqual(fixed['calibrations']['skin_low'],fixed['calibrations']['nominal'])
        p = d['evaluation'][0]['pressure']['absolute_kpa']
        p[-1] += 80.
        b = study(d)
        x,y = [r['evaluation'][0]['windows'][-1] for r in (a,b)]
        self.assertEqual(x['forecast_sensor_kpa'],y['forecast_sensor_kpa'])
        self.assertEqual(x['initial_k'],y['initial_k'])
        self.assertGreater(x['initial_k']['scenario_sd'][4],.01)
        self.assertGreater(y['forecast_rmse_kpa'],x['forecast_rmse_kpa'])
        d['training'] = d['training'][:1]
        self.assertEqual(study(d)['status'],'unresolved')

    def test_gaps_and_invalid_inputs(self):
        d,_ = demo()
        row = d['evaluation'][0]
        row['pressure']['absolute_kpa'][:20] = [None]*20
        d['scenarios'] = [dict(d['scenarios'][0],weight=1.)]
        self.assertEqual(study(d)['evaluation'][0]['windows'][0]['status'],'no_pressure')
        d['scenarios'][0]['multipliers']['skin'] = 0.
        with self.assertRaises(ValueError):
            study(d)
