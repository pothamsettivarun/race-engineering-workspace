from dataclasses import replace
import math
import unittest

from wheel_work import Context, Sample, replay


class LedgerTests(unittest.TestCase):
    def setUp(self):
        ctx = Context('fixture', 'run', 'A', 'new', 'LF', '1', 'prescribed', 'synthetic')
        self.a = Sample(ctx, 0, 0., 10., 0., 20., .5, 2000., 0., 0.)

    def interval(self, **changes):
        a = replace(self.a, **changes)
        return next(replay([a, replace(a, sample=1, time_s=.5)], max_step_s=.5))

    def test_rolling_braking_and_traction(self):
        self.assertEqual(self.interval().slip_j, 0)
        self.assertEqual(self.interval(fx_n=100).slip_j, 0)
        brake = self.interval(fx_n=-100, omega_rad_s=16.)
        self.assertEqual((brake.translation_j, brake.rotation_j, brake.slip_j), (-500, 400, 100))
        self.assertIsNone(brake.dissipation_j)
        drive = self.interval(fx_n=100, omega_rad_s=24., stored_j=0.)
        self.assertEqual((drive.translation_j, drive.rotation_j, drive.dissipation_j), (500, -600, 100))
        self.assertEqual(drive.residual_j, 0.)

    def test_lateral_reversal_and_elastic_return(self):
        for sign in (-1, 1):
            self.assertEqual(self.interval(vy_m_s=sign*2, fy_n=-sign*80).slip_j, 80)
        a = replace(self.a, vy_m_s=1, fy_n=10, stored_j=7)
        b = replace(a, sample=1, time_s=.5, stored_j=1)
        work = next(replay([a, b], max_step_s=.5))
        self.assertEqual((work.slip_j, work.storage_change_j, work.dissipation_j), (-5, -6, 1))
        self.assertEqual(self.interval(vy_m_s=1, fy_n=10, stored_j=0).dissipation_j, -5)

    def test_support_breaks_and_restart(self):
        b = replace(self.a, sample=1, time_s=.1)
        for reason, changes in [('unloaded', dict(load_n=0)), ('quality', dict(valid=False)),
                                ('context', dict(context=replace(b.context, tire='other'))),
                                ('gap', dict(time_s=0)), ('gap', dict(time_s=1)), ('gap', dict(sample=2))]:
            first = next(replay([self.a, replace(b, **changes)], max_step_s=.2))
            self.assertEqual(first.reason, reason)
            self.assertIsNone(first.slip_j)
        steps = list(replay([self.a, replace(b, sample=4), replace(b, sample=5, time_s=.2)], max_step_s=.2))
        self.assertEqual([s.reason for s in steps], ['gap', None])
        for changes in (dict(radius_m=0), dict(fx_n=math.nan), dict(stored_j=-1)):
            with self.assertRaises(ValueError):
                replace(b, **changes)

    def test_quadratic_work_converges_at_second_order(self):
        # vy=t, Fy=-3t, so integrated work on [0,1] is exactly 1 joule.
        errors = []
        for n in (60, 120, 240):
            samples = [replace(self.a, sample=i, time_s=i/n, vy_m_s=i/n, fy_n=-3*i/n) for i in range(n+1)]
            result = list(replay(samples, max_step_s=1.1/n))
            self.assertTrue(all(abs(r.residual_j) < 1e-12 for r in result))
            errors.append(abs(math.fsum(r.slip_j for r in result)-1))
        for coarse, fine in zip(errors, errors[1:]):
            self.assertAlmostEqual(coarse/fine, 4., places=8)
