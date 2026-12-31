import unittest

import numpy as np

from brake_observer import Observer, experiment, signals, trajectory
from thermal_mismatch import truth
from tire_pressure import demo, observe, pressure_factor


class BrakeObserverTests(unittest.TestCase):
    def setUp(self):
        data,known = demo()
        self.net,self.run = data['network'],data['evaluation'][0]
        self.x = np.r_[self.run['initial_skin_k'],known['hidden_initial_k']]
        self.scales = [1.2,.85,1.4]
        self.use = np.asarray(self.run['time_s'])<=300.

    def test_nine_matches_sequential_pressure_update(self):
        run = self.run
        o = Observer(self.net,run,self.scales,'nine')
        expected = observe(self.net,run,self.scales,.15,300,360)
        y = np.column_stack([run['skin_k'],run['pressure']['absolute_kpa']])
        x,p = o.estimate(y[None,self.use])
        np.testing.assert_allclose(x[0],np.r_[expected['hidden_initial_k'],expected['bias_kpa']],atol=1e-6)
        np.testing.assert_allclose(o.sd[:-1],expected['hidden_sd_k'],atol=1e-6)
        np.testing.assert_allclose(p['unchanged'][0],expected['forecast_sensor_kpa'],atol=1e-6)

    def test_forecast_split_and_sensors(self):
        hot = np.r_[self.x,self.x[8]+100]
        y = trajectory(self.net,self.run,self.scales,hot,air_change=True)
        reference,_ = truth(self.net,dict(self.run,initial_k=self.x),self.scales,case='combined')
        np.testing.assert_allclose(y,reference)
        full = signals(y,pressure_factor(self.run),.6)[None]
        o = Observer(self.net,self.run,self.scales,'both')
        samples = full[:,self.use]
        state,p = o.estimate(samples)
        self.assertAlmostEqual(state[0,6],hot[9],delta=.1)
        self.assertGreater(np.max(p['scheduled']-p['unchanged']),.5)
        for bad in (full,samples[:,:,:5],samples[:,:-1],samples*np.nan):
            with self.assertRaises(ValueError):
                o.estimate(bad)
        blind = Observer(self.net,self.run,self.scales,'latent')
        np.testing.assert_array_equal(blind.estimate(samples)[0],blind.estimate(samples[:,:,:4])[0])

    def test_controls_and_mismatch(self):
        result = experiment(repeats=8)['results']
        n,v = [result[k]['errors'] for k in ('nominal','varied')]
        self.assertNotIn('brake',n['absent'])
        self.assertLess(n['hot']['latent']['pressure_kpa']['rmse'],n['hot']['nine']['pressure_kpa']['rmse'])
        self.assertLess(v['hot']['rim']['brake_k']['rmse'],v['hot']['latent']['brake_k']['rmse'])
        self.assertEqual(result['varied']['captures_per_case'],128)
