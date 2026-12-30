"""Session identity, anti-leakage and equal group weighting."""
import copy
import unittest

from thermal_state import RULE
from thermal_validation import pair_check, validate


def wheel(value, laps=3):
    state = dict(laps=laps, reference_laps=laps, pairs=laps, change_c=[10, value, -30])
    windows = dict(state_rule=RULE.copy(), seconds=[1,2,3], lookback=5, drops={'c':dict(state=state)}, rises={})
    return dict(sample=0, sustained=dict(windows=windows))


def record(sha, session, value, time):
    corner = dict(id='c', kind='corner', label='Turn', ranges=[[1.,3.]])
    def snap(t, v):
        return dict(sample_start=t, wheel_history=dict(RF=wheel(v)))
    ctx = dict(corners=dict(status='validated', revision='rev1', segments=[corner]),
               laps={'1':snap(20, 999.),'2':snap(40, value)})
    return dict(recording_sha256=sha, session_group=session, recorded_at=time,
                car_id=1, track_id=2, configuration='road', build='v', context=ctx)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.dev = dict(records=[record('a','s1',2,1),record('b','s1',4,2),
                                 record('c','s2',7,3),record('d',None,1000,4)])

    def test_equal_sessions_and_latest_snapshot_only(self):
        r = validate(self.dev)
        self.assertEqual(r['unknown_excluded'], 1)
        self.assertEqual(r['sessions'], 2)
        self.assertEqual(r['scores'][0]['mae_c'], 4.)
        self.assertEqual(r['scores'][0]['zero_mae_c'], 7.)
        self.assertEqual(r['frozen']['cells'][0]['change_c'], 5.)
        future = dict(records=[record('e','s3',6,5),record('f','s3',8,6)])
        out = validate(future,r['frozen'])
        self.assertEqual(out['scores'][0]['mae_c'],2.)
        self.assertEqual(len(out['scores']),1)
        self.assertNotIn('frozen',out)

    def test_isolation_and_protocol(self):
        f = validate(self.dev)['frozen']
        for sha, group in [('a','new'),('d','new'),('new','s1'),('new',None)]:
            with self.assertRaises(ValueError):
                validate(dict(records=[record(sha,group,5,10)]),f)
        with self.assertRaises(ValueError):
            validate(dict(records=self.dev['records']*2))
        wrong = copy.deepcopy(f)
        wrong['protocol']['min_laps'] = 1
        with self.assertRaises(ValueError):
            validate(dict(records=[record('z','s3',3,5)]),wrong)

    def test_no_cross_build_or_sparse_comparison(self):
        self.dev['records'][2]['build'] = 'different'
        report = validate(self.dev)
        self.assertEqual(report['status'],'insufficient_overlap')
        self.assertIsNone(report['scores'][0]['mae_c'])
        before, after = dict(RF=wheel(1)),dict(RF=wheel(-2))
        for k in ['same','unknown','incompatible']:
            self.assertFalse(pair_check(before,after,k)['rows'])
        self.assertFalse(pair_check(before,dict(RF=wheel(2,2)),'different')['rows'])
        self.assertEqual(pair_check(before,after,'different')['rows'][0]['error_c'],-3)
