import copy
import unittest

import numpy as np

from tire_cooling import demo, response, study
from tire_heat import advance


class CoolingTests(unittest.TestCase):
    def test_recovery_and_blind_score(self):
        data=demo()
        r=study(data)
        self.assertEqual(r['status'],'fitted')
        np.testing.assert_allclose(list(r['scales'].values()),[1.2,.85,1.4],rtol=.02)
        e=r['evaluation'][0]
        self.assertLess(max(e['rmse_k']),.22)
        self.assertTrue(all(x>0 for x in e['time_constants_s']))
        data['evaluation'][0]['skin_k'][0][0]+=100
        other=study(data)
        self.assertEqual(r['scales'],other['scales'])
        self.assertGreater(other['evaluation'][0]['rmse_k'][0],10)

    def test_exact_solution_agrees_with_refined_t1(self):
        d=demo()
        n,r=d['network'],d['training'][1]
        t=r['initial_k']
        for _ in range(200):
            t=advance(t,.005,**n,**{k:r[k] for k in ('air_k','road_k','air_w_k','road_w_k')},
                      slip_w=[0]*3,tire_fraction=[0]*3,flex_w=0,hub_w=0)['temperatures_k']
        exact,_=response(n,dict(r,time_s=[0.,1.]),[1]*3)
        np.testing.assert_allclose(exact[0],r['initial_k'])
        np.testing.assert_allclose(exact[1],t,atol=.002)

    def test_no_contact_or_leaked_data(self):
        d=demo()
        d['training']=d['training'][:1]
        self.assertEqual(study(d)['status'],'unresolved')
        d['evaluation']=[dict(copy.deepcopy(d['training'][0]),group='other')]
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            study(d)
        d=demo()
        d['evaluation'][0]['group']='free'
        with self.assertRaisesRegex(ValueError,'independent'):
            study(d)

    def test_boundaries(self):
        d=demo()
        for r in [dict(air_w_k=[0]*9,road_w_k=[0]*3),dict(time_s=[1,1]),dict(air_k=0),
                  dict(unpowered=False),dict(road_w_k=[-1]*3)]:
            with self.assertRaises(ValueError):
                study(dict(d,evaluation=[dict(d['evaluation'][0],**r)]))
