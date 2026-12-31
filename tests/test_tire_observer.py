import unittest

import numpy as np

from tire_observer import demo, study


class ObserverTests(unittest.TestCase):
    def test_prefix_information_and_weak_gas_signal(self):
        data,truth = demo()
        windows = study(data)['evaluation'][0]['windows']
        previous = np.eye(6)*225
        for w in windows:
            cov = np.array(w['covariance_k2'])
            self.assertGreater(np.linalg.eigvalsh(cov).min(),0)
            self.assertGreater(np.linalg.eigvalsh(previous-cov).min(),-1e-8)
            previous = cov
            self.assertTrue(np.all(np.array(w['predictive_sd_k'])>=.15))
            self.assertEqual(w['forecast_time_s'],windows[0]['forecast_time_s'])
        last = windows[-1]
        np.testing.assert_allclose(last['hidden_initial_k'][:4],truth[:4],atol=.4)
        self.assertGreater(last['hidden_sd_k'][4],14.)
        self.assertLess(max(last['forecast_rmse_k']),.25)
        self.assertGreater(min(windows[0]['forecast_rmse_k']),1.)

    def test_suffix_cannot_influence_state_or_forecast(self):
        data,_ = demo()
        a = study(data)
        data['evaluation'][0]['skin_k'][-1][0]+=50
        b = study(data)
        self.assertEqual(a['calibration'],b['calibration'])
        for x,y in zip(a['evaluation'][0]['windows'],b['evaluation'][0]['windows']):
            for k in ('hidden_initial_k','covariance_k2','forecast_skin_k','predictive_sd_k'):
                self.assertEqual(x[k],y[k])
            self.assertNotEqual(x['forecast_rmse_k'],y['forecast_rmse_k'])

    def test_invalid_captures_and_leakage(self):
        data,_ = demo()
        for change in [dict(cutoffs_s=[1,1]),dict(cutoffs_s=[.1]),dict(sensor_sd_k=0),
                       dict(forecast_s=300),dict(forecast_s=2000)]:
            with self.assertRaises(ValueError):
                study(dict(data,**change))
        for change in [dict(initial_k=[320]*9),dict(group='free'),dict(unpowered=False),
                       dict(hidden_sd_k=[0]*6),dict(hidden_mean_k=[np.nan]*6)]:
            with self.assertRaises(ValueError):
                study(dict(data,evaluation=[dict(data['evaluation'][0],**change)]))
