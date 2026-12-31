import unittest

import numpy as np

from brake_observer import trajectory
from thermal_drift import ramp,scenarios,marginal
from tire_pressure import demo


class DriftTests(unittest.TestCase):
    def setUp(self):
        data,known = demo()
        self.net,self.run = data['network'],data['evaluation'][0]
        self.x = np.r_[self.run['initial_skin_k'],known['hidden_initial_k']]

    def test_constant_link_is_exact_and_ramp_converges(self):
        run = dict(self.run,time_s=[1,15,120,299,300,301,450,800])
        x = np.r_[self.x,360.]
        def solve(end,n):
            return ramp(self.net,run,x,3.,end,n)
        np.testing.assert_allclose(solve(3.,20),trajectory(self.net,run,[1.2,.85,1.4],x),atol=1e-8,rtol=0)
        ref = solve(3.3,160)
        self.assertLess(np.max(abs(solve(3.3,20)-ref)),np.max(abs(solve(3.3,5)-ref)))

    def test_only_rim_observation_drifts(self):
        noise = np.zeros((3,2,len(self.run['time_s']),6))
        _,rows = scenarios(self.net,self.run,self.x,(.8,.9,.9,.993),noise)
        delta = rows['drift'][0]-rows['stable'][0]
        np.testing.assert_array_equal(delta[:,:,[0,1,2,3,5]],0.)
        self.assertAlmostEqual(delta[0,-1,4],1.5)
        self.assertEqual(rows['step'][1],rows['ramp'][1])
        self.assertEqual(rows['capacity'][1],rows['stable'][1])

    def test_marginalization_keeps_unsupported_models_out(self):
        ll = np.array([[0.,-np.inf],[np.log(3.),-np.inf]])
        score,p = marginal(ll,np.array([[[2.],[6.]],[[4.],[8.]]]))
        self.assertAlmostEqual(score[0],np.log(2))
        self.assertEqual(score[1],-np.inf)
        np.testing.assert_allclose(p[:,0],[3.5,0.])
