"""Native timing evidence, sample-preserving charts and versioned run copies."""
import copy
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import server
from analysis import analyze, eligible
from analysis_history import analysis_status
from evidence import Investigation
from lap_comparison import read_lap
from lap_quality import assess
from plot_stats import calculate
from recordings import digest, open_recording
from telemetry import IBT
from test_workspace import make_log
from trace_samples import extrema_indices


def timed_log(path, *, rate=2, jitter=-.000007, delay=2, edits=None):
    """Three 60 s laps and an out-segment. One narrow event misses a uniform cache."""
    make_log(path)
    log = IBT(path, False)
    source = path.read_bytes()
    fields = struct.unpack_from('<10i', source)
    yaml = source[fields[5]:fields[5]+fields[4]]
    table = bytearray(source[fields[7]:fields[7]+fields[6]*144])
    offsets = {key: h['offset'] for key, h in log.headers.items()}
    extras = [('LapCompleted', 2), ('LapLastLapTime', 4), ('SessionNum', 2),
              ('SessionFlags', 3), ('LFrideHeight', 4)]
    kinds = {key: h['type'] for key, h in log.headers.items()}
    for index, (key, kind) in enumerate(extras):
        descriptor = bytearray(144)
        kinds[key] = kind
        offsets[key] = log.row_size+4*index
        struct.pack_into('<iii', descriptor, 0, kind, offsets[key], 1)
        descriptor[16:16+len(key)] = key.encode()
        table.extend(descriptor)
    header = bytearray(source[:144])
    stride = log.row_size + 4*len(extras)
    size = 60*rate
    count = 3*size + 6*rate
    struct.pack_into('<i', header, 8, rate)
    struct.pack_into('<ii', header, 20, 144+len(table), len(kinds))
    struct.pack_into('<i', header, 36, stride)
    struct.pack_into('<i', header, 52, 144+len(table)+len(yaml))
    struct.pack_into('<i', header, 140, count)
    values = bytearray(stride*count)
    fmt = {1: '<?', 2: '<i', 3: '<I', 4: '<f', 5: '<d'}
    for i in range(count):
        j = min(359, int(i*2/rate))
        pos = log.data_offset+j*log.row_size
        values[i*stride:i*stride+log.row_size] = source[pos:pos+log.row_size]
        t = i/rate
        # Last-lap timing lags the crossing. Equal published times can repeat.
        row = dict(SessionTime=t, Lap=i//size+1, LapDistPct=jitter if i == size else (i%size)/size,
                   LapCompleted=i//size, LapLastLapTime=60. if i >= size+delay else -1.,
                   LFrideHeight=-.01995 if i%size == 37 else .045,
                   Speed=38+12*math.cos(t*.35), Brake=.98 if i%size == 37 else 0.)
        row.update((edits or {}).get(i, {}))
        for key, value in row.items():
            struct.pack_into(fmt[kinds[key]], values, i*stride+offsets[key], value)
    path.write_bytes(header+table+yaml+values)


class RecordingQuality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'timing.ibt'
        self.data = self.root/'data'
        self.enterContext(patch.object(server, 'DATA', self.data))
        timed_log(self.path)

    def test_complete_lap_burn_uses_the_same_crossing_as_the_clock(self):
        timed_log(self.path, jitter=0.)
        raw = IBT(self.path).channels['FuelLevel']
        current = analyze(self.path)
        first, second, third = current['laps'][:3]
        self.assertEqual(first['metrics']['fuel_end_l'],second['metrics']['fuel_start_l'])
        self.assertEqual(second['metrics']['fuel_end_l'],third['metrics']['fuel_start_l'])
        self.assertAlmostEqual(first['metrics']['fuel_used_l'],float(raw[0]-raw[120]),places=5)
        self.assertNotEqual(first['metrics']['fuel_end_l'],round(float(raw[119]),5))
        self.assertAlmostEqual(sum(l['metrics']['fuel_used_l'] for l in (first,second,third)),
                               float(raw[0]-raw[360]),places=4)

    def test_fuel_revision_is_visible_and_never_rewrites_the_older_answers(self):
        timed_log(self.path,jitter=0.)
        prior = server.import_run(self.path)
        prior['analysis']['importer'] = 'ibt-2'
        prior['ai_history'] = [{'question':'Last lap?', 'answer':'Use the saved reading.'}]
        metrics = prior['laps'][0]['metrics']
        metrics.update(fuel_used_l=1.19, fuel_end_l=48.81)
        server.save_run(prior)
        path = server.run_path(prior['id'])
        saved = path.read_bytes()
        self.assertFalse(analysis_status(prior)['current'])
        preview = server.reanalyze_run(dict(id=prior['id'],action='preview'))
        self.assertEqual(preview['fuel_changes']['count'],1)
        self.assertAlmostEqual(preview['fuel_changes']['largest_l'],.01,places=5)
        self.assertEqual(preview['newly_eligible'],[])
        self.assertEqual(preview['no_longer_eligible'],[])
        self.assertEqual(path.read_bytes(),saved)

    def test_lagged_result_permits_tiny_boundary_correction_and_keeps_source(self):
        checksum = digest(self.path)
        run = server.import_run(self.path)
        self.assertEqual(len(eligible(run)), 3)
        first, second, third = run['laps'][:3]
        self.assertEqual(first['timing']['delay_seconds'], 1.)
        self.assertEqual(first['timing']['sample'], 122)
        self.assertTrue(first['corrected_boundary'] and second['corrected_boundary'])
        self.assertFalse(third['corrected_boundary'])
        self.assertEqual(second['traces']['distance'][0], 0)
        self.assertEqual(second['key'], f'{checksum}:120:240')
        original = read_lap(self.data, run, second['id'])
        self.assertLess(original['samples']['LapDistPct'][0], 0)
        self.assertEqual(original['raw_distance'][0], 0)
        self.assertEqual(original['duration'], 60.)
        investigation = Investigation(self.data, run)
        investigation.resolve_scope('Inspect the run')
        page = investigation.call('read_samples', {'lap_id': second['id'], 'channels': ['Speed']})
        self.assertEqual(page['rows'][0][0], 120)
        self.assertLess(page['rows'][0][2], 0)
        self.assertEqual(page['distance_range'][0], 0)
        self.assertEqual(digest(self.path), checksum)
        self.assertEqual(digest(open_recording(self.data, run).path), checksum)

    def test_tiny_finish_overshoot_needs_independent_timing_on_each_side(self):
        timed_log(self.path, jitter=.0001, edits={119:{'LapDistPct':1.000018}})
        before = digest(self.path)
        run = server.import_run(self.path)
        first, second = run['laps'][:2]
        self.assertTrue(first['corrected_boundary'] and second['corrected_boundary'])
        self.assertEqual(len(eligible(run)), 3)
        for lap in (first, second):
            original = read_lap(self.data, run, lap['id'])
            self.assertTrue(np.all(np.diff(original['distance']) > 0))
            self.assertEqual(original['time'][-1], 60.)
        original = read_lap(self.data, run, first['id'])
        self.assertGreater(original['samples']['LapDistPct'][-1], 1.)
        self.assertLess(first['traces']['distance'][-2], 100.)
        self.assertEqual(first['traces']['time'][-1], 60.)
        self.assertLess(original['raw_distance'][-1], 100.)
        self.assertAlmostEqual(original['raw_distance'][-1], 100.)
        self.assertEqual(digest(self.path), before)
        channels = IBT(self.path).channels
        channels['LapLastLapTime'][122:240] = 72.
        self.assertFalse(assess(channels, 0, 120, 2)['complete'])
        self.assertTrue(assess(channels, 120, 240, 2)['complete'])

    def test_forward_jump_rejects_only_the_affected_lap_and_preserves_older_imports(self):
        # One large projection jump, with monotonic progress and valid timing on both sides.
        timed_log(self.path, jitter=.0001,
                  edits={i: {'LapDistPct': .40 + (i-12)*.60/108} for i in range(12, 120)})
        old = analyze(self.path, attachment_rules='crossings-3')
        self.assertTrue(old['laps'][0]['eligible'])
        run = server.import_run(self.path)
        self.assertEqual(run['analysis']['rules'], 'crossings-4')
        self.assertFalse(run['laps'][0]['complete'])
        self.assertIn('Abrupt forward jump in lap distance', run['laps'][0]['reasons'])
        self.assertEqual([l['number'] for l in eligible(run)], [2, 3])
        run['laps'] = old['laps']
        run['analysis']['rules'] = 'crossings-3'
        run.pop('recording')
        server.save_run(run)
        attached = server.attach_recording(run['id'], self.path)
        self.assertEqual(attached['laps'], old['laps'])
        with self.assertRaisesRegex(ValueError, 'discontinuous'):
            read_lap(self.data, attached, attached['laps'][0]['id'])
        preview = server.reanalyze_run(dict(id=run['id'], action='preview'))
        self.assertEqual(preview['no_longer_eligible'], [1])
        self.assertEqual(server.load_run(run['id'])['laps'], old['laps'])

    def test_reattach_older_analysis_keeps_the_original_finish_rule(self):
        timed_log(self.path, jitter=.0001, edits={119:{'LapDistPct':1.000018}})
        run = server.import_run(self.path)
        run['analysis'].update(rules='crossings-2', importer='ibt-2')
        # Recreate the original saved trace ending above 100%, with no
        # synthetic end point because the earlier importer rejected the lap.
        for lap in run['laps'][:2]:
            lap.update(complete=False, eligible=False, corrected_boundary=False,
                       reasons=['Partial lap / outlap / discontinuity'])
            for values in lap['traces'].values():
                values.pop()
        run['laps'][0]['traces']['distance'][-1] = 100.0018
        run.pop('recording')
        server.save_run(run)
        attached = server.attach_recording(run['id'], self.path)
        self.assertEqual(attached['laps'], run['laps'])
        preview = server.reanalyze_run(dict(id=run['id'],action='preview'))
        self.assertEqual(preview['newly_eligible'], [1,2])
        self.assertEqual(server.load_run(run['id'])['laps'], run['laps'])

    def test_finish_overshoot_does_not_mask_a_broken_crossing(self):
        timed_log(self.path, jitter=.0001, edits={119:{'LapDistPct':1.000018}})
        channels = IBT(self.path).channels
        for field, index, value in [
            ('LapDistPct',119,1.0002), ('LapDistPct',118,1.00001),
            ('LapDistPct',118,.89), ('LapDistPct',120,-.00001),
            ('LapDistPct',121,.00001), ('LapCompleted',120,0),
            ('SessionNum',118,1), ('SessionTime',118,57), ('Lap',118,0)
        ]:
            with self.subTest(field=field, index=index):
                current = copy.deepcopy(channels)
                current[field][index] = value
                for start in (0,120):
                    self.assertFalse(assess(current, start, start+120, 2)['complete'])
        del channels['LapLastLapTime']
        for start in (0,120):
            self.assertFalse(assess(channels, start, start+120, 2)['complete'])

    def test_resets_reverse_crossings_and_deep_undershoots_fail_closed(self):
        channels = IBT(self.path).channels
        for field, index, value in [
            ('LapCompleted', 120, 0), ('Lap',120,1), ('SessionNum',120,1),
            ('LapDistPct',120,-.0002), ('LapDistPct',121,-.000001),
            ('LapDistPct',119,.86), ('SessionTime',120,70), ('SessionTime',121,59)
        ]:
            with self.subTest(field=field, index=index):
                current = copy.deepcopy(channels)
                current[field][index] = value
                for start in (0,120):
                    self.assertFalse(assess(current, start, start+120, 2)['complete'])

    def test_unconfirmed_corrections_and_reported_invalid_laps_stay_out(self):
        ch = IBT(self.path).channels
        for value in (None, -1., 83., np.nan):
            current = copy.deepcopy(ch)
            if value is None:
                del current['LapLastLapTime']
            else:
                current['LapLastLapTime'][122:] = value
            self.assertFalse(assess(current, 0, 120, 2)['complete'])
        timed_log(self.path, delay=11)
        self.assertFalse(analyze(self.path)['laps'][0]['complete'])
        timed_log(self.path, jitter=0, edits={i:{'LapLastLapTime':68.} for i in range(122,240)})
        lap = analyze(self.path)['laps'][0]
        self.assertTrue(lap['complete'])
        self.assertFalse(lap['eligible'])
        self.assertEqual(lap['timing']['status'], 'mismatch')

    def test_correction_cannot_clear_caution_incident_or_pit_flags(self):
        timed_log(self.path, edits={121:{'SessionFlags':256}, 125:{'OnPitRoad':True},
                  130:{'PlayerCarMyIncidentCount':1}, 137:{'PlayerTrackSurface':0}})
        lap = analyze(self.path)['laps'][1]
        self.assertTrue(lap['complete'])
        self.assertFalse(lap['eligible'])
        self.assertTrue(lap['corrected_boundary'])
        for result in ['Caution or red flag','Incident counter increased','Pit lane','Off track / not in world']:
            self.assertIn(result, lap['reasons'])

    def test_gap_at_finish_and_repeated_time(self):
        ch = IBT(self.path).channels
        ch['SessionTime'][50] = ch['SessionTime'][49]
        self.assertTrue(assess(ch, 0, 120, 2)['complete'])
        ch['SessionTime'][120:] += 3
        quality = assess(ch, 0, 120, 2)
        self.assertFalse(quality['complete'])
        self.assertIn('Telemetry gap',quality['reasons'])

    def test_envelope_preserves_a_one_tick_spike_and_zoom_reads_native_samples(self):
        timed_log(self.path, rate=60)
        run = server.import_run(self.path)
        self.assertNotIn(37, np.linspace(0,3599,1400,dtype=int))
        self.assertAlmostEqual(min(run['laps'][0]['traces']['LFrideHeight']),-19.95,places=4)
        args = {'lap_ids':[0], 'channels':['LFrideHeight','Brake'], 'trace_pixels':100}
        low, brake = calculate(self.data, run, args)['rows']
        for row in (low, brake):
            trace = row['trace']
            self.assertEqual(trace['kind'], 'envelope')
            self.assertLessEqual(len(trace['sample']), 202)
            self.assertIn(37, trace['sample'])
            self.assertEqual(trace['sample'],sorted(set(trace['sample'])))
            self.assertEqual(min(trace['y']), row['min'])
            self.assertEqual(max(trace['y']), row['max'])
            self.assertEqual(trace['sample'][-1],3599)
        self.assertEqual(brake['trace']['max']['sample'],37)
        args['distance_range'] = low['trace']['min']['range']
        zoom = calculate(self.data, run, args)['rows'][0]['trace']
        self.assertEqual(zoom['kind'], 'native')
        self.assertEqual(zoom['sample'], list(range(98)))
        self.assertEqual(zoom['min']['sample'],37)

    def test_preserve_gaps_no_delta_across_a_jump_and_invalid_width(self):
        timed_log(self.path, edits={i:{'SessionTime':i/2+3} for i in range(57,372)})
        run = server.import_run(self.path)
        args = {'lap_ids':[0], 'channels':['Speed','TimeDelta'], 'trace_pixels':40, 'reference_lap_id':1}
        row, delta = calculate(self.data, run, args)['rows']
        trace = row['trace']
        self.assertEqual([trace['sample'][j] for j in trace['breaks']], [57])
        self.assertIn(56, trace['sample'])
        self.assertFalse(delta['available'])
        for pixels in (True,0,39,4097,4.2):
            with self.assertRaises(ValueError):
                calculate(self.data,run,{**args,'trace_pixels':pixels})
        a = np.zeros(500)
        a[244:248] = np.nan
        self.assertTrue({243,244,247,248}.issubset(extrema_indices(np.arange(500),[a],20)))

    def test_compact_view_invalidates_on_write_and_keeps_saved_traces(self):
        run = server.import_run(self.path)
        current = server.worksheet_run(run['id'])
        self.assertTrue('Speed' in current['laps'][2]['trace_channels'])
        self.assertFalse(current['laps'][2]['traces'])
        run['notes']['excluded_laps'] = [0]
        server.save_run(run)
        updated = server.worksheet_run(run['id'])
        self.assertEqual(updated['summary']['usable_laps'], 2)
        self.assertIn('Speed',updated['laps'][2]['traces'])
        self.assertTrue(all(l['traces'] for l in server.load_run(run['id'])['laps']))
        self.assertEqual(updated['analysis']['excluded_lap_keys'], [run['laps'][0]['key']])

    def legacy(self):
        prior = server.import_run(self.path)
        prior.update(analyze(self.path,legacy_attachment=True))
        prior.pop('analysis')
        prior['ai_history'] = [{'answer':'Retain original judgment only.'}]
        prior['notes'].update(feedback='Early understeer',verdict='keep',
                              verdict_notes='Original result',excluded_laps=[2])
        server.save_run(prior)
        return prior

    def test_preview_and_copy_preserve_original_and_matched_exclusions(self):
        prior = self.legacy()
        path = server.run_path(prior['id'])
        before = path.read_bytes()
        self.assertFalse(analysis_status(prior)['current'])
        preview = server.reanalyze_run(dict(id=prior['id'],action='preview'))
        self.assertEqual(before,path.read_bytes())
        self.assertEqual(preview['corrected'],[1,2])
        self.assertEqual(preview['matched_exclusions'],1)
        self.assertEqual(preview['after']['usable_laps'],2)
        self.assertEqual(len(list(path.parent.iterdir())),1)
        result = server.reanalyze_run(dict(id=prior['id'],action='copy',token=preview['token']))
        new = server.load_run(result['id'])
        self.assertNotEqual(new['id'],prior['id'])
        self.assertTrue(analysis_status(new)['current'])
        self.assertEqual(new['recording'],prior['recording'])
        self.assertEqual(new['notes']['feedback'],'Early understeer')
        self.assertEqual(new['notes']['excluded_laps'],[2])
        self.assertEqual(new['notes']['verdict'],'untested')
        self.assertEqual(new['notes']['verdict_notes'],'')
        self.assertEqual(new['ai_history'],[])
        self.assertEqual(new['analysis']['previous']['source_id'], prior['id'])
        self.assertEqual(before,path.read_bytes())

    def test_stale_preview_and_unmatched_exclusions_require_review(self):
        prior = self.legacy()
        prior['laps'][2]['sample_start'] += 1
        server.save_run(prior)
        preview = server.reanalyze_run(dict(id=prior['id'],action='preview'))
        self.assertEqual(preview['unmatched_exclusions'],[{'id':2,'number':3}])
        request = dict(id=prior['id'],action='copy',token=preview['token'])
        with self.assertRaisesRegex(ValueError,'unmatched'):
            server.reanalyze_run(request)
        prior['notes']['feedback']='Changed in another window'
        server.save_run(prior)
        request['accept_unmatched']=True
        with self.assertRaisesRegex(ValueError,'changed'):
            server.reanalyze_run(request)
        request['token']=server.reanalyze_run(dict(id=prior['id'],action='preview'))['token']
        result=server.reanalyze_run(request)
        new=server.load_run(result['id'])
        self.assertEqual(new['notes']['excluded_laps'],[])
        self.assertEqual(new['analysis']['previous']['unmatched_exclusions'],preview['unmatched_exclusions'])

    def test_exclusion_matches_original_sample_span_after_renumbering(self):
        prior=self.legacy()
        prior['laps'][2]['id']=12
        prior['notes']['excluded_laps']=[12]
        server.save_run(prior)
        preview=server.reanalyze_run(dict(id=prior['id'],action='preview'))
        self.assertEqual(preview['matched_exclusions'],1)
        result=server.reanalyze_run(dict(id=prior['id'],action='copy',token=preview['token']))
        self.assertEqual(server.load_run(result['id'])['notes']['excluded_laps'],[2])


if __name__ == '__main__':
    unittest.main()
