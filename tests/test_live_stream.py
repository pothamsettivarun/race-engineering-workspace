"""Check reconstruction, cold starts, dropped frames and steady-state bandwidth."""
import json
import tempfile
import unittest

from live import LiveService
from live_stream import SnapshotStream
from test_live import sample


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.live = LiveService(self.temp.name)
        self.addCleanup(self.live.close)
        self.full = SnapshotStream()
        self.compact = SnapshotStream(compact=True)
        self.base = None

    def decode(self, wire):
        lines = wire.decode('utf8').splitlines()
        payload = json.loads(lines[1][6:])
        if lines[0] == 'event: snapshot':
            self.base = payload
            return payload
        self.assertEqual(lines[0], 'event: update')
        self.assertEqual(payload['collector'], self.base['collector_id'])
        self.assertEqual(payload['base'], self.base['sequence'])
        result = {**self.base, **payload['changes']}
        if 'rows' in payload:
            rows = {c['car_idx']: c for c in self.base['cars']}
            result['cars'] = [{**rows[r['car_idx']], **r} for r in payload['rows']]
        return result

    def test_exact_snapshot_despite_missing_packets_reranking_and_session_changes(self):
        for i in range(35):
            frame = sample(i/20, car_count=4 if i==7 else 3, session=2 if i>12 else 1,
                           replay=i in (10,11))
            if i == 5: frame['values']['CarIdxPosition'] = [2,3,1]
            self.live.ingest(frame)
            snap = self.live.snapshot()
            packet = self.compact.encode(snap)
            if i in (1, 3, 6): continue
            if i in (0,10,12,13,28): self.assertTrue(packet.startswith(b'event: snapshot'))
            self.assertEqual(self.decode(packet), snap)

    def test_stream_copies_cannot_mutate_collector_data(self):
        self.live.ingest(sample())
        snap = self.live.snapshot()
        snap['cars'][0]['number'] = 'edited'
        snap['plan']['drivers'].append({})
        snap['session']['replay'] = True
        fresh = self.live.snapshot()
        self.assertFalse(fresh['session']['replay'])
        self.assertFalse(fresh['plan']['drivers'])
        self.assertEqual(fresh['cars'][0]['number'], '10')

    def test_full_64_car_history_does_not_resend_every_lap_each_frame(self):
        full = compact = 0
        self.live.ingest(sample(car_count=64))
        for idx, state in self.live.car_states.items():
            for lap in range(20):
                state['laps'].append(dict(lap=lap+1, number=str(idx+10), car_idx=idx, session_time=lap*60,
                                          time=60+idx/100, source='simulator'))
        for tick in range(1, 31):
            frame = sample(tick/10, car_count=64, pct=tick/600, fuel=30-tick/300)
            self.live.ingest(frame)
            snap = self.live.snapshot()
            packet = self.compact.encode(snap)
            full += len(self.full.encode(snap))
            compact += len(packet)
            self.assertEqual(self.decode(packet), snap)
        self.assertLess(compact, full * .25)
        print(f'64 cars with 20 laps each over 30 frames. Full {full:,} bytes, compact {compact:,} bytes.')
