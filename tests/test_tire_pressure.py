import unittest

import numpy as np

from tire_pressure import demo, observe, pressure_factor, study
from tire_cooling import response


class PressureTests(unittest.TestCase):
    def test_no_late_information_and_sparse_support(self):
        data,truth = demo()
        first = study(data)
        row = first['evaluation'][0]
        w = row['windows'][-1]
        self.assertAlmostEqual(w['hidden_initial_k'][4],truth['hidden_initial_k'][4],delta=.6)
        self.assertLess(w['hidden_sd_k'][4],.4)
        self.assertGreater(row['probes']['first_after_30s']['hidden_sd_k'][4],14.)
        self.assertGreater(row['probes']['tread_capacity_x0.85']['forecast_rmse_kpa'],w['forecast_rmse_kpa'])
        run = data['evaluation'][0]
        run['pressure']['absolute_kpa'][-1]+=100
        run['skin_k'][-1][0]+=100
        again = study(data)['evaluation'][0]['windows'][-1]
        for k in ('hidden_initial_k','forecast_sensor_kpa','predictive_sd_kpa','bias_kpa'):
            self.assertEqual(w[k],again[k])
        self.assertGreater(again['forecast_rmse_kpa'],20)

    def test_agrees_with_independent_joint_linear_solve(self):
        data,_ = demo()
        net,r = data['network'],data['evaluation'][0]
        p = r['pressure']
        scales = [1.2,.85,1.4]
        cutoff = 30.
        use = np.array(r['time_s'])<=cutoff
        def standardized(x):
            t = response(net,dict(r,initial_k=r['initial_skin_k']+x[:6].tolist()),scales)[0]
            return np.r_[((t[use,:3]-np.array(r['skin_k'])[use])/.15).ravel(),
                         (.9*t[use,7]+x[6]-np.array(p['absolute_kpa'])[use])/.4]
        start = np.array([330.]*6+[0.])
        base = standardized(start)
        j = np.column_stack([standardized(start+d)-base for d in np.eye(7)])
        cov = np.linalg.inv(j.T@j+np.diag([1/225]*6+[1.]))
        expected = start-cov@j.T@base
        w = observe(net,r,scales,.15,cutoff,360.)
        np.testing.assert_allclose(w['hidden_initial_k']+[w['bias_kpa']],expected,atol=1e-7)
        np.testing.assert_allclose(w['hidden_sd_k']+[w['bias_sd_kpa']],np.sqrt(np.diag(cov)),atol=1e-7)

    def test_delayed_capture_keeps_unobserved_windows_explicit(self):
        data,_ = demo()
        r = data['evaluation'][0]
        r['pressure']['absolute_kpa'] = [v if t>=30 else None for t,v in zip(r['time_s'],r['pressure']['absolute_kpa'])]
        rows = study(data)['evaluation'][0]['windows']
        self.assertEqual([r['status'] for r in rows[:2]],['no_pressure']*2)
        self.assertGreater(rows[-1]['hidden_sd_k'][4],14.)

    def test_invalid_reference_and_gaps(self):
        data,_ = demo()
        run = data['evaluation'][0]
        p = run['pressure']
        for change in [dict(constant_volume=False),dict(sealed=False),dict(reference_gas_k=0),
                       dict(volume_over_reference=-1),dict(noise_sd_kpa=np.inf)]:
            with self.assertRaises(ValueError):
                pressure_factor(dict(run,pressure=dict(p,**change)))
        values = p['absolute_kpa']
        p['absolute_kpa'] = [values[0]]+[None]*(len(values)-2)+[values[-1]]
        self.assertEqual(observe(data['network'],run,[1]*3,.15,5,360)['pressure_samples'],1)
        for bad in [None,np.nan,0.]:
            p['absolute_kpa'][0] = bad
            with self.assertRaises(ValueError):
                observe(data['network'],run,[1]*3,.15,5,360)
