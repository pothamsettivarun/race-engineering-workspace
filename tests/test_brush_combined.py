from dataclasses import replace
import unittest

import numpy as np

from brush_combined import evaluate, study
from test_tire_bench import sweep
from tire_bench import evaluate as bench


def fixtures():
    k = np.array([0.,.005,.011,.02,.03,.04,.08])
    x = replace(sweep('LONG',1),slip=k,fx=4000*np.tanh(40*k),angle=k*0,fy=k*0)
    y = sweep('SIDE',2,0)
    return [x,y,replace(x,run=3,fx=x.fx*.9),replace(y,run=4),sweep('COMB',5)]


class CombinedTests(unittest.TestCase):
    def test_original_matches_bench_and_shared_support(self):
        x,y,u,v,t = fixtures()
        t = replace(t,slip=np.array([-.01,0.,.02,.04,.09]))
        r = evaluate(t,[(x,y),(u,v)])
        self.assertEqual(r['source_rows'],[1,2,3])
        self.assertEqual(r['low_rows'],[2])
        self.assertEqual((r['opposite'],r['outside']),(1,1))
        expected = bench(x,y,t,other=(u,v))['errors']['brush_v2']
        self.assertAlmostEqual(r['folds'][0]['scores']['original']['full']['vector_over_load'],
                               expected['vector_rmse_over_load'])

    def test_no_combined_force_leakage_or_duplicate_sweep_count(self):
        data = fixtures()
        before = study(data)
        data[-1] = replace(data[-1],fx=data[-1].fx+1000)
        after = study(data[::-1])
        for a,b in zip(before['rows'][0]['folds'],after['rows'][0]['folds']):
            for k in a['scores']:
                self.assertEqual(a['scores'][k]['stiffness_n'],b['scores'][k]['stiffness_n'])
                self.assertNotEqual(a['scores'][k]['full'],b['scores'][k]['full'])
        self.assertEqual(before['summary']['all']['low']['wide']['sweeps'],1)
        with self.assertRaises(ValueError):
            study(data+[data[-1]])

    def test_reject_unpaired_sources_and_empty_band(self):
        x,y,u,v,t = fixtures()
        for bad in [replace(t,slip=t.slip*2),replace(t,load_n=6000),replace(t,run=x.run),
                    replace(t,camber_deg=2),replace(t,fx=t.fx*np.nan)]:
            with self.assertRaises(ValueError):
                evaluate(bad,[(x,y),(u,v)])
