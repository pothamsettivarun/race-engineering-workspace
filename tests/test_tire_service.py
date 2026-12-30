"""External service evidence, chronology and setup-specific transfer."""
import json
from pathlib import Path
import tempfile
import unittest

from test_thermal_validation import record
from thermal_validation import validate
from tire_service import attach, ledger, setup_relation


SHA = 'a'*64


def entry(sample, tire, state, wheel='RF'):
    return dict(sample=sample, wheel=wheel, tire=tire, state=state, source='crew log 1',
                prior_use='test 2' if state == 'reused' else '')


def sheet(*entries, sha=SHA):
    return dict(version=1, recording_sha256=sha, entries=entries)


def context():
    def snap(origin, start, stops):
        return dict(wheel_history=dict(RF=dict(sample=origin)), sample_start=start, stop_indices=stops)
    return dict(service_stops=[
        dict(sample_start=10, sample_stop=15, wheels=dict(RF=dict(evidence='Likely change',sample=12))),
        dict(sample_start=20, sample_stop=24, wheels=dict(RF=dict(evidence='No reset')))],
        laps=dict(first=snap(0, 5, []), second=snap(12, 18, [0]), third=snap(12, 25, [0,1]),
                  gap=snap(26, 29, [])))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def save(self, *rows, sha=SHA):
        (self.root/(sha+'.json')).write_text(json.dumps(sheet(*rows, sha=sha)), encoding='utf8')

    def test_requires_documentation_and_no_future_history(self):
        c = context()
        attach(c, SHA, self.root)
        self.assertEqual(c['laps']['second']['documented_tires'], {})
        rows = [entry(0,'01','new'), entry(10,'02','reused')]
        self.save(*rows)
        attach(c, SHA, self.root)
        first, second, third, gap = c['laps'].values()
        self.assertEqual(len(first['service_records']),1)
        self.assertEqual(first['documented_tires']['RF']['tire'],'01')
        self.assertEqual(second['documented_tires']['RF']['prior_use'],'test 2')
        self.assertEqual(third['documented_tires'],{})
        self.save(*rows, entry(20,'02','retained'))
        attach(c, SHA, self.root)
        self.assertEqual(third['documented_tires']['RF']['state'],'reused')
        self.assertFalse(gap['documented_tires'])

    def test_conflicts_reject_entire_sheet(self):
        start = entry(0,'01','new')
        for sheet_data in [sheet(start, sha='b'*64),sheet(start,start),sheet(start,entry(0,'01','new','LF')),
                           sheet(entry(8,'03','new')),sheet(start,entry(10,'01','new')),
                           sheet(entry(20,'02','new')),sheet(start,entry(20,'01','retained')),
                           sheet(entry(10,'02','retained')),sheet(dict(entry(10,'02','reused'),prior_use='')),
                           sheet(dict(start, source='')),sheet(dict(start,wheel='FL'))]:
            with self.subTest(sheet=sheet_data), self.assertRaises(ValueError):
                ledger(context(),SHA,sheet_data)

    def test_setup_excludes_names_and_missing_values(self):
        a = dict(candidates={'spring':'11'}, load={'fuel':'70'})
        self.assertEqual(setup_relation(a,dict(a,load={}))['status'],'same')
        self.assertEqual(setup_relation(a,dict(candidates={'spring':'10'}))['differences'],[['spring','11','10']])
        for missing in [{},dict(candidates={'arb':2}),dict(candidates={'spring':''})]:
            self.assertEqual(setup_relation(a,missing)['status'],'incomplete')

    def test_separate_setup_and_service_protocols(self):
        b = 'b'*64
        x, y = record(SHA,'s1',1.,1),record(b,'s2',2.,2)
        report = dict(records=[x,y])
        for r in (x,y):
            r.update(setup_label='baseline',setup=dict(candidates={'wing':1}))
            r['context']['service_stops']=[]
            for lap in r['context']['laps'].values():
                lap['stop_indices']=[]
        frozen = validate(dict(records=[x]),match_setup=True)['frozen']
        with self.assertRaises(ValueError):
            validate(dict(records=[y]),frozen)
        self.assertEqual(validate(report, match_setup=True)['status'],'scored')
        y['setup']['candidates']['wing']=2
        self.assertEqual(validate(report)['status'],'scored')
        self.assertEqual(validate(report, match_setup=True)['status'],'insufficient_overlap')
        y['setup']['candidates']['wing']=1
        def strict():
            return validate(report, match_setup=True, service_dir=self.root)['status']
        self.assertEqual(strict(),'insufficient_overlap')
        self.save(entry(0,'01','new'))
        self.save(entry(0,'02','reused'),sha=b)
        self.assertEqual(strict(),'insufficient_overlap')
        self.save(entry(0,'02','new'),sha=b)
        self.assertEqual(strict(),'scored')
        self.assertNotIn('documented_tires',x['context']['laps']['1'])
