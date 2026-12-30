"""Corner membership and reduction across distinct onset laps."""
import tempfile
import unittest
from pathlib import Path

from calibration import inventory
from lap_comparison import partition
from test_workspace import make_log
from thermal_inputs import corner_groups


def pair(lap, pct, x, y, previous=None):
    return dict(event=dict(lap=lap, pct=pct), previous=dict(pct=pct if previous is None else previous),
                delta={'Speed': x}, change_delta_c=y)


class CornerInputs(unittest.TestCase):
    zones = partition([dict(label='Hairpin', start=90, end=5),
                       dict(label='Left', start=20, end=30), dict(label='Right', start=30, end=40)])
    corners = [s for s in zones if s['kind'] == 'corner']

    def test_no_builtin_map_preserves_run_wide_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'no-map.ibt'
            make_log(p, tire_offset=1, driver_probe=True)
            old = inventory([p])
            new = inventory([p], corners=True)
            context = new['records'][0]['context']
            self.assertEqual(context.pop('corners'), dict(status='unmapped', revision=None, segments=[]))
            self.assertEqual(old, new)

    def test_boundaries_wrap_and_accounting(self):
        rows = [pair(2, p, 1, 2) for p in [0, 5, 20, 30, 40, 90, 100]]
        rows.append(pair(2, 30, 1, 2, 29.99))
        r = corner_groups(rows, self.corners)
        self.assertEqual(r['outside'], 2)
        self.assertEqual(r['different_corner'], 1)
        self.assertEqual([r['groups'][c['id']]['paired'] for c in self.corners], [1, 1, 3])
        self.assertEqual(sum(c['paired'] for c in r['groups'].values())+3, len(rows))

    def test_repeats_on_one_lap_and_missing_channels(self):
        rows = [pair(lap, 25, lap, -lap) for lap in range(2, 7)]
        for row in rows[:-1]:
            row['delta']['Brake'] = row['event']['lap']
        rows.extend([pair(2, 25, 2, -2), pair(2, 25, 25, 90)])
        c = corner_groups(rows, self.corners)['groups']['corner-0']
        self.assertEqual((c['paired'], c['laps']), (7, 5))
        self.assertEqual(c['median_change_delta_c'], -4.)
        self.assertEqual(c['channels']['Speed']['median_delta'], 4.)
        self.assertAlmostEqual(c['channels']['Speed']['rho'], -1.)
        self.assertEqual(c['channels']['Brake']['n'], 4)
        self.assertIsNone(c['channels']['Brake']['rho'])
        few = corner_groups(rows[1:], self.corners)['groups']['corner-0']
        self.assertEqual(few['laps'], 5)
        self.assertIsNone(corner_groups(rows[-2:]*5, self.corners)['groups']['corner-0']['channels']['Speed']['rho'])

    def test_opposing_corners_and_same_name(self):
        zones = partition([dict(label='Bend', start=0, end=50), dict(label='Bend', start=50, end=100)])
        rows = [pair(lap, p, lap, lap*sign) for lap in range(2, 7) for p, sign in [(1, 1), (51, -1)]]
        result = corner_groups(rows, zones)['groups']
        self.assertAlmostEqual(result['corner-0']['channels']['Speed']['rho'], 1.)
        self.assertAlmostEqual(result['corner-1']['channels']['Speed']['rho'], -1.)
