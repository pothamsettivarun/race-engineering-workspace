import unittest

import numpy as np

from brake_observer import Observer
from thermal_coupling import GRID, average, properties
from tire_pressure import demo, pressure_factor


class CouplingTests(unittest.TestCase):
    def setUp(self):
        data,_ = demo()
        self.net,self.run = data['network'],data['evaluation'][0]

    def test_evidence_against_direct_marginal_density(self):
        o = Observer(self.net,self.run,[1.2,.85,1.4],'both',cutoff=60.)
        y = o.center[None]+np.random.default_rng(9).normal(size=(3,*o.center.shape))*o.sigma
        state,p,logp = o.estimate(y,evidence=True)
        residual = ((y-o.center)/o.sigma).reshape(3,-1)
        cov = np.eye(residual.shape[1])+o.design@o.design.T
        direct = -.5*(np.linalg.slogdet(cov)[1]+(np.linalg.solve(cov,residual.T).T*residual).sum(axis=1))
        np.testing.assert_allclose(logp,direct,rtol=1e-8)
        np.testing.assert_array_equal(state,o.estimate(y)[0])
        with self.assertRaises(ValueError):
            o.estimate(np.concatenate([y,y],axis=1),evidence=True)

    def test_uniform_grid_reproduces_single_model(self):
        o = Observer(self.net,self.run,[1.2,.85,1.4],'both')
        y = o.center[None]
        p = average(dict.fromkeys(GRID,o),y)
        for name,row in p.items():
            np.testing.assert_allclose(row['pressure_kpa'],p['fixed']['pressure_kpa'])
            self.assertAlmostEqual(float(row['link_w_k'][0]),3.)
        self.assertAlmostEqual(float(p['joint']['effective_models'][0]),81.)
        with self.assertRaises(ValueError):
            average({GRID[0]:o},y)

    def test_changes_are_isolated(self):
        n,r,link = properties(self.net,self.run,(.75,.9,1.1,1.007))
        ratio = n['capacities_j_k']/np.array(self.net['capacities_j_k'])
        np.testing.assert_allclose(ratio,[.9]*3+[1.1]*3+[1.]*3)
        self.assertAlmostEqual(pressure_factor(r)/pressure_factor(self.run),1.007)
        self.assertEqual(link,2.25)
        with self.assertRaises(ValueError):
            properties(self.net,self.run,(0,1,1,1))
