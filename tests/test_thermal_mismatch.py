import unittest

import numpy as np

from thermal_dependencies import TARGETS, trial
from thermal_mismatch import AIR, CAPACITY, CASES, LINK, SWITCH, experiment, paired, summarize, truth
from thermal_mismatch_summary import pool
from thermal_robustness import GRID
from tire_cooling import response
from tire_uncertainty import demo


class MismatchTests(unittest.TestCase):
    def setUp(self):
        data,real = demo()
        self.net = data['network']
        r = data['evaluation'][0]
        self.run = dict(r,initial_k=r['initial_skin_k']+real['hidden_initial_k'],
                        time_s=[0.,100.,300.,500.,1000.])
        self.scales = [1.2,.85,1.4]

    def test_reservoir_equilibrium_and_initial_state(self):
        r = dict(self.run,initial_k=[300.]*9,air_k=300.,road_k=300.)
        y,tau = response(self.net,r,self.scales,reservoir=(3000.,300.,3.,6.))
        np.testing.assert_allclose(y,300.)
        self.assertTrue((tau>0).all())
        hot,_ = truth(self.net,r,self.scales,case='hot')
        np.testing.assert_allclose(hot[0],r['initial_k']+[400.])
        self.assertGreater(hot[1,8],hot[1,7])
        self.assertGreater(hot[1,7],300.)
        for invalid in ((0,320,1,0),(10,320,-1,1),(10,320,1,np.nan)):
            with self.assertRaises(ValueError):
                response(self.net,r,self.scales,reservoir=invalid)

    def test_heat_balance_at_start(self):
        r = dict(self.run,initial_k=[300.]*9,air_k=300.,road_k=300.,time_s=[0.,.0001])
        hot,_ = truth(self.net,r,self.scales,case='hot')
        rate = (hot[1]-hot[0])/.0001
        powers = np.r_[self.net['capacities_j_k'],CAPACITY]*rate
        self.assertAlmostEqual(powers[8],LINK*100,delta=.01)
        self.assertAlmostEqual(powers[9],-(LINK+AIR)*100,delta=.01)
        self.assertAlmostEqual(powers.sum(),-AIR*100,delta=.01)

    def test_continuous_switch_between_samples(self):
        for before,after in [('control','air'),('hot','combined')]:
            def solve(case,t):
                return truth(self.net,dict(self.run,time_s=t),self.scales,case=case)[0]
            times = self.run['time_s']
            x,y = solve(before,times),solve(after,times)
            np.testing.assert_allclose(y[:3],x[:3],atol=1e-10)
            np.testing.assert_allclose(y[3:],solve(after,times[3:]),atol=1e-10)
            np.testing.assert_allclose(y[:2],solve(after,times[:2]))
            self.assertGreater(y[-1,7],x[-1,7])

    def test_paired_control_and_hidden_future(self):
        params = (22,.8,-.8)
        control = trial(params)
        group = paired(params)
        self.assertEqual(set(group),set(CASES))
        for mode in ('dependent','independent'):
            for key in TARGETS:
                self.assertEqual(control[mode][key],group['control'][mode][key])
            for left,right in [('control','air'),('hot','combined')]:
                a,b = group[left][mode],group[right][mode]
                for k in ('bias_kpa','gas_k'):
                    np.testing.assert_allclose(list(a[k].values()),list(b[k].values()),atol=1e-8)
                self.assertNotEqual(a['pressure_error_kpa'],b['pressure_error_kpa'])
        limits = {m:dict.fromkeys(TARGETS,3.) for m in ('dependent','independent')}
        result = summarize([group],dict(multipliers=limits))
        for row in result.values():
            for mode,metrics in row.items():
                d = metrics['diagnostics']
                self.assertEqual(metrics['pressure_trace_kpa']['covered'],
                                 result['control'][mode]['pressure_trace_kpa']['covered']-d['lost']+d['gained'])

    def test_pool_preserves_split_limits_and_rejects_duplicates(self):
        def report(seed,q):
            limits = {mode:dict.fromkeys(TARGETS,q) for mode in ('dependent','independent')}
            metrics = {k:dict(score=2.,mean_sd=.5) for k in TARGETS}
            metrics['pressure_error_kpa'] = [1.]*13
            batch = {c:dict(actual='control',dependent=metrics,independent=metrics) for c in CASES}
            return dict(seed=seed,t7_seed=seed+100,version='thermal-t8-1',synthetic=True,cases=CASES,
                        switch_s=SWITCH,reservoir=dict(capacity_j_k=CAPACITY,rim_w_k=LINK,air_w_k=AIR),
                        frozen=dict(multipliers=limits),evaluation=[dict(rho=p,pairs=[batch]) for p in GRID])
        first,second = report(9,1.),report(10,2.)
        pooled = pool([first,second])
        self.assertEqual(pooled['pairs'],18)
        self.assertEqual(pooled['results']['dependent']['hot']['pressure_trace_kpa'],
                         dict(covered=9,coverage=.5,mean_half_width=.75))
        for bad in ([first,first],[first,dict(second,t7_seed=109)],[dict(first,evaluation=[])],[]):
            with self.assertRaises(ValueError):
                pool(bad)

    def test_reject_invalid_calibration_before_generation(self):
        invalid = dict(version='thermal-t7-1',synthetic=True,calibration=[],frozen={})
        with self.assertRaisesRegex(ValueError,'calibration'):
            experiment(invalid,1,1,1)
