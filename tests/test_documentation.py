"""Keep the public tour navigable and the Indianapolis table reproducible."""
import csv
import re
import statistics
import unittest
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding='utf8')


class OverviewTests(unittest.TestCase):
    def test_overview_sections_and_worksheets(self):
        overview, home = read('docs/OVERVIEW.md'), read('README.md')
        expected = list(range(1,26))
        self.assertEqual([int(n) for n in re.findall(r'^## (\d+)\.', overview, re.M)], expected)
        self.assertEqual([int(n) for n in re.findall(r'<a id="section-(\d+)">', overview)], expected)
        for number in expected:
            self.assertIn(f'#section-{number})', overview)
            self.assertIn(f'(docs/OVERVIEW.md#section-{number})', home)
        tabs = re.findall(r'<button [^>]*data-tab="[^"]+">([^<]+)</button>', read('web/index.html'))
        self.assertTrue(tabs)
        documented = re.findall(r'^\| \*\*([^*]+)\*\* \|', overview.partition('## 2.')[0], re.M)
        self.assertEqual(documented, tabs)

    def test_internal_references(self):
        for path in ('README.md', 'docs/OVERVIEW.md', 'docs/ROADMAP.md', 'docs/GUIDE.md', 'docs/UPGRADE.md'):
            for link in re.findall(r'\]\(([^ )]+)\)', read(path)):
                if link.startswith(('http://', 'https://')): continue
                target, _, fragment = link.partition('#')
                destination = ROOT / path
                if target: destination = (destination.parent / target).resolve()
                self.assertTrue(destination.is_relative_to(ROOT) and destination.exists(), link)
                if fragment:
                    body = destination.read_text(encoding='utf8')
                    slugs = [re.sub(r'[^\w -]', '', title).lower().replace(' ', '-')
                             for title in re.findall(r'^#+ (.+)', body, re.M)]
                    self.assertTrue(f'id="{fragment}"' in body or fragment in slugs, link)

    def test_readme_map_and_driving_lines(self):
        home = read('README.md')
        images = re.findall(r'<img src="([^"]+)"[^>]+alt="([^"]+)"', home)
        self.assertIn('GPS map', ' '.join(alt for _, alt in images))
        self.assertIn('driving lines', ' '.join(alt for _, alt in images))
        for path, alt in images:
            self.assertTrue(alt.strip())
            self.assertIn(f'href="{path}"', home)
            with (ROOT / path).open('rb') as image:
                self.assertEqual(image.read(8), b'\x89PNG\r\n\x1a\n')
        with (ROOT / 'examples/indy-8-hour/best-lap-segments.csv').open(encoding='utf8', newline='') as source:
            t11 = next(row for row in csv.DictReader(source) if row['segment'] == 'T11')
        gain = float(t11['baseline_elapsed_s']) - float(t11['v5_elapsed_s'])
        self.assertIn(f'{gain:.3f} s quicker', home)

    def test_published_times_match_all_included_laps(self):
        times = defaultdict(list)
        with (ROOT / 'examples/indy-8-hour/setup-laps.csv').open(encoding='utf8', newline='') as csv_file:
            for row in csv.DictReader(csv_file):
                if row['included_in_pace'] == 'true':
                    times[row['setup']].append(float(row['lap_time_s']))

        def stamp(seconds):
            return f'{int(seconds//60)}:{seconds%60:06.3f}'

        self.assertEqual(len(times), 6)
        overview = read('docs/OVERVIEW.md').casefold()
        for setup, laps in times.items():
            row = f'| {setup} | {len(laps)} | {stamp(min(laps))} | {stamp(statistics.median(laps))} |'
            self.assertIn(row.casefold(), overview)
