"""The offline scorer and library must enforce the same experiment design."""
import copy
import json
import unittest

from controlled_setup import build, checked_plan, score
from experiment import fingerprint
from test_controlled_setup import source


class CandidatePlanTests(unittest.TestCase):
    def setUp(self):
        a,b = source('a','dev',1,110),source('b','dev',2,100)
        b['recorded_at'] = '2026-10-02T12:00:00.125+00:00'
        self.frozen = build([a,b],b,a,'Wing')
        self.rows = [source('c','one',1,100),source('d','one',2,99),
                     source('e','two',2,105),source('f','two',1,103)]

    def test_fractional_timestamp_browser_roundtrip(self):
        browser = json.loads(json.dumps(self.frozen),
                             parse_float=lambda f:int(float(f)) if float(f).is_integer() else float(f))
        self.assertEqual(fingerprint(checked_plan(browser)),self.frozen['plan_id'])
        self.assertEqual(score(browser,self.rows),score(self.frozen,self.rows))
        browser['plan']['latest_history_s'] += .25
        with self.assertRaisesRegex(ValueError,'changed'):
            checked_plan(browser)

    def test_consistent_hash_does_not_make_invalid_design_acceptable(self):
        p = self.frozen['plan']
        for edit in [dict(orders=['AB']),dict(orders=['AB','AB']),dict(minimum=True),
                     dict(recordings=p['recordings']*2),dict(setting=''),dict(variant=p['baseline']),
                     dict(variant=dict(p['variant'],Toe='3')),dict(scope=p['scope'][:-1]+['0'*64]),
                     dict(latest_history_s=False),dict(sessions=[None]),dict(sessions=['dev','dev'])]:
            with self.subTest(edit=edit),self.assertRaisesRegex(ValueError,'schedule'):
                invalid = dict(copy.deepcopy(p),**edit)
                score(dict(plan=invalid,plan_id=fingerprint(invalid)),self.rows)
