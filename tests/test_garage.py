"""Garage sheets use synthetic exports. No original telemetry or HTML in test fixtures."""
import json
from pathlib import Path
import tempfile
import unittest

import garage
import server


def export(title='Revision A', car='testcar', track='road', camber='-2.5 deg'):
    return f"""<html><body><H2>iRacing.com Motorsport Simulations<br>
    {car} setup: {title}<br>track: {track}</H2>
    <h2><u>LEFT FRONT:</u></h2>
    Starting pressure:<u>150 kPa</u><br>Last temps O M I:<u>38C</u><br><u>39C</u><br><u>40C</u><br>
    <h2><u>LEFT FRONT:</u></h2>
    Camber:<u>{camber}</u><br>Shock defl:<u>5 mm</u><br>of<u>60 mm</u><br>
    <h2><u>FRONT:</u></h2>ARB setting:<u>3</u><br>
    <h2><u>REAR:</u></h2>ARB setting:<u>4</u><br>
    <h2><u>BRAKE SPEC:</u></h2>
    Brake pressure bias:<u>51%</u><br>Brake bias migration:<u>-2</u><br>
    <h2><u>FUEL:</u></h2>Fuel level:<u>60 L</u><br>
    <h2>Notes:</h2>Notes are not settings.<br></body></html>""".encode()


class GarageTests(unittest.TestCase):
    def test_continuations_and_repeated_headings(self):
        sheet = garage.parse_sheet(export())
        rows = sheet['rows']
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[1]['value'], '38C, 39C, 40C')
        self.assertEqual(rows[3]['value'], '5 mm of 60 mm')
        self.assertEqual(rows[3]['group'], 'readouts')
        self.assertEqual(rows[-1]['group'], 'load')
        self.assertEqual([r['value'] for r in rows[4:8]], ['3', '4', '51%', '-2'])

    def test_untrusted_or_incomplete_exports(self):
        for source in (b'', b'x'*(garage.MAX_BYTES+1), b'\0test', export()[:-16],
                       export().replace(b'<br>', b'<script>no</script>'),
                       export().replace(b'REAR:', b'FRONT:'), export().replace(b'track:', b'missing:')):
            with self.assertRaises(ValueError):
                garage.parse_sheet(source)

    def test_values_and_missing_rows(self):
        a = garage.parse_sheet(export())
        b = garage.parse_sheet(export(camber='-2.6 deg'))
        a['rows'].pop()
        rows = garage.compare_sheets(b, a)
        self.assertEqual([(r['before'], r['after']) for r in rows if r['status']=='different'],
                         [('-2.5 deg', '-2.6 deg')])
        self.assertEqual(rows[-1]['status'], 'unmatched')
        for raw in (export(car='other'), export(track='other')):
            with self.assertRaises(ValueError):
                garage.compare_sheets(a, garage.parse_sheet(raw))

    def test_zero_and_units(self):
        self.assertTrue(garage.equivalent('-0.0 mm', '+0.00 mm'))
        self.assertFalse(garage.equivalent('1 mm', '1 in'))
        self.assertFalse(garage.equivalent('1.23', '1.24'))

    def test_identity_duplicate_and_corrupt_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            first = garage.store_sheet(folder, 'test.htm', export(), server.atomic_json)
            duplicate = garage.store_sheet(folder, 'copy.HTML', export(), server.atomic_json)
            self.assertTrue(duplicate['duplicate'])
            self.assertEqual(first['id'], duplicate['id'])
            self.assertEqual(garage.catalog(folder)['sheets'][0]['filename'], 'test.htm')
            path = next((folder/'garage-sheets').iterdir())
            doc = json.loads(path.read_text())
            doc['original'] = 'replaced'
            path.write_text(json.dumps(doc))
            self.assertEqual(garage.catalog(folder), {'sheets': [], 'damaged': 1})
            for identifier in (first['id'], '../test.htm'):
                with self.assertRaises(ValueError):
                    garage.read_sheet(folder, identifier)
