import unittest
import numpy as np

from tire_heat import advance, EDGES


class TireHeatTests(unittest.TestCase):
    def setUp(self):
        self.options = dict(capacities_j_k=np.arange(1,10)*100., conductance_w_k=np.ones(len(EDGES))*15,
                            road_k=310, air_k=290, road_w_k=[0]*3, air_w_k=[0]*9, slip_w=[0]*3,
                            tire_fraction=[.5]*3, flex_w=0, hub_w=0)

    def step(self, t, dt, **kw):
        return advance(t,dt,**{**self.options,**kw})

    def test_isolated_conservation_and_symmetry(self):
        steady = self.step([300]*9,10.)
        np.testing.assert_allclose(steady['temperatures_k'],300)
        out = self.step([340]+[300]*8,100.)
        self.assertLess(max(out['temperatures_k']),340)
        self.assertGreater(min(out['temperatures_k']),300)
        self.assertAlmostEqual(out['stored_j'],0.,places=7)
        self.assertGreater(out['fixed_volume_pressure_ratio'],1.)

    def test_partition_and_contact_exchange(self):
        out = self.step([300]*9,2.,slip_w=[100,200,0],tire_fraction=[.5,.75,0],flex_w=20,hub_w=-5,
                        road_w_k=[1]*3,air_w_k=[3]*3+[0]*6)
        self.assertAlmostEqual(out['exchange_j']['slip'],400)
        self.assertAlmostEqual(out['slip_to_road_j'],200)
        self.assertGreater(out['exchange_j']['road'],0)
        self.assertLess(out['exchange_j']['air'],0)
        self.assertAlmostEqual(out['balance_error_j'],0.,places=7)

    def test_single_node_convergence(self):
        def error(n):
            t = [300]*9
            for _ in range(n):
                t = self.step(t,10/n,conductance_w_k=[0]*len(EDGES),road_w_k=[10,0,0])['temperatures_k']
            return abs(t[0]-(310-10*np.exp(-1)))
        self.assertLess(error(20),error(10))

    def test_nonphysical_inputs(self):
        for kw in [dict(slip_w=[-1]*3),dict(air_w_k=[1]*9),dict(road_k=0),
                   dict(tire_fraction=[1.01]*3),dict(capacities_j_k=[0]*9),dict(flex_w=np.nan)]:
            with self.assertRaises(ValueError):
                self.step([300]*9,1.,**kw)
