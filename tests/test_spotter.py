"""Isolated fuel OCR fixtures and camera changes between streamed frames."""
from pathlib import Path
import tempfile
import unittest

from live import LiveService
from spotter_fuel import LITRES_PER_GALLON, parse_fuel_widget
from test_live import sample
from test_remote import FakeSDK


def line(text, y=12, x=20, width=55, **extra):
    return dict(text=text, y=y, left=x, right=x+width, height=18, **extra)


class FuelWidget(unittest.TestCase):
    def test_split_header_decimal_comma_and_gallons(self):
        reading = parse_fuel_widget([
            line('Fuel'), line('11, 3 / 25.', x=100), line('O gal', x=270),
            line('Usage', 40, 180), line('Laps', 40, 300),
            line('Last', 70), line('O,76', 70, 182), line('14.9', 70, 300),
            line('Session', 105), line('0.81', 105, 177), line('13.9', 105, 300)])
        self.assertEqual(reading['display_unit'], 'gal')
        for key, value in zip(('remaining_litres','capacity_litres','last_litres_per_lap',
                               'session_litres_per_lap'), (11.3,25,.76,.81)):
            self.assertAlmostEqual(reading[key], value*LITRES_PER_GALLON, delta=.00051)

    def test_usage_word_bounds_and_missing_columns(self):
        reading = parse_fuel_widget([
            line('Fuel 56.4 / 96.0 L'),
            line('Usage Laps', 42, words=[line('Usage',42,134), line('Laps',42,245)]),
            line('Last 2.3 24.5', 72, words=[line('Last',72), line('2.3',72,140), line('24.5',72,240)]),
            line('Session', 100), line('23.1', 100, 250)])
        self.assertEqual(reading['last_litres_per_lap'], 2.3)
        self.assertIsNone(reading['session_litres_per_lap'])

    def test_empty_tank_is_valid_and_blank_rows_are_not_estimates(self):
        reading = parse_fuel_widget([line('Fuel 0.0/96.0 L'), line('Last –',60), line('Session 0.00',90)])
        self.assertEqual(reading['remaining_litres'], 0.)
        self.assertIsNone(reading['last_litres_per_lap'])
        self.assertIsNone(reading['session_litres_per_lap'])
        reading = parse_fuel_widget([line('Fuel 5.0 / 96.O L'), line('Session 2.35 L',90)])
        self.assertEqual(reading['session_litres_per_lap'], 2.35)

    def test_reject_ambiguous_negative_inconsistent_or_unreadable_crops(self):
        header = line('Fuel 25.3 / 85.1 L')
        cases = [None, [], [dict(text='Fuel')], [line('25.3 / 85.1 L')], [line('Fuel -2.3 / 22.0 L')],
                 [line('Fuel 222.3 / 22.0 L')], [line('Fuel 10.2 / 96.0 gal')],
                 [line('Fuel 12.3 / 96.0 L 20.0 / 80.0 L')], [header, header],
                 [header, line('Last 2.4 10.4',60)], [header, line('Session 3.1 gal',60)],
                 [header, line('Last 3.2',60), line('Last 3.9',90)],
                 [header, line('Last 56.0',60)], [header, line('Session -3.2',60)]]
        for rows in cases:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                parse_fuel_widget(rows)


class SpotterSession(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 0
        self.live = LiveService(Path(tmp.name), FakeSDK(), clock=lambda:self.now)
        self.addCleanup(self.live.close)

    def feed(self, camera=0, driver=100, step=.05, **overrides):
        self.now += step
        frame = sample(self.now, tick=round(100*self.now), pct=.1)
        frame['metadata']['DriverInfo']['Drivers'][0]['UserID'] = driver
        frame['values'].update(CamCarIdx=camera, **overrides)
        self.live.ingest(frame)
        return self.live.snapshot()['session']

    def test_target_loss_driver_swap_service_refill_and_gap_change_revision(self):
        rev = self.feed()['spotter_revision']
        self.assertEqual(self.feed()['spotter_revision'],rev)
        for changes in [dict(camera=1),dict(driver=201),dict(OnPitRoad=True),dict(PitstopActive=True),
                        dict(CarIdxOnPitRoad=[True,False,False]),dict(FuelLevel=37),dict(step=1.5)]:
            with self.subTest(changes=changes):
                # The browser might see only the two frames bookending this event.
                self.feed(**changes)
                later = self.feed()['spotter_revision']
                self.assertGreater(later,rev)
                rev = later
        self.assertFalse(self.live.source.calls)

    def test_live_camera_requires_a_clock_and_replay_never_claims_freshness(self):
        def camera(seconds_back, speed=1, **kwargs):
            return self.feed(IsOnTrack=False, ReplaySessionNum=0, ReplayPlaySpeed=speed,
                             ReplaySessionTime=self.now+.05-seconds_back, **kwargs)
        self.assertFalse(self.feed(IsOnTrack=False)['spotter_live'])
        self.assertFalse(camera(.2,0)['spotter_live'])
        normal = camera(.3,IsReplayPlaying=True)
        self.assertTrue(normal['spotter_live'])
        self.assertFalse(normal['spotter_replay'])
        earlier = camera(3, IsReplayPlaying=True)
        self.assertTrue(earlier['spotter_replay'])
        self.assertFalse(earlier['spotter_live'])
        self.assertGreater(camera(.3)['spotter_revision'], normal['spotter_revision'])


if __name__=='__main__':
    unittest.main()
