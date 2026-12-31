import unittest

import numpy as np

from brake_observer import Observer
from thermal_multirun import FINE, GRID, captures, forecast, weights
from tire_pressure import demo


class MultirunTests(unittest.TestCase):
    def test_pooled_weights_and_no_support(self):
        logs = np.log([[[.8],[.2]],[[.6],[.4]]])
        np.testing.assert_allclose(weights(logs)[:,0],[6/7,1/7])
        np.testing.assert_allclose(weights(logs-10000),weights(logs))
        logs[0,0,0] = -np.inf
        np.testing.assert_array_equal(weights(logs)[:,0],[0.,1.])
        logs[1,1,0] = -np.inf
        with self.assertRaises(ValueError):
            weights(logs)
        self.assertTrue(set(GRID)<set(FINE))

    def test_training_weights_are_frozen_and_target_state_is_local(self):
        logs = np.zeros((5,2,1))
        p = np.array([[[1.,2.]],[[3.,4.]]])
        b = np.array([[300.],[320.]])
        def solve():
            return forecast(GRID[:2],logs,p,b)
        logs[4,0,0] = -100
        r = solve()
        np.testing.assert_allclose(r['frozen']['pressure_kpa'],[[2.,3.]])
        np.testing.assert_allclose(r['varied']['pressure_kpa'],[[3.,4.]])
        logs[:2,1,0] = -200
        r = solve()
        np.testing.assert_allclose(r['varied']['brake_k'],300.)
        np.testing.assert_allclose(r['repeat']['brake_k'],320.)
        logs[4,0,0] = -np.inf
        np.testing.assert_allclose(solve()['frozen']['brake_k'],320.)

    def test_shift_only_changes_target_and_future_inputs_rejected(self):
        data,known = demo()
        net,run = data['network'],data['evaluation'][0]
        start = np.r_[run['initial_skin_k'],known['hidden_initial_k']]
        noise = np.zeros((3,2,len(run['time_s']),6))
        args = (net,run,start,(.8,.9,1.1,.993),noise)
        matched,g = captures(*args)
        shifted,h = captures(*args,shift=True)
        self.assertAlmostEqual(g+h,6.)
        np.testing.assert_array_equal(matched[:4],shifted[:4])
        self.assertFalse(np.allclose(matched[4],shifted[4]))
        model = Observer(net,run,[1.2,.85,1.4],'both')
        with self.assertRaises(ValueError):
            model.admissible(matched[0])
        y = np.stack([model.center,model.center.copy()])
        y[1,:,5] = -1e5
        np.testing.assert_array_equal(model.admissible(y),[True,False])
        with self.assertRaises(ValueError):
            model.estimate(y)
